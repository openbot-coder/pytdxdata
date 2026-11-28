//! 故障注入测试：本地假服务器模拟握手、正常响应、空数据、半开断开、慢节点。
//! 不依赖公网，CI 可离线跑。

use std::net::SocketAddr;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::oneshot;
use tokio::task::JoinHandle;

use tdx_net::{Channel, Pool, PoolConfig, Request};

#[derive(Clone, Copy)]
enum Mode {
    Normal,
    Empty,
    Die,
    Slow(Duration),
}

struct FakeServer {
    addr: SocketAddr,
    hits: Arc<AtomicUsize>,
    _stop: oneshot::Sender<()>,
    task: JoinHandle<()>,
}

impl FakeServer {
    async fn drop(self) {
        let _ = self._stop.send(());
        let _ = self.task.await;
    }
}

/// 启动一个假通达信标准通道服务器。握手帧全部回空 body，业务帧按 mode 处理。
async fn fake_server(mode: Mode, body: Vec<u8>) -> FakeServer {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let hits = Arc::new(AtomicUsize::new(0));
    let hits2 = hits.clone();
    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    let task = tokio::spawn(async move {
        let mut stop_rx = stop_rx;
        loop {
            tokio::select! {
                _ = &mut stop_rx => break,
                acc = listener.accept() => {
                    let Ok((mut stream, _)) = acc else { break };
                    let mode = mode;
                    let body = body.clone();
                    let hits = hits2.clone();
                    tokio::spawn(async move {
                        if serve_one(&mut stream, mode, &body, &hits).await.is_err() {
                            let _ = stream.shutdown().await;
                        }
                    });
                }
            }
        }
    });
    FakeServer {
        addr,
        hits,
        _stop: stop_tx,
        task,
    }
}

async fn serve_one(
    stream: &mut TcpStream,
    mode: Mode,
    body: &[u8],
    hits: &AtomicUsize,
) -> anyhow::Result<()> {
    // 3 条 setup 握手是裸命令（13/13/42B），不是 12B 头业务帧。
    for n in [13usize, 13, 42] {
        let mut buf = vec![0u8; n];
        stream.read_exact(&mut buf).await?;
        stream.write_all(&response_frame(&[])).await?;
    }
    loop {
        let _ = read_frame(stream).await?;
        hits.fetch_add(1, Ordering::Relaxed);
        match mode {
            Mode::Die => return Ok(()), // 半开断开：客户端读帧得到 early eof
            Mode::Empty => {
                stream.write_all(&response_frame(&[0, 0])).await?;
            }
            Mode::Slow(d) => {
                tokio::time::sleep(d).await;
                stream.write_all(&response_frame(body)).await?;
            }
            Mode::Normal => stream.write_all(&response_frame(body)).await?,
        }
    }
}

/// 标准请求帧：12B 头，总长在偏移 6（u16 LE）。
async fn read_frame(stream: &mut TcpStream) -> anyhow::Result<Vec<u8>> {
    let mut hdr = [0u8; 12];
    stream.read_exact(&mut hdr).await?;
    // 通达信请求头的 zipsize 字段不代表整帧长度：0x044E 数量请求实际 18B（尾 6B），
    // 0x0450 清单请求实际 16B（尾 4B）。按 method 硬编码，避免误读下一帧。
    let extra = if hdr[10] == 0x4e && hdr[11] == 0x04 {
        6
    } else if hdr[10] == 0x50 && hdr[11] == 0x04 {
        4
    } else {
        anyhow::bail!("假服务器不认识的请求 method");
    };
    let mut payload = vec![0u8; extra];
    stream.read_exact(&mut payload).await?;
    Ok(payload)
}

fn response_frame(body: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(16 + body.len());
    v.extend_from_slice(&0x0074_CBB1u32.to_le_bytes()); // magic
    v.extend_from_slice(&1u32.to_le_bytes()); // seq
    v.extend_from_slice(&0u32.to_le_bytes()); // method
    v.extend_from_slice(&(body.len() as u16).to_le_bytes());
    v.extend_from_slice(&(body.len() as u16).to_le_bytes());
    v.extend_from_slice(body);
    v
}

fn config(host: &str, port: u16) -> PoolConfig {
    let mut cfg = PoolConfig {
        servers: vec![host.to_string()],
        port: Some(port),
        channel: Channel::Std,
        timeout: Duration::from_millis(600),
        min_size: 0,
        max_size: 4,
        per_server_cap: 4,
        initial_depth: 2,
        max_depth: 8,
        hedge_after: None,
        ..Default::default()
    };
    cfg.health.cooldown = Duration::from_secs(60);
    cfg
}

fn count_request() -> Request {
    Request::new("GetSecurityCountCmd", serde_json::json!({"market": 1}))
}

