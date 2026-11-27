//! 分时：标准通道 0x013000（历史/当日同命令）+ MAC 0x122D 单日分时图。

use crate::cursor::Cursor;
use crate::frame::{mac_request, MAC_HEAD_FLAG};
use crate::transaction::{pad6, pad22};
use crate::types::MinuteBar;

/// 标准通道分时请求（0x013000，12B 头 + `<IB6s`）。
pub fn build_minute_request(date: u32, market: u8, code: &str) -> Vec<u8> {
    let mut buf = Vec::from(&b"\x0c\x01\x30\x00\x01\x01\x0d\x00\x0d\x00\xb4\x0f"[..]);
    buf.extend_from_slice(&date.to_le_bytes());
    buf.push(market);
    buf.extend_from_slice(&pad6(code));
    buf
}

/// 解析分时 body（跳过 6B 头；价格差分累加，时间按序合成）。
pub fn parse_minute_body(body: &[u8], skip: usize) -> Result<Vec<MinuteBar>, String> {
    let mut cur = Cursor::new(body);
    let num = cur.u16()? as usize;
    cur.pos = skip;
    let mut last_price: i64 = 0;
    let mut bars = Vec::with_capacity(num);
    for idx in 0..num {
        let price_diff = cur.varint()?;
        let _unknown = cur.varint()?; // 协议第2字段(unknown)
        let vol = cur.varint()?;
        last_price += price_diff;
        // 合成时间: 前120条=09:30~11:29, 后120条=13:00~14:59
        let (hour, minute) = if idx < 120 {
            (9 + (30 + idx as i64) / 60, (30 + idx as i64) % 60)
        } else {
            (13 + (idx as i64 - 120) / 60, (idx as i64 - 120) % 60)
        };
        bars.push(MinuteBar {
            price: last_price as f64 / 100.0,
            vol: vol as f64,
            avg_price: 0.0,
            hour,
            minute,
            symbol: String::new(),
            market: 0,
            code: String::new(),
            date: 0,
            fields: Default::default(),
            day_offset: 0,
        });
    }
    Ok(bars)
}

/// MAC 单日分时图请求（0x122D，body `<H22sI5H`）。
pub fn build_mac_tickchart_request(market: u16, code: &str, date: u32) -> Vec<u8> {
    let mut body = Vec::with_capacity(38);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad22(code));
    body.extend_from_slice(&date.to_le_bytes());
    body.extend_from_slice(&1u16.to_le_bytes()); // flag
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    mac_request(0x122D, &body, MAC_HEAD_FLAG)
}

/// 解析 MAC 分时图（头部 35B，每 tick 18B: minutes+price+avg+vol+momentum）。
pub fn parse_mac_tickchart(body: &[u8]) -> Result<Vec<MinuteBar>, String> {
    if body.len() < 35 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    let _market = cur.u16()?;
    let _code = cur.bytes(22)?;
    let _query_date = cur.u32()?;
    let _reserved = cur.u8()?;
    let _ref_price = cur.f32()?;
    let count = cur.u16()? as usize;
    let count = count.min(240).min(body.len().saturating_sub(35) / 18);
    if count == 0 {
        return Ok(vec![]);
    }
    let mut bars = Vec::with_capacity(count);
    for i in 0..count {
        let offset = 35 + i * 18;
        let mut c = Cursor::new(body);
        c.pos = offset;
        let minutes = c.u16()? as i64;
        let price = c.f32()? as f64;
        let avg = c.f32()? as f64;
        let vol = c.u32()? as i64;
        let _momentum = c.f32()?;
        bars.push(MinuteBar {
            price,
            vol: vol as f64,
            avg_price: avg,
            hour: minutes / 60 % 24,
            minute: minutes % 60,
            symbol: String::new(),
            market: 0,
            code: String::new(),
            date: 0,
            fields: Default::default(),
            day_offset: 0,
        });
    }
    Ok(bars)
}
