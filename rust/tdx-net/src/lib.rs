//! 通达信标准通道 TCP：连接 + 3 条握手 + 帧收发 + zlib 解压。
//!
//! 与 Python 版 `pool/connection.py` + `protocol/frame.py` 对齐。

use std::time::Duration;

use anyhow::{anyhow, bail, Context, Result};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;

/// 帧头 16 字节：`<IIIHH` = magic / seq_id / method / zipsize / unzipsize。
pub const HEADER_SIZE: usize = 16;

const SETUP_HEX: [&str; 3] = [
    "0c0218930001030003000d0001",
    "0c0218940001030003000d0002",
    "0c031899000120002000db0fd5d0c9ccd6a4a8af0000008fc22540130000d500c9ccbdf0d7ea00000002",
];

fn hex_decode(s: &str) -> Vec<u8> {
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).expect("hex"))
        .collect()
}

pub struct Conn {
    stream: TcpStream,
    pub host: String,
}

impl Conn {
    /// TCP 连接 + 3 条握手（响应丢弃）。
    pub async fn connect(host: &str, port: u16, timeout: Duration) -> Result<Self> {
        let stream = tokio::time::timeout(timeout, TcpStream::connect((host, port)))
            .await
            .map_err(|_| anyhow!("连接超时 {host}:{port}"))?
            .with_context(|| format!("连接失败 {host}:{port}"))?;
        let _ = stream.set_nodelay(true);
        let mut conn = Conn {
            stream,
            host: host.to_string(),
        };
        for hex in SETUP_HEX {
            let cmd = hex_decode(hex);
            conn.stream.write_all(&cmd).await?;
            let _ = conn.read_frame().await?;
        }
        Ok(conn)
    }

    /// 读一帧：16B 头 + zipsize 字节 body（必要时 zlib 解压）。
    pub async fn read_frame(&mut self) -> Result<Vec<u8>> {
        let mut hdr = [0u8; HEADER_SIZE];
        self.stream.read_exact(&mut hdr).await?;
        let zipsize = u16::from_le_bytes([hdr[12], hdr[13]]) as usize;
        let unzipsize = u16::from_le_bytes([hdr[14], hdr[15]]) as usize;
        let mut body = vec![0u8; zipsize];
        self.stream.read_exact(&mut body).await?;
        if zipsize == unzipsize {
            return Ok(body);
        }
        use std::io::Read;
        let mut out = Vec::with_capacity(unzipsize);
        flate2::read::ZlibDecoder::new(&body[..])
            .read_to_end(&mut out)
            .context("zlib 解压失败")?;
        Ok(out)
    }

    /// 批量报价（≤80 只/次）：发请求 → 读帧 → 解析。
    pub async fn fetch_quotes(
        &mut self,
        stocks: &[(u8, String)],
    ) -> Result<Vec<tdx_proto::QuoteRow>> {
        let req = tdx_proto::build_quotes_request(stocks);
        self.stream.write_all(&req).await?;
        let body = self.read_frame().await?;
        tdx_proto::parse_quotes(&body).map_err(|e| anyhow!("解析失败: {e}"))
    }

    /// 流水线批量报价：每个批次 = 一次 80 只请求。
    ///
    /// `depth` 个请求**连续发出再按序收回**（帧自描述长度、按序应答，协议允许）。
    /// M0 实测：串行 request→response 会被 RTT 吃死（比 Python 的流水线慢 2.6 倍），
    /// 流水深度是这类「多次往返」负载的第一性能要素。
    pub async fn fetch_quotes_pipelined(
        &mut self,
        batches: &[Vec<(u8, String)>],
        depth: usize,
    ) -> Result<Vec<tdx_proto::QuoteRow>> {
        let depth = depth.max(1);
        let mut rows = Vec::new();
        for group in batches.chunks(depth) {
            for b in group {
                let req = tdx_proto::build_quotes_request(b);
                self.stream.write_all(&req).await?;
            }
            for _ in group {
                let body = self.read_frame().await?;
                rows.extend(tdx_proto::parse_quotes(&body).map_err(|e| anyhow!("解析失败: {e}"))?);
            }
        }
        Ok(rows)
    }

    pub async fn close(&mut self) {
        let _ = self.stream.shutdown().await;
    }
}

/// 一次性请求（spike 用）：连接 → 取一批报价 → 关连接。
pub async fn fetch_quotes_once(
    host: &str,
    port: u16,
    stocks: &[(u8, String)],
    timeout: Duration,
) -> Result<Vec<tdx_proto::QuoteRow>> {
    if stocks.is_empty() {
        bail!("stocks 不能为空");
    }
    let mut conn = Conn::connect(host, port, timeout).await?;
    let rows = conn.fetch_quotes(stocks).await?;
    conn.close().await;
    Ok(rows)
}