fn list_request() -> Request {
    Request::new(
        "GetSecurityListCmd",
        serde_json::json!({"market": 1, "start": 0}),
    )
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn pipeline_ok_and_adaptive_depth() {
    let body = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../tests/golden/std_count.bin"
    ))
    .unwrap();
    let srv = fake_server(Mode::Normal, body).await;
    let cfg = config("127.0.0.1", srv.addr.port());
    let pool = Arc::new(Pool::new(cfg));
    pool.warm(2).await;

    let reqs: Vec<Request> = (0..8).map(|_| count_request()).collect();
    let out = pool
        .pipeline(&reqs, Some(Instant::now() + Duration::from_secs(5)))
        .await;
    assert_eq!(out.results.len(), 8);
    assert!(
        out.missing.is_empty(),
        "缺片必须显式且为空: {:?}",
        out.missing
    );
    assert!(out.results.iter().all(|r| r.is_ok()), "全部应成功: {out:?}");
    assert!(pool.depth().await > 2, "连续成功后流水深度应自适应增大");
    assert!(srv.hits.load(Ordering::Relaxed) >= 8);
    pool.close().await;
    srv.drop().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn all_dead_triggers_blackout() {
    // 绑定后立刻释放：端口必然无人监听。
    let probe = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = probe.local_addr().unwrap().port();
    drop(probe);
    let mut cfg = config("127.0.0.1", port);
    cfg.timeout = Duration::from_millis(100);
    cfg.blackout_cooldown = Duration::from_secs(2);
    cfg.max_size = 1;
    let pool = Arc::new(Pool::new(cfg));

    let err1 = pool.acquire(None).await.unwrap_err();
    assert_eq!(err1.kind, tdx_net::ErrorKind::Schedule);
    let t0 = Instant::now();
    let err2 = pool.acquire(None).await.unwrap_err();
    assert!(
        err2.msg.contains("熔断"),
        "第二次应在熔断期快速失败: {err2}"
    );
    assert!(t0.elapsed() < Duration::from_millis(200));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn deadline_returns_partial_with_missing_indices() {
    let body = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../tests/golden/std_count.bin"
    ))
    .unwrap();
    let srv = fake_server(Mode::Slow(Duration::from_millis(400)), body).await;
    let mut cfg = config("127.0.0.1", srv.addr.port());
    cfg.timeout = Duration::from_secs(2);
    let pool = Arc::new(Pool::new(cfg));
    pool.warm(1).await;

    let reqs: Vec<Request> = (0..6).map(|_| count_request()).collect();
    let out = pool
        .pipeline(&reqs, Some(Instant::now() + Duration::from_millis(120)))
        .await;
    assert_eq!(out.results.len(), 6);
    // 并发 lane 下既可能留下未处理下标（missing），也可能全部拿到显式错误；
    // 两者都算「不静默丢数据」，但绝不允许 Ok 与空槽并存。
    assert!(out.results.iter().any(|r| r.is_err()));
    assert!(
        !out.missing.is_empty() || out.results.iter().all(|r| r.is_err()),
        "deadline 后不允许有静默成功: {out:?}"
    );
    pool.close().await;
    srv.drop().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn empty_response_penalizes_health() {
    let srv = fake_server(Mode::Empty, vec![]).await;
    let cfg = config("127.0.0.1", srv.addr.port());
    let pool = Arc::new(Pool::new(cfg));
    let conn = pool.acquire(None).await.unwrap();
    let v = conn.execute(&list_request()).await.unwrap();
    assert!(v.as_array().map(|a| a.is_empty()).unwrap_or(false));
    conn.release(false).await;
    assert!(
        pool.health_score("127.0.0.1").await < 1.0,
        "握手成功但空数据必须记失败（M0 实测坑）"
    );
    pool.close().await;
    srv.drop().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn dead_connection_reduces_pipeline_depth() {
    let srv = fake_server(Mode::Die, vec![]).await;
    let cfg = config("127.0.0.1", srv.addr.port());
    let pool = Arc::new(Pool::new(cfg));
    let reqs: Vec<Request> = (0..4).map(|_| count_request()).collect();
    let out = pool
        .pipeline(&reqs, Some(Instant::now() + Duration::from_secs(3)))
        .await;
    assert_eq!(out.results.len(), 4);
    assert!(out.results.iter().all(|r| r.is_err()));
    assert_eq!(pool.depth().await, 1, "early eof 后流水深度必须降级到 1");
    pool.close().await;
    srv.drop().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn hedge_uses_faster_host() {
    let body = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../tests/golden/std_count.bin"
    ))
    .unwrap();
    let slow = fake_server(Mode::Slow(Duration::from_millis(400)), body.clone()).await;
    let fast = fake_server(Mode::Normal, body).await;
    let mut cfg = config("127.0.0.1", slow.addr.port());
    cfg.servers = vec![slow.addr.to_string(), fast.addr.to_string()];
    cfg.port = None;
    cfg.max_size = 2;
    cfg.per_server_cap = 1;
    cfg.hedge_after = Some(Duration::from_millis(40));
    let pool = Arc::new(Pool::new(cfg));

    let out = pool.execute(&count_request()).await.unwrap();
    assert!(out.is_number());
    assert!(
        fast.hits.load(Ordering::Relaxed) >= 1,
        "慢节点超时后对冲请求应打到快节点"
    );
    pool.close().await;
    slow.drop().await;
    fast.drop().await;
}
