//! 故障场景基准：本地假服务器模拟 1/4 节点中途宕机（F1）与全灭后恢复（F2）。
//! 参数刻意对齐 `scripts/bench_failover.py`：连接 50ms、流水线往返 12ms、死节点半开 800ms。

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use anyhow::Result;
use serde_json::json;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::oneshot;
use tokio::task::JoinHandle;

use tdx_net::{Pool, PoolConfig, Request};

const CONNECT_MS: u64 = 50;
const PIPE_MS: u64 = 12;

#[derive(Clone)]
struct FakeState {
    dead: Arc<AtomicBool>,
}

struct FakeServer {
    host: String,
    state: FakeState,
    hits: Arc<std::sync::atomic::AtomicUsize>,
    stop: Option<oneshot::Sender<()>>,
    task: JoinHandle<()>,
}

async fn fake_server() -> FakeServer {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let state = FakeState {
        dead: Arc::new(AtomicBool::new(false)),
    };
    let (tx, rx) = oneshot::channel::<()>();
    let st = state.clone();
    let hits = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let hits_task = hits.clone();
    let task = tokio::spawn(async move {
        let mut rx = rx;
        loop {
            tokio::select! {
                _ = &mut rx => break,
                acc = listener.accept() => {
                    let Ok((mut stream, _)) = acc else { break };
                    let st = st.clone();
                    let hits = hits_task.clone();
                    tokio::spawn(async move {
                        if serve(&mut stream, st, hits).await.is_err() {
                            let _ = stream.shutdown().await;
                        }
                    });
                }
            }
        }
    });
    FakeServer {
        host: addr.to_string(),
        state,
        hits,
        stop: Some(tx),
        task,
    }
}

async fn serve(
    stream: &mut TcpStream,
    state: FakeState,
    hits: Arc<std::sync::atomic::AtomicUsize>,
) -> Result<()> {
    tokio::time::sleep(Duration::from_millis(CONNECT_MS)).await;
    if state.dead.load(Ordering::Relaxed) {
        // 全灭节点：TCP 连上但握手永不回（最常见宕机形态）。
        tokio::time::sleep(Duration::from_millis(800)).await;
        return Ok(());
    }
    for n in [13usize, 13, 42] {
        let mut buf = vec![0u8; n];
        stream.read_exact(&mut buf).await?;
        stream.write_all(&frame(&[])).await?;
    }
    loop {
        let mut hdr = [0u8; 12];
        stream.read_exact(&mut hdr).await?;
        let extra = if hdr[10] == 0x4e && hdr[11] == 0x04 {
            6
        } else {
            4
        };
        let mut payload = vec![0u8; extra];
        stream.read_exact(&mut payload).await?;
        hits.fetch_add(1, Ordering::Relaxed);
        if state.dead.load(Ordering::Relaxed) {
            // 半开节点：请求进来后沉默 800ms 再断开，逼出池的超时预算与回队。
            tokio::time::sleep(Duration::from_millis(800)).await;
            return Ok(());
        }
        tokio::time::sleep(Duration::from_millis(PIPE_MS)).await;
        stream.write_all(&frame(&[0x2a, 0x00])).await?;
    }
}

fn frame(body: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(16 + body.len());
    v.extend_from_slice(&0x0074_CBB1u32.to_le_bytes());
    v.extend_from_slice(&1u32.to_le_bytes());
    v.extend_from_slice(&0u32.to_le_bytes());
    v.extend_from_slice(&(body.len() as u16).to_le_bytes());
    v.extend_from_slice(&(body.len() as u16).to_le_bytes());
    v.extend_from_slice(body);
    v
}

fn pool_cfg(servers: Vec<String>) -> PoolConfig {
    PoolConfig {
        servers,
        channel: tdx_net::Channel::Std,
        timeout: Duration::from_secs(2),
        min_size: 0,
        max_size: 64,
        per_server_cap: 1,
        initial_depth: 3,
        max_depth: 16,
        hedge_after: None,
        probe: Some(count_request()),
        ..Default::default()
    }
}

fn count_request() -> Request {
    Request::new("GetSecurityCountCmd", json!({"market": 1}))
}

