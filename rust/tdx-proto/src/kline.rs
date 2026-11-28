//! K线：标准通道 0x052D/0x052E（差分还原）+ MAC 通道 0x122E。

use crate::cursor::Cursor;
use crate::datetime::get_datetime;
use crate::frame::{mac_request, MAC_HEAD_FLAG};
use crate::types::SecurityBar;

/// 标准通道单根 K 线的中间解析结果（时间 + 4 个差分价 + 量额）。
type BarStep = (i64, i64, i64, i64, i64, i64, i64, i64, i64, f64, f64);

/// 标准通道 K线请求（GetSecurityBarsCmd / GetIndexBarsCmd 同帧）。
pub fn build_std_bars_request(
    cmd_id: u16,
    market: u16,
    code: &str,
    category: u16,
    start: u16,
    count: u16,
) -> Vec<u8> {
    let mut buf = Vec::with_capacity(38);
    buf.extend_from_slice(&cmd_id.to_le_bytes());
    buf.extend_from_slice(&0x0101_6408u32.to_le_bytes());
    buf.extend_from_slice(&0x001Cu16.to_le_bytes());
    buf.extend_from_slice(&0x001Cu16.to_le_bytes());
    buf.extend_from_slice(&0x052Du16.to_le_bytes());
    buf.extend_from_slice(&market.to_le_bytes());
    let mut c = [0u8; 6];
    let b = code.as_bytes();
    let len = b.len().min(6);
    c[..len].copy_from_slice(&b[..len]);
    buf.extend_from_slice(&c);
    buf.extend_from_slice(&category.to_le_bytes());
    buf.extend_from_slice(&1u16.to_le_bytes());
    buf.extend_from_slice(&start.to_le_bytes());
    buf.extend_from_slice(&count.to_le_bytes());
    buf.extend_from_slice(&0u32.to_le_bytes());
    buf.extend_from_slice(&0u32.to_le_bytes());
    buf.extend_from_slice(&0u16.to_le_bytes());
    buf
}

/// 解析标准通道个股K线响应（差分还原，价格 /1000）。
pub fn parse_std_bars(
    body: &[u8],
    market: i64,
    code: &str,
    category: i64,
) -> Result<Vec<SecurityBar>, String> {
    parse_std_bars_inner(body, market, code, category, false)
}

/// 解析标准通道指数K线响应（每条 vol+amount 后多 4 字节：涨/跌家数）。
pub fn parse_index_bars(
    body: &[u8],
    market: i64,
    code: &str,
    category: i64,
) -> Result<Vec<SecurityBar>, String> {
    parse_std_bars_inner(body, market, code, category, true)
}

fn parse_std_bars_inner(
    body: &[u8],
    market: i64,
    code: &str,
    category: i64,
    is_index: bool,
) -> Result<Vec<SecurityBar>, String> {
    let mut cur = Cursor::new(body);
    let ret_count = cur.u16()? as usize;
    let mut bars: Vec<SecurityBar> = Vec::with_capacity(ret_count);
    let mut pre_diff_base: i64 = 0;

    for i in 0..ret_count {
        let step = (|| -> Result<BarStep, String> {
            let (year, month, day, hour, minute, npos) = get_datetime(category, body, cur.pos)?;
            cur.pos = npos;
            let open_diff = cur.varint()?;
            let close_diff = cur.varint()?;
            let high_diff = cur.varint()?;
            let low_diff = cur.varint()?;
            let vol = cur.volume()?;
            let amount = cur.volume()?;
            if is_index {
                cur.skip(4)?;
            }
            Ok((
                year, month, day, hour, minute, open_diff, close_diff, high_diff, low_diff, vol,
                amount,
            ))
        })();
        let (
            year,
            month,
            day,
            hour,
            minute,
            open_diff,
            close_diff,
            high_diff,
            low_diff,
            vol,
            amount,
        ) = match step {
            Ok(v) => v,
            Err(e) => {
                if i == 0 && bars.is_empty() {
                    return Err(format!(
                        "K线响应为空（声称{ret_count}条但首条解析失败:{e}）"
                    ));
                }
                break;
            }
        };

        let open_abs = open_diff + pre_diff_base;
        let close_abs = open_abs + close_diff;
        let high_abs = open_abs + high_diff;
        let low_abs = open_abs + low_diff;
        pre_diff_base = open_abs + close_diff;

        bars.push(SecurityBar {
            market,
            code: code.to_string(),
            open: open_abs as f64 / 1000.0,
            high: high_abs as f64 / 1000.0,
            low: low_abs as f64 / 1000.0,
            close: close_abs as f64 / 1000.0,
            vol,
            amount,
            year,
            month,
            day,
            hour,
            minute,
            symbol: String::new(),
            settle: None,
            position: None,
        });
    }
    Ok(bars)
}

