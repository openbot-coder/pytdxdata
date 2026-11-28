//! 真实网络 C1/C2 冷启动基准：Rust 池 + 数据校验探针 + 流水自适应 + parquet 直出。

use std::path::PathBuf;
use std::sync::Arc;
use std::time::{Duration, Instant};

use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use tdx_net::{Channel, Pool, PoolConfig, Request};

fn read_codes(path: &str) -> Result<Vec<(u8, String)>> {
    let text = std::fs::read_to_string(path).context("读 codes 文件失败")?;
    Ok(text
        .lines()
        .filter_map(|l| {
            let l = l.trim();
            if l.is_empty() || l.starts_with('#') {
                return None;
            }
            let (m, c) = l.split_once(',')?;
            Some((m.parse().ok()?, c.trim().to_string()))
        })
        .collect())
}

fn read_hosts(path: &str) -> Result<Vec<String>> {
    let text = std::fs::read_to_string(path).context("读 hosts 文件失败")?;
    Ok(text
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(str::to_string)
        .collect())
}

fn quote_request(stocks: &[(u8, String)]) -> Request {
    let arr: Vec<Value> = stocks.iter().map(|(m, c)| json!([m, c])).collect();
    Request::new("GetSecurityQuotesCmd", json!({"stocks": arr}))
}

fn kline_request(market: u8, code: &str, count: u16) -> Request {
    Request::new(
        "MacKlineCmd",
        json!({
            "market": market,
            "code": code,
            "period": 7, // MIN_1
            "adjust": 0,
            "start": 0,
            "count": count,
            "times": 1,
        }),
    )
}

/// C1：冷启动全市场报价（可达 54,963 只），并写出 parquet。
pub async fn quotes(
    codes_path: &str,
    hosts_path: &str,
    conns: usize,
    depth: usize,
    out: Option<PathBuf>,
) -> Result<()> {
    let codes = read_codes(codes_path)?;
    let hosts = read_hosts(hosts_path)?;
    if codes.is_empty() || hosts.is_empty() {
        bail!("codes/hosts 不能为空");
    }
    let t0 = Instant::now();
    let mut cfg = PoolConfig {
        servers: hosts,
        channel: Channel::Std,
        port: Some(7709),
        timeout: Duration::from_secs(5),
        max_size: conns.max(1),
        min_size: 0,
        per_server_cap: 2,
        initial_depth: depth.max(1),
        max_depth: 16,
        ..Default::default()
    };
    cfg.probe = Some(quote_request(&codes[..1.min(codes.len())]));
    let pool = Arc::new(Pool::new(cfg));
    pool.warm(conns).await;
    let t_ready = t0.elapsed();

    let batches: Vec<Vec<(u8, String)>> = codes.chunks(80).map(|c| c.to_vec()).collect();
    let reqs: Vec<Request> = batches.iter().map(|b| quote_request(b)).collect();
    let t_fetch = Instant::now();
    let outcome = pool
        .pipeline(&reqs, Some(t_fetch + Duration::from_secs(300)))
        .await;
    let fetch_ms = t_fetch.elapsed();

    let mut rows = Vec::new();
    for r in &outcome.results {
        match r {
            Ok(Value::Array(a)) => rows.extend(a.iter().cloned()),
            Ok(_) => {}
            Err(e) => eprintln!("批次失败: {e}"),
        }
    }
    let mut pq_ms = 0.0;
    if let Some(path) = out {
        let t_pq = Instant::now();
        tdx_format::json_to_parquet("GetSecurityQuotesCmd", &rows, &path)?;
        pq_ms = t_pq.elapsed().as_secs_f64() * 1e3;
    }
    println!(
        "case=C1 rows={} requests={} ok={} error={} missing={} retries={} conns={} depth={} warm_ms={:.1} fetch_ms={:.1} parquet_ms={:.1} total_ms={:.1}",
        rows.len(),
        reqs.len(),
        outcome.results.iter().filter(|r| r.is_ok()).count(),
        outcome.results.iter().filter(|r| r.is_err()).count(),
        outcome.missing.len(),
        outcome.retries,
        conns,
        pool.depth().await,
        t_ready.as_secs_f64() * 1e3,
        fetch_ms.as_secs_f64() * 1e3,
        pq_ms,
        t0.elapsed().as_secs_f64() * 1e3,
    );
    pool.close().await;
    Ok(())
}

/// C2：冷启动全市场 1 分钟 K 线（MAC 0x122E）。
pub async fn klines(
    codes_path: &str,
    hosts_path: &str,
    count: u16,
    conns: usize,
    limit: Option<usize>,
    out: Option<PathBuf>,
) -> Result<()> {
    let mut codes = read_codes(codes_path)?;
    if let Some(n) = limit {
        codes.truncate(n);
    }
    let hosts = read_hosts(hosts_path)?;
    if codes.is_empty() || hosts.is_empty() {
        bail!("codes/hosts 不能为空");
    }
    let t0 = Instant::now();
    let mut cfg = PoolConfig {
        servers: hosts,
        channel: Channel::Mac,
        port: Some(7709),
        timeout: Duration::from_secs(5),
        max_size: conns.max(1),
        min_size: 0,
        per_server_cap: 2,
        initial_depth: 3,
        max_depth: 16,
        ..Default::default()
    };
    cfg.probe = Some(kline_request(codes[0].0, &codes[0].1, 1));
    let pool = Arc::new(Pool::new(cfg));
    pool.warm(conns).await;
    let t_ready = t0.elapsed();

    let reqs: Vec<Request> = codes
        .iter()
        .map(|(m, c)| kline_request(*m, c, count))
        .collect();
    let t_fetch = Instant::now();
    let outcome = pool
        .pipeline(&reqs, Some(t_fetch + Duration::from_secs(600)))
        .await;
    let fetch_ms = t_fetch.elapsed();
    let mut rows = Vec::new();
    for r in &outcome.results {
        match r {
            Ok(Value::Array(a)) => rows.extend(a.iter().cloned()),
            Ok(_) => {}
            Err(e) => eprintln!("批次失败: {e}"),
        }
    }
    let mut pq_ms = 0.0;
    if let Some(path) = out {
        let t_pq = Instant::now();
        tdx_format::json_to_parquet("MacKlineCmd", &rows, &path)?;
        pq_ms = t_pq.elapsed().as_secs_f64() * 1e3;
    }
    println!(
        "case=C2 rows={} syms={} bars_per_sym={} ok={} error={} missing={} retries={} conns={} depth={} warm_ms={:.1} fetch_ms={:.1} parquet_ms={:.1} total_ms={:.1}",
        rows.len(),
        codes.len(),
        count,
        outcome.results.iter().filter(|r| r.is_ok()).count(),
        outcome.results.iter().filter(|r| r.is_err()).count(),
        outcome.missing.len(),
        outcome.retries,
        conns,
        pool.depth().await,
        t_ready.as_secs_f64() * 1e3,
        fetch_ms.as_secs_f64() * 1e3,
        pq_ms,
        t0.elapsed().as_secs_f64() * 1e3,
    );
    pool.close().await;
    Ok(())
}