/// F1：1/4 节点中途死掉，批量完成时间与数据完整度。
pub async fn f1(n_hosts: usize, n_req: usize, n_dead: usize, die_at: Duration) -> Result<()> {
    let mut servers = Vec::with_capacity(n_hosts);
    let mut fakes = Vec::with_capacity(n_hosts);
    for _ in 0..n_hosts {
        let s = fake_server().await;
        servers.push(s.host.clone());
        fakes.push(s);
    }
    let pool = Arc::new(Pool::new(pool_cfg(servers)));
    pool.warm(n_hosts).await;
    let kill: Vec<FakeState> = fakes.iter().take(n_dead).map(|s| s.state.clone()).collect();
    tokio::spawn(async move {
        tokio::time::sleep(die_at).await;
        for s in kill {
            s.dead.store(true, Ordering::Relaxed);
        }
    });

    let reqs: Vec<Request> = (0..n_req).map(|_| count_request()).collect();
    let t0 = Instant::now();
    let out = pool
        .pipeline(&reqs, Some(t0 + Duration::from_secs(60)))
        .await;
    let elapsed = t0.elapsed();
    let ok = out.results.iter().filter(|r| r.is_ok()).count();
    let errs: Vec<&tdx_net::DataError> = out
        .results
        .iter()
        .filter_map(|r| r.as_ref().err())
        .collect();
    let network = errs
        .iter()
        .filter(|e| e.kind == tdx_net::ErrorKind::Network)
        .count();
    let data = errs
        .iter()
        .filter(|e| e.kind == tdx_net::ErrorKind::Data)
        .count();
    let schedule = errs
        .iter()
        .filter(|e| e.kind == tdx_net::ErrorKind::Schedule)
        .count();
    let sample = errs.first().map(|e| e.msg.clone()).unwrap_or_default();
    println!(
        "{}",
        json!({
            "case": "F1",
            "hosts": n_hosts,
            "dead": n_dead,
            "requests": n_req,
            "elapsed_s": (elapsed.as_secs_f64() * 1000.0).round() / 1000.0,
            "ok": ok,
            "error": errs.len(),
            "network": network,
            "data": data,
            "schedule": schedule,
            "sample": sample,
            "missing": out.missing.len(),
            "retries": out.retries,
            "depth": pool.depth().await,
            "hits": fakes.iter().map(|f| f.hits.load(Ordering::Relaxed)).collect::<Vec<_>>(),
        })
    );
    pool.close().await;
    for mut s in fakes {
        if let Some(tx) = s.stop.take() {
            let _ = tx.send(());
        }
        let _ = s.task.await;
    }
    Ok(())
}

/// F2：全灭后恢复。返回从恢复信号到池第一次成功取到连接的时间。
pub async fn f2(n_hosts: usize) -> Result<()> {
    let mut servers = Vec::with_capacity(n_hosts);
    let mut fakes = Vec::with_capacity(n_hosts);
    for _ in 0..n_hosts {
        let s = fake_server().await;
        s.state.dead.store(true, Ordering::Relaxed);
        servers.push(s.host.clone());
        fakes.push(s);
    }
    let pool = Arc::new(Pool::new(pool_cfg(servers)));
    let first = pool
        .acquire(Some(Instant::now() + Duration::from_secs(3)))
        .await;
    assert!(first.is_err(), "全灭场景必须明确失败");
    drop(first);

    let switch = Instant::now();
    for s in &fakes {
        s.state.dead.store(false, Ordering::Relaxed);
    }
    let mut recovered = None;
    for _ in 0..40 {
        match pool.acquire(Some(switch + Duration::from_secs(2))).await {
            Ok(c) => {
                c.release(false).await;
                recovered = Some(switch.elapsed());
                break;
            }
            Err(e) => {
                if e.msg.contains("熔断") {
                    tokio::time::sleep(Duration::from_millis(10)).await;
                }
                continue;
            }
        }
    }
    let recover_s = recovered.map(|d| (d.as_secs_f64() * 1000.0).round() / 1000.0);
    println!(
        "{}",
        json!({
            "case": "F2",
            "hosts": n_hosts,
            "recover_s": recover_s,
            "baseline_s": 2.0,
            "target_s": 0.667,
            "pass": recover_s.is_some_and(|v| v <= 0.667),
        })
    );
    pool.close().await;
    for mut s in fakes {
        if let Some(tx) = s.stop.take() {
            let _ = tx.send(());
        }
        let _ = s.task.await;
    }
    Ok(())
}
