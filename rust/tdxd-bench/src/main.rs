//! M0 spike 基准：Rust 侧冷启动 / 解析吞吐 / parquet 写入。
//!
//! ```text
//! tdxd-bench parse <body.bin> [iters]
//! tdxd-bench fetch <codes.txt> <host> [port] [conns] [out.parquet]
//! ```
//! codes.txt 每行 `market,code`（如 `1,600000`）。

mod failover;
mod pool_cmd;

use std::path::PathBuf;
use std::time::{Duration, Instant};

use anyhow::{bail, Context, Result};
use tokio::task::JoinSet;

fn main() -> Result<()> {
    let t_start = Instant::now();
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(|s| s.as_str()) {
        Some("parse") => {
            let body_path = args.get(2).context("parse <body.bin> [iters]")?;
            let iters: usize = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(1000);
            let body = std::fs::read(body_path).context("读 body 文件失败")?;
            let rows = tdx_proto::parse_quotes(&body).map_err(|e| anyhow::anyhow!(e))?;
            println!("rows_per_parse={}", rows.len());
            let t0 = Instant::now();
            let mut sink = 0usize;
            for _ in 0..iters {
                sink += tdx_proto::parse_quotes(&body)
                    .map_err(|e| anyhow::anyhow!(e))?
                    .len();
            }
            let el = t0.elapsed();
            println!(
                "iters={iters} total_rows={sink} elapsed_ms={:.3} us_per_parse={:.2} rows_per_sec={:.0}",
                el.as_secs_f64() * 1e3,
                el.as_secs_f64() * 1e6 / iters as f64,
                sink as f64 / el.as_secs_f64()
            );
        }
        Some("fetch") => {
            let codes_path = args
                .get(2)
                .context("fetch <codes.txt> <host> [port] [conns] [out]")?;
            let host = args.get(3).context("fetch <codes.txt> <host> ...")?;
            let port: u16 = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(7709);
            let n_conns: usize = args.get(5).and_then(|s| s.parse().ok()).unwrap_or(12);
            let out = args.get(6).map(PathBuf::from);
            let depth: usize = args.get(7).and_then(|s| s.parse().ok()).unwrap_or(3);
            let codes = read_codes(codes_path)?;
            let rt = tokio::runtime::Builder::new_multi_thread()
                .worker_threads(n_conns.max(4))
                .enable_all()
                .build()?;
            rt.block_on(run_fetch(host, port, n_conns, depth, codes, out, t_start))?;
        }
        Some("pool") => {
            let codes = args
                .get(2)
                .context("pool <codes.txt> <hosts.txt> [conns] [depth] [out.parquet]")?;
            let hosts = args.get(3).context("pool <codes.txt> <hosts.txt> ...")?;
            let conns: usize = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(12);
            let depth: usize = args.get(5).and_then(|s| s.parse().ok()).unwrap_or(3);
            let out = args.get(6).map(PathBuf::from);
            rt_block_on(pool_cmd::quotes(codes, hosts, conns, depth, out))?;
        }
        Some("kline") => {
            let codes = args
                .get(2)
                .context("kline <codes.txt> <hosts.txt> [count] [conns] [limit] [out.parquet]")?;
            let hosts = args.get(3).context("kline <codes.txt> <hosts.txt> ...")?;
            let count: u16 = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(240);
            let conns: usize = args.get(5).and_then(|s| s.parse().ok()).unwrap_or(12);
            let limit: Option<usize> = args.get(6).and_then(|s| s.parse().ok());
            let out = args.get(7).map(PathBuf::from);
            rt_block_on(pool_cmd::klines(codes, hosts, count, conns, limit, out))?;
        }
        Some("failover") => {
            let case = args.get(2).map(String::as_str).unwrap_or("f1");
            let n_hosts: usize = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(16);
            let n_req: usize = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(3000);
            let die_at_ms: u64 = args.get(5).and_then(|s| s.parse().ok()).unwrap_or(250);
            let rt = tokio::runtime::Builder::new_multi_thread()
                .worker_threads(8)
                .enable_all()
                .build()?;
            match case {
                "f1" => rt.block_on(failover::f1(
                    n_hosts,
                    n_req,
                    n_hosts / 4,
                    Duration::from_millis(die_at_ms),
                ))?,
                "f2" => rt.block_on(failover::f2(n_hosts))?,
                _ => bail!("failover 只支持 f1 | f2"),
            }
        }
        _ => {
            bail!("用法: tdxd-bench parse <body.bin> [iters] | fetch <codes.txt> <host> [port] [conns] [out.parquet] [depth] | failover f1|f2 [hosts] [requests]")
        }
    }
    Ok(())
}

