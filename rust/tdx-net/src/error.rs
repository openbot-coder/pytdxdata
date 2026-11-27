//! 错误分类：网络 / 协议 / 数据。1.0 要求「全灭明确失败、可编程处理」。

use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ErrorKind {
    /// TCP/握手/超时/连接被关闭——可换主机重试。
    Network,
    /// 帧头、解压、请求构造失败——通常不可重试。
    Protocol,
    /// 响应数据缺失或非法（握手成功但 num=0 也算）——换主机可试。
    Data,
    /// 池满、熔断、deadline 等调度错误。
    Schedule,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DataError {
    pub kind: ErrorKind,
    pub host: String,
    pub msg: String,
}

impl DataError {
    pub fn new(kind: ErrorKind, host: impl Into<String>, msg: impl Into<String>) -> Self {
        Self {
            kind,
            host: host.into(),
            msg: msg.into(),
        }
    }

    pub fn network(host: impl Into<String>, msg: impl Into<String>) -> Self {
        Self::new(ErrorKind::Network, host, msg)
    }

    pub fn protocol(host: impl Into<String>, msg: impl Into<String>) -> Self {
        Self::new(ErrorKind::Protocol, host, msg)
    }

    pub fn data(host: impl Into<String>, msg: impl Into<String>) -> Self {
        Self::new(ErrorKind::Data, host, msg)
    }

    pub fn schedule(msg: impl Into<String>) -> Self {
        Self::new(ErrorKind::Schedule, "", msg)
    }

    /// early eof / broken pipe / connection reset ——流水深度过深的典型信号。
    pub fn is_dead_connection(&self) -> bool {
        let m = self.msg.to_ascii_lowercase();
        self.kind == ErrorKind::Network
            && (m.contains("early eof")
                || m.contains("broken pipe")
                || m.contains("connection reset")
                || m.contains("10053")
                || m.contains("10054")
                || m.contains("软件中止")
                || m.contains("强迫关闭")
                || m.contains("响应流已错配")
                || m.contains("连接被关闭"))
    }
}

impl fmt::Display for DataError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:?}({}) {}", self.kind, self.host, self.msg)
    }
}

impl std::error::Error for DataError {}

impl From<anyhow::Error> for DataError {
    fn from(e: anyhow::Error) -> Self {
        Self::network("", e.to_string())
    }
}

impl From<std::io::Error> for DataError {
    fn from(e: std::io::Error) -> Self {
        Self::network("", e.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classify_dead_connection() {
        assert!(DataError::network("h1", "early eof").is_dead_connection());
        assert!(DataError::network("h1", "Connection reset by peer").is_dead_connection());
        assert!(!DataError::network("h1", "connect timeout").is_dead_connection());
        assert!(!DataError::data("h1", "early eof").is_dead_connection());
    }
}
