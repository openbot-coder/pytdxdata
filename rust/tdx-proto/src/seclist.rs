//! 证券清单：数量 0x044E / 分页列表 0x0450（1000 条/页，29B/条）。

use crate::cursor::{decode_gbk, decode_utf8, Cursor};
use crate::primitives::decode_volume;
use crate::types::SecurityInfo;

/// 数量请求（12B 头 + market(H) + 4B 尾）。注意总量 18B。
pub fn build_count_request(market: u16) -> Vec<u8> {
    let mut buf = Vec::from(&b"\x0c\x0c\x18\x6c\x00\x01\x08\x00\x08\x00\x4e\x04"[..]);
    buf.extend_from_slice(&market.to_le_bytes());
    buf.extend_from_slice(&0x0133_c775u32.to_le_bytes());
    buf
}

pub fn parse_count(body: &[u8]) -> Result<i64, String> {
    let mut cur = Cursor::new(body);
    Ok(cur.u16()? as i64)
}

/// 列表请求（12B 头 + market(H) + start(H) = **16 字节**，多塞字节会吃掉下一请求）。
pub fn build_list_request(market: u16, start: u16) -> Vec<u8> {
    let mut buf = Vec::from(&b"\x0c\x01\x18\x64\x01\x01\x06\x00\x06\x00\x50\x04"[..]);
    buf.extend_from_slice(&market.to_le_bytes());
    buf.extend_from_slice(&start.to_le_bytes());
    buf
}

/// 解析证券列表（29B/条：`<6sH8s4sBI4s`）。
pub fn parse_list(body: &[u8], market: i64) -> Result<Vec<SecurityInfo>, String> {
    let mut cur = Cursor::new(body);
    let num = cur.u16()? as usize;
    let mut out = Vec::with_capacity(num);
    for _ in 0..num {
        let code_bytes = cur.bytes(6)?;
        let volunit = cur.u16()? as i64;
        let name_bytes = cur.bytes(8)?;
        let _u1 = cur.bytes(4)?;
        let decimal_point = cur.u8()? as i64;
        let pre_close_raw = cur.u32()?;
        let _u2 = cur.bytes(4)?;
        out.push(SecurityInfo {
            market,
            code: decode_utf8(code_bytes),
            name: decode_gbk(name_bytes),
            volunit,
            decimal_point,
            pre_close: decode_volume(pre_close_raw),
            symbol: String::new(),
            kind: String::new(),
        });
    }
    Ok(out)
}
