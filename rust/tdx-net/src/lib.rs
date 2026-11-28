//! tdx-net：tokio 连接池、三通道、流水线自适应、健康度/熔断、对冲请求。
//!
//! M0 阶段的 `Conn::fetch_quotes*` 接口保留，`tdxd-bench` 无需改动。

pub mod conn;
pub mod error;
pub mod health;
pub mod pool;

pub use conn::{fetch_quotes_once, Channel, Conn, Request};
pub use error::{DataError, ErrorKind};
pub use health::{Health, HealthConfig};
pub use pool::{Borrowed, PipelineOutcome, Pool, PoolConfig, PoolStats};

/// M0 兼容常量：响应帧头 16 字节。
pub const HEADER_SIZE: usize = tdx_proto::frame::HEADER_SIZE;