// ===== MAC K线 0x122E =====

/// MAC 周期编码（与标准 KlineCategory 同值）。
pub fn mac_period(period: i64) -> u16 {
    match period {
        0 => 0,   // MIN_5
        1 => 1,   // MIN_15
        2 => 2,   // MIN_30
        3 => 3,   // MIN_60
        4 => 4,   // DAY
        5 => 5,   // WEEK
        6 => 6,   // MONTH
        7 => 7,   // MIN_1
        8 => 8,   // MIN_3
        10 => 10, // SEASON
        11 => 11, // YEAR_ALT
        _ => 4,
    }
}

/// 分钟级周期判定（与 `KlinePeriod.is_minute` 一致：MIN_1/5/15/30/60，不含 MIN_3）。
fn is_minute_period(period: i64) -> bool {
    matches!(period, 0 | 1 | 2 | 3 | 7)
}

/// MAC 通道K线请求（0x122E，body `<H22sHHIHHbbbbH4s`）。
pub fn build_mac_kline_request(
    market: u16,
    code: &str,
    period: i64,
    adjust: i64,
    start: u32,
    count: u16,
    times: u16,
) -> Vec<u8> {
    let mut body = Vec::with_capacity(46);
    body.extend_from_slice(&market.to_le_bytes());
    let mut c = [0u8; 22];
    let b = code.as_bytes(); // GBK；纯 ASCII 代码同字节
    let len = b.len().min(22);
    c[..len].copy_from_slice(&b[..len]);
    body.extend_from_slice(&c);
    body.extend_from_slice(&mac_period(period).to_le_bytes());
    body.extend_from_slice(&times.to_le_bytes());
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    body.extend_from_slice(&(adjust as u16).to_le_bytes());
    body.push(1);
    body.push(1);
    body.push(0);
    body.push(1);
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u32.to_le_bytes());
    mac_request(0x122E, &body, MAC_HEAD_FLAG)
}

/// 解析 MAC 通道K线响应（每条 36B: ymd+time+7float）。
pub fn parse_mac_kline(
    body: &[u8],
    market: i64,
    code: &str,
    period: i64,
) -> Result<Vec<SecurityBar>, String> {
    if body.len() < 33 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    cur.pos = 24;
    let _cat = cur.u8()?;
    let _flag = cur.u8()?;
    let count = cur.u16()? as usize;
    let _start = cur.u32()?;
    let count = count.min(body.len().saturating_sub(33) / 36);
    let is_intraday = is_minute_period(period);
    let mut bars = Vec::with_capacity(count);
    for i in 0..count {
        let offset = 33 + i * 36;
        if offset + 36 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = offset;
        let ymd = c.u32()? as i64;
        let time_num = c.u32()? as i64;
        let open_ = c.f32()? as f64;
        let high = c.f32()? as f64;
        let low = c.f32()? as f64;
        let close = c.f32()? as f64;
        let amount = c.f32()? as f64;
        let vol = c.f32()? as f64;
        let _fs = c.f32()?;
        if !(19900101..=20991231).contains(&ymd) {
            continue;
        }
        let (year, month, day) = (ymd / 10000, (ymd % 10000) / 100, ymd % 100);
        let (mut hour, mut minute) = (15i64, 15i64);
        if is_intraday && time_num != 0 {
            hour = time_num / 3600;
            minute = (time_num % 3600) / 60;
        }
        bars.push(SecurityBar {
            market,
            code: code.to_string(),
            open: open_,
            high,
            low,
            close,
            vol,
            amount,
            year,
            month,
            day,
            hour,
            minute,
            symbol: String::new(),
            settle: None,
            position: None,
        });
    }
    Ok(bars)
}