fn read_codes(path: &str) -> Result<Vec<(u8, String)>> {
    let text = std::fs::read_to_string(path).context("读 codes 文件失败")?;
    let mut out = Vec::new();
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let (m, c) = line
            .split_once(',')
            .context("codes 行格式应为 market,code")?;
        out.push((m.trim().parse()?, c.trim().to_string()));
    }
    Ok(out)
}

async fn run_fetch(
    host: &str,
    port: u16,
    n_conns: usize,
    depth: usize,
    codes: Vec<(u8, String)>,
    out: Option<PathBuf>,
    t_start: Instant,
) -> Result<()> {
    let batches: Vec<Vec<(u8, String)>> = codes.chunks(80).map(|c| c.to_vec()).collect();
    let n_req = batches.len();

    // 阶段 1：并行建连（冷启动关键路径）
    let t_conn0 = Instant::now();
    let mut set = JoinSet::new();
    for _ in 0..n_conns {
        let host = host.to_string();
        set.spawn(async move { tdx_net::Conn::connect(&host, port, Duration::from_secs(5)).await });
    }
    let mut conns = Vec::new();
    while let Some(r) = set.join_next().await {
        match r? {
            Ok(c) => conns.push(c),
            Err(e) => eprintln!("连接失败: {e:#}"),
        }
    }
    if conns.is_empty() {
        bail!("没有可用连接");
    }
    let t_connect = t_conn0.elapsed();

    // 阶段 2：按轮转把批次分给连接，各自顺序拉取
    let mut assigned: Vec<Vec<Vec<(u8, String)>>> = vec![Vec::new(); conns.len()];
    for (i, b) in batches.into_iter().enumerate() {
        assigned[i % conns.len()].push(b);
    }
    let t_fetch0 = Instant::now();
    let mut set2 = JoinSet::new();
    for (conn, my) in conns.into_iter().zip(assigned) {
        set2.spawn(async move {
            let mut conn = conn;
            let mut rows = Vec::new();
            rows.extend(conn.fetch_quotes_pipelined(&my, depth).await?);
            conn.close().await;
            Ok::<_, anyhow::Error>(rows)
        });
    }
    let mut all_rows = Vec::new();
    while let Some(r) = set2.join_next().await {
        all_rows.extend(r??);
    }
    let t_fetch = t_fetch0.elapsed();

    // 阶段 3：parquet
    let t_pq0 = Instant::now();
    let mut pq_ms = 0.0;
    if let Some(p) = out {
        tdx_format::write_parquet(&all_rows, &p)?;
        pq_ms = t_pq0.elapsed().as_secs_f64() * 1e3;
        println!("parquet={:?} rows={}", p, all_rows.len());
    }

    let total_ms = t_start.elapsed().as_secs_f64() * 1e3;
    println!(
        "rows={} requests={} conns={} depth={} connect_ms={:.1} fetch_ms={:.1} parquet_ms={:.1} total_ms={:.1} (含进程启动)",
        all_rows.len(),
        n_req,
        n_conns,
        depth,
        t_connect.as_secs_f64() * 1e3,
        t_fetch.as_secs_f64() * 1e3,
        pq_ms,
        total_ms
    );
    Ok(())
}

fn rt_block_on<F: std::future::Future>(f: F) -> F::Output {
    tokio::runtime::Builder::new_multi_thread()
        .worker_threads(12)
        .enable_all()
        .build()
        .unwrap()
        .block_on(f)
}
