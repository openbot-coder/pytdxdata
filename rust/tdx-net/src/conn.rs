//! 单条 TCP 连接：三通道握手 + 帧收发 + 单请求/流水线执行。
//!
//! 标准/MAC 走 7709 + 3 条 setup 握手；EX 走 7727 + 0x2454 login + 首字节改写。
//! 响应 16B 头三通道共用，按需 zlib 解压。

use std::time::Duration;

use anyhow::{anyhow, bail, Result};
use serde_json::Value;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;

use crate::error::DataError;
use tdx_proto::frame::{self, HEADER_SIZE};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Channel {
    #[default]
    Std,
    Mac,
    Ex,
}

impl Channel {
    pub fn as_str(self) -> &'static str {
        match self {
            Channel::Std => "std",
            Channel::Mac => "mac",
            Channel::Ex => "ex",
        }
    }

    pub fn default_port(self) -> u16 {
        match self {
            Channel::Std | Channel::Mac => 7709,
            Channel::Ex => 7727,
        }
    }
}

const SETUP_HEX: [&str; 3] = [
    "0c0218930001030003000d0001",
    "0c0218940001030003000d0002",
    "0c031899000120002000db0fd5d0c9ccd6a4a8af0000008fc22540130000d500c9ccbdf0d7ea00000002",
];

/// EX login 0x2454 的 80B body（Python `pool/ex_connection.py` 实测样板）。
const EX_LOGIN_BODY: &str = concat!(
    "e5bb1c2fafe52594",
    "1f32c6e5d53dfb41",
    "5b734cc9cdbf0ac9",
    "2021bfdd1eb06d22",
    "d008884c1611cb13",
    "78f6abd824d899d2",
    "1f32c6e5d53dfb41",
    "1f32c6e5d53dfb41",
    "a9325ac935dc0837",
    "335a16e4ce17c1bb",
);

fn hex_decode(s: &str) -> Vec<u8> {
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).expect("hex 合法"))
        .collect()
}

/// 一次流水线里的一条请求。`cmd` + `args` 走 M1 的 replay 构造/解析，41 Cmd 全覆盖。
#[derive(Debug, Clone)]
pub struct Request {
    pub cmd: String,
    pub args: Value,
}

impl Request {
    pub fn new(cmd: impl Into<String>, args: Value) -> Self {
        Self {
            cmd: cmd.into(),
            args,
        }
    }

    fn build(&self, channel: Channel) -> Result<Vec<u8>, DataError> {
        tdx_proto::replay_build(&self.cmd, &self.args, channel.as_str())
            .map_err(|e| DataError::protocol("", format!("构造 {} 请求失败: {e}", self.cmd)))
    }

    fn parse(&self, body: &[u8]) -> Result<Value, DataError> {
        tdx_proto::replay_parse(&self.cmd, &self.args, body)
            .map_err(|e| DataError::data("", format!("解析 {} 响应失败: {e}", self.cmd)))
    }
}

pub struct Conn {
    stream: TcpStream,
    pub host: String,
    pub channel: Channel,
    pub timeout: Duration,
    pub last_used: std::time::Instant,
}

impl Conn {
    /// M0 兼容入口：标准通道连接（tdxd-bench 无需改动）。
    pub async fn connect(host: &str, port: u16, timeout: Duration) -> Result<Self, DataError> {
        Self::connect_channel(host, port, Channel::Std, timeout).await
    }

