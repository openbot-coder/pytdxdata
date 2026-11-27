//! 字节游标：顺序读取 u8/u16/u32/i16/f32/f64/定长字节/变长整数/自定义浮点。

use crate::primitives::{decode_volume, get_price};

pub struct Cursor<'a> {
    pub data: &'a [u8],
    pub pos: usize,
}

impl<'a> Cursor<'a> {
    pub fn new(data: &'a [u8]) -> Self {
        Cursor { data, pos: 0 }
    }

    fn take(&mut self, n: usize, what: &str) -> Result<&'a [u8], String> {
        if self.pos + n > self.data.len() {
            return Err(format!("{what} 截断 @{}", self.pos));
        }
        let s = &self.data[self.pos..self.pos + n];
        self.pos += n;
        Ok(s)
    }

    pub fn skip(&mut self, n: usize) -> Result<(), String> {
        self.take(n, "skip").map(|_| ())
    }

    pub fn u8(&mut self) -> Result<u8, String> {
        Ok(self.take(1, "u8")?[0])
    }

    pub fn u16(&mut self) -> Result<u16, String> {
        let b = self.take(2, "u16")?;
        Ok(u16::from_le_bytes([b[0], b[1]]))
    }

    pub fn u32(&mut self) -> Result<u32, String> {
        let b = self.take(4, "u32")?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    pub fn i16(&mut self) -> Result<i16, String> {
        Ok(self.u16()? as i16)
    }

    pub fn i32(&mut self) -> Result<i32, String> {
        Ok(self.u32()? as i32)
    }

    pub fn f32(&mut self) -> Result<f32, String> {
        Ok(f32::from_bits(self.u32()?))
    }

    pub fn f64(&mut self) -> Result<f64, String> {
        let b = self.take(8, "f64")?;
        Ok(f64::from_le_bytes(b.try_into().unwrap()))
    }

    pub fn bytes(&mut self, n: usize) -> Result<&'a [u8], String> {
        self.take(n, "bytes")
    }

    /// 变长有符号整数（通达信价格编码）。
    pub fn varint(&mut self) -> Result<i64, String> {
        let (v, pos) = get_price(self.data, self.pos)?;
        self.pos = pos;
        Ok(v)
    }

    /// 4 字节自定义浮点（成交量/股本）。
    pub fn volume(&mut self) -> Result<f64, String> {
        Ok(decode_volume(self.u32()?))
    }

    pub fn remaining(&self) -> usize {
        self.data.len().saturating_sub(self.pos)
    }
}

/// GBK 解码（错误替换为 U+FFFD），尾部 \0 剥除。与 Python
/// `bytes.decode("gbk", errors="replace").rstrip("\x00")` 同口径。
pub fn decode_gbk(bytes: &[u8]) -> String {
    let (s, _, _) = encoding_rs::GBK.decode(bytes);
    s.trim_end_matches('\0').to_string()
}

/// UTF-8 解码（无损），尾部 \0 剥除。
pub fn decode_utf8(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes)
        .trim_end_matches('\0')
        .to_string()
}
