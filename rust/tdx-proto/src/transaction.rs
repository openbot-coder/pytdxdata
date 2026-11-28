//! 逐笔成交：标准当日 0x170801（含笔数）/ 标准历史 0x013001 / MAC 0x122F。

use crate::cursor::Cursor;
use crate::datetime::get_time;
use crate::frame::mac_request;
use crate::primitives::has_order_count;
use crate::types::TransactionRecord;

pub fn pad6(code: &str) -> [u8; 6] {
    let mut c = [0u8; 6];
    let b = code.as_bytes();
    let len = b.len().min(6);
    c[..len].copy_from_slice(&b[..len]);
    c
}

pub fn pad22(code: &str) -> [u8; 22] {
    let mut c = [0u8; 22];
    let b = code.as_bytes();
    let len = b.len().min(22);
    c[..len].copy_from_slice(&b[..len]);
    c
}

fn hhmmss(h: i64, m: i64, s: i64) -> String {
    format!("{h:02}:{m:02}:{s:02}")
}

/// 标准通道当日逐笔（0x170801）。请求头 12B 固定 hex + `<H6sHH`。
pub fn build_std_tick_request(market: u16, code: &str, start: u16, count: u16) -> Vec<u8> {
    let mut buf = Vec::from(&b"\x0c\x17\x08\x01\x01\x01\x0e\x00\x0e\x00\xc5\x0f"[..]);
    buf.extend_from_slice(&market.to_le_bytes());
    buf.extend_from_slice(&pad6(code));
    buf.extend_from_slice(&start.to_le_bytes());
    buf.extend_from_slice(&count.to_le_bytes());
    buf
}

pub fn parse_std_ticks(
    body: &[u8],
    market: i64,
    code: &str,
) -> Result<Vec<TransactionRecord>, String> {
    let mut cur = Cursor::new(body);
    let num = cur.u16()? as usize;
    let mut last_price: i64 = 0;
    let has_tc = has_order_count(market as u8, code);
    let mut out = Vec::with_capacity(num);
    for _ in 0..num {
        let (hour, minute, npos) = get_time(body, cur.pos)?;
        cur.pos = npos;
        let price_diff = cur.varint()?;
        let vol = cur.varint()?;
        let num_orders = cur.varint()?; // 成交笔数（当日独有）
        let bs_flag = cur.varint()?;
        let _unknown = cur.varint()?;
        last_price += price_diff;
        out.push(TransactionRecord {
            market,
            code: code.to_string(),
            time: hhmmss(hour, minute, 0),
            price: last_price as f64 / 100.0,
            vol: vol as f64,
            trade_count: if has_tc { num_orders } else { 0 },
            bs_flag,
            symbol: String::new(),
            fields: Default::default(),
            trade_count_available: has_tc,
        });
    }
    Ok(out)
}

/// 标准通道历史逐笔（0x013001，无笔数字段）。
pub fn build_hist_tick_request(
    date: u32,
    market: u16,
    code: &str,
    start: u16,
    count: u16,
) -> Vec<u8> {
    let mut buf = Vec::from(&b"\x0c\x01\x30\x01\x00\x01\x12\x00\x12\x00\xb5\x0f"[..]);
    buf.extend_from_slice(&date.to_le_bytes());
    buf.extend_from_slice(&market.to_le_bytes());
    buf.extend_from_slice(&pad6(code));
    buf.extend_from_slice(&start.to_le_bytes());
    buf.extend_from_slice(&count.to_le_bytes());
    buf
}

pub fn parse_hist_ticks(
    body: &[u8],
    market: i64,
    code: &str,
) -> Result<Vec<TransactionRecord>, String> {
    let mut cur = Cursor::new(body);
    let num = cur.u16()? as usize;
    cur.pos = 6; // 2(num) + 4(skip)
    let mut last_price: i64 = 0;
    let mut out = Vec::with_capacity(num);
    for _ in 0..num {
        let (hour, minute, npos) = get_time(body, cur.pos)?;
        cur.pos = npos;
        let price_diff = cur.varint()?;
        let vol = cur.varint()?;
        let bs_flag = cur.varint()?;
        let _unknown = cur.varint()?;
        last_price += price_diff;
        out.push(TransactionRecord {
            market,
            code: code.to_string(),
            time: hhmmss(hour, minute, 0),
            price: last_price as f64 / 100.0,
            vol: vol as f64,
            trade_count: 0,
            bs_flag,
            symbol: String::new(),
            fields: Default::default(),
            trade_count_available: false,
        });
    }
    Ok(out)
}

/// MAC 通道逐笔（0x122F，每条 18B 固定）。
pub fn build_mac_tick_request(
    market: u16,
    code: &str,
    ymd: u32,
    start: u32,
    count: u16,
) -> Vec<u8> {
    let mut body = Vec::with_capacity(40);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad22(code));
    body.extend_from_slice(&ymd.to_le_bytes());
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    body.extend_from_slice(&[0u8; 10]);
    mac_request(0x122F, &body, crate::frame::MAC_HEAD_FLAG)
}

pub fn parse_mac_ticks(
    body: &[u8],
    market: i64,
    code: &str,
) -> Result<Vec<TransactionRecord>, String> {
    if body.len() < 31 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    cur.pos = 29;
    let count = cur.u16()? as usize;
    let has_tc = has_order_count(market as u8, code);
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let offset = 39 + i * 18;
        if offset + 18 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = offset;
        // trade_count 必须按**有符号** int32 解析：集合竞价段该字段实为负值
        let time_sec = c.i32()? as i64;
        let price = c.f32()? as f64;
        let volume = c.u32()? as i64;
        let trade_count = c.i32()? as i64;
        let bs_flag = c.u16()? as i64;
        let (h, m, s) = (time_sec / 3600, time_sec % 3600 / 60, time_sec % 60);
        out.push(TransactionRecord {
            market,
            code: code.to_string(),
            time: hhmmss(h, m, s),
            price,
            vol: volume as f64,
            trade_count: if has_tc { trade_count } else { 0 },
            bs_flag,
            symbol: String::new(),
            fields: Default::default(),
            trade_count_available: has_tc,
        });
    }
    Ok(out)
}