    /// 连接 + 握手。握手失败的 socket 直接丢弃，不留半开连接。
    pub async fn connect_channel(
        host: &str,
        port: u16,
        channel: Channel,
        timeout: Duration,
    ) -> Result<Self, DataError> {
        let addr = (host, port);
        let stream = tokio::time::timeout(timeout, TcpStream::connect(addr))
            .await
            .map_err(|_| DataError::network(host, format!("连接超时 {host}:{port}")))?
            .map_err(|e| DataError::network(host, format!("连接失败 {host}:{port}: {e}")))?;
        let _ = stream.set_nodelay(true);
        let mut conn = Self {
            stream,
            host: host.to_string(),
            channel,
            timeout,
            last_used: std::time::Instant::now(),
        };
        match channel {
            Channel::Std | Channel::Mac => {
                // 与 Python 一致：握手失败不致命（部分服务器不回 setup），但单步有超时。
                for hex in SETUP_HEX {
                    let req = hex_decode(hex);
                    let _ = tokio::time::timeout(timeout, async {
                        conn.stream.write_all(&req).await?;
                        conn.read_frame_inner().await?;
                        Ok::<_, DataError>(())
                    })
                    .await;
                }
            }
            Channel::Ex => {
                let login = frame::ex_frame(0x2454, &hex_decode(EX_LOGIN_BODY));
                tokio::time::timeout(timeout, async {
                    conn.stream.write_all(&login).await?;
                    conn.read_frame_inner().await
                })
                .await
                .map_err(|_| DataError::network(host, "EX login 超时"))?
                .map_err(|e| DataError::network(host, format!("EX login 失败: {e}")))?;
            }
        }
        Ok(conn)
    }

    pub async fn close(&mut self) {
        let _ = self.stream.shutdown().await;
    }

    /// 读一帧：16B 头 + body + 按需解压。带连接级超时，半开连接不会挂死。
    async fn read_frame_inner(&mut self) -> Result<Vec<u8>, DataError> {
        let mut hdr = [0u8; HEADER_SIZE];
        self.stream
            .read_exact(&mut hdr)
            .await
            .map_err(|e| DataError::network(&self.host, format!("读帧头失败: {e}")))?;
        let h = frame::parse_header(&hdr).map_err(|e| DataError::protocol(&self.host, e))?;
        let mut body = vec![0u8; h.zipsize as usize];
        self.stream
            .read_exact(&mut body)
            .await
            .map_err(|e| DataError::network(&self.host, format!("读帧体失败: {e}")))?;
        frame::decompress_body(&h, &body).map_err(|e| DataError::protocol(&self.host, e))
    }

    async fn read_frame(&mut self) -> Result<Vec<u8>, DataError> {
        tokio::time::timeout(self.timeout, self.read_frame_inner())
            .await
            .map_err(|_| DataError::network(&self.host, "读帧超时"))?
    }

    /// 帧首字节改写（EX 通道 0x1C → 0x01）。
    fn rewrite(&self, req: Vec<u8>) -> Vec<u8> {
        if self.channel == Channel::Ex {
            frame::ex_rewrite(req)
        } else {
            req
        }
    }

    /// 单请求：构造 → 发送 → 收帧 → 解析。
    pub async fn execute(&mut self, req: &Request) -> Result<Value, DataError> {
        let bytes = self.rewrite(req.build(self.channel)?);
        self.stream
            .write_all(&bytes)
            .await
            .map_err(|e| DataError::network(&self.host, format!("发送请求失败: {e}")))?;
        let body = self.read_frame().await?;
        self.last_used = std::time::Instant::now();
        req.parse(&body)
    }

    /// 流水线：连续发出 depth 条请求，再按序收回。
    ///
    /// 协议帧自描述长度且按序应答，省掉 (N-1) 次 RTT。M0 实测这是第一性能要素。
    /// 返回与输入等长同序的 Result，单点失败不影响其余项（便于缺片显式化）。
    pub async fn execute_pipeline(
        &mut self,
        reqs: &[Request],
        deadline: Option<std::time::Instant>,
    ) -> Vec<Result<Value, DataError>> {
        if reqs.is_empty() {
            return Vec::new();
        }
        let mut built = Vec::with_capacity(reqs.len());
        for r in reqs {
            match r.build(self.channel) {
                Ok(b) => built.push(self.rewrite(b)),
                Err(e) => {
                    return vec![Err(e); reqs.len()];
                }
            }
        }
        for b in &built {
            if let Err(e) = self.stream.write_all(b).await {
                let err = DataError::network(&self.host, format!("流水线发送失败: {e}"));
                return vec![Err(err); reqs.len()];
            }
        }
        let mut out = Vec::with_capacity(reqs.len());
        for (i, r) in reqs.iter().enumerate() {
            let budget = match deadline {
                Some(d) => match d.checked_duration_since(std::time::Instant::now()) {
                    Some(rem) => rem,
                    None => {
                        out.push(Err(DataError::schedule("流水线超过整体 deadline")));
                        continue;
                    }
                },
                None => self.timeout,
            };
            let body = match tokio::time::timeout(budget, self.read_frame_inner()).await {
                Ok(Ok(b)) => b,
                Ok(Err(e)) => {
                    out.push(Err(e));
                    // 响应流已错配：剩余项全部标为失败，连接由调用方丢弃。
                    for _ in reqs.iter().skip(i + 1) {
                        out.push(Err(DataError::network(
                            &self.host,
                            "流水线响应流已错配，本连接必须丢弃",
                        )));
                    }
                    self.last_used = std::time::Instant::now();
                    return out;
                }
                Err(_) => {
                    out.push(Err(DataError::network(&self.host, "流水线读帧超时")));
                    for _ in reqs.iter().skip(i + 1) {
                        out.push(Err(DataError::network(
                            &self.host,
                            "流水线超时后剩余请求不再读取",
                        )));
                    }
                    self.last_used = std::time::Instant::now();
                    return out;
                }
            };
            out.push(r.parse(&body));
        }
        self.last_used = std::time::Instant::now();
        out
    }

    // ---- M0 兼容层：tdxd-bench 仍按旧接口调用 ----

    pub async fn fetch_quotes(
        &mut self,
        stocks: &[(u8, String)],
    ) -> Result<Vec<tdx_proto::QuoteRow>> {
        let stocks: Vec<Value> = stocks
            .iter()
            .map(|(m, c)| serde_json::json!([m, c]))
            .collect();
        let req = Request::new(
            "GetSecurityQuotesCmd",
            serde_json::json!({"stocks": stocks}),
        );
        let v = self
            .execute(&req)
            .await
            .map_err(|e| anyhow!(e.to_string()))?;
        parse_quote_rows(&v)
    }

    pub async fn fetch_quotes_pipelined(
        &mut self,
        batches: &[Vec<(u8, String)>],
        depth: usize,
    ) -> Result<Vec<tdx_proto::QuoteRow>> {
        let depth = depth.max(1);
        let mut rows = Vec::new();
        for group in batches.chunks(depth) {
            let reqs: Vec<Request> = group
                .iter()
                .map(|b| {
                    let stocks: Vec<Value> =
                        b.iter().map(|(m, c)| serde_json::json!([m, c])).collect();
                    Request::new(
                        "GetSecurityQuotesCmd",
                        serde_json::json!({"stocks": stocks}),
                    )
                })
                .collect();
            for r in self.execute_pipeline(&reqs, None).await {
                rows.extend(parse_quote_rows(&r.map_err(|e| anyhow!(e.to_string()))?)?);
            }
        }
        Ok(rows)
    }
}

/// M1 replay JSON → M0 QuoteRow（共享实现在 tdx-proto）。
fn parse_quote_rows(v: &Value) -> Result<Vec<tdx_proto::QuoteRow>> {
    tdx_proto::quote_rows_from_json(v).map_err(|e| anyhow!(e))
}

/// 一次性请求（兼容 M0）：连接 → 取一批报价 → 关连接。
pub async fn fetch_quotes_once(
    host: &str,
    port: u16,
    stocks: &[(u8, String)],
    timeout: Duration,
) -> Result<Vec<tdx_proto::QuoteRow>> {
    if stocks.is_empty() {
        bail!("stocks 不能为空");
    }
    let mut conn = Conn::connect_channel(host, port, Channel::Std, timeout).await?;
    let rows = conn.fetch_quotes(stocks).await?;
    conn.close().await;
    Ok(rows)
}
