//! EX 扩展行情（7727）：setup 0x2454 / 市场 0x23F4 / K线 0x23FF / 报价 0x23FA /
//! 商品 0x23F5·0x23F0 / 逐笔 0x23FC·0x2406 / tick 图 0x122D（MAC 帧走 EX）。

use crate::cursor::{decode_gbk, Cursor};
use crate::datetime::get_datetime;
use crate::frame::{ex_frame, mac_request, EX_HEAD_FLAG, MAC_HEAD_FLAG};
use crate::transaction::pad22;
use crate::types::*;

/// pytdx EX 握手（完整 92B 原样发送，0x2454）。字节以 `tests/golden/ex_setup.req` 为准。
pub const EX_SETUP_CMD: [u8; 92] = [
    0x01, 0x01, 0x48, 0x65, 0x00, 0x01, 0x52, 0x00, 0x52, 0x00, 0x54, 0x24, 0x1f, 0x32, 0xc6, 0xe5,
    0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5, 0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5,
    0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5, 0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5,
    0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5, 0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5,
    0xd5, 0x3d, 0xfb, 0x41, 0x1f, 0x32, 0xc6, 0xe5, 0xd5, 0x3d, 0xfb, 0x41, 0xcc, 0xe1, 0x6d, 0xff,
    0xd5, 0xba, 0x3f, 0xb8, 0xcb, 0xc5, 0x7a, 0x05, 0x4f, 0x77, 0x48, 0xea,
];

pub fn build_setup_request() -> Vec<u8> {
    EX_SETUP_CMD.to_vec()
}

pub fn parse_setup(body: &[u8]) -> Result<bool, String> {
    Ok(body.len() >= 2)
}

// ------------------------------------------------------------------ //
// 市场列表 0x23F4
// ------------------------------------------------------------------ //

pub fn build_markets_request() -> Vec<u8> {
    ex_frame(0x23F4, &[])
}

pub fn parse_markets(body: &[u8]) -> Result<Vec<ExMarketInfo>, String> {
    if body.len() < 2 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    let cnt = cur.u16()? as usize;
    let mut out = Vec::with_capacity(cnt);
    for _ in 0..cnt {
        if cur.pos + 64 > body.len() {
            break;
        }
        let category = cur.u8()? as i64;
        let name = decode_gbk(cur.bytes(32)?);
        let market = cur.u8()? as i64;
        let short_name = decode_gbk(cur.bytes(2)?);
        cur.skip(26)?;
        cur.skip(2)?;
        if category == 0 && market == 0 {
            continue;
        }
        out.push(ExMarketInfo {
            market,
            category,
            name,
            short_name,
        });
    }
    Ok(out)
}

// ------------------------------------------------------------------ //
// 商品K线 0x23FF
// ------------------------------------------------------------------ //

/// 0x23FF 槽位 5 是「成交额」的市场集合（其余市场该槽位是持仓量、槽位 7 是结算价）。
const EX_AMOUNT_MARKETS: [i64; 5] = [31, 44, 48, 49, 74];

pub fn build_bars_request(
    market: u8,
    code: &str,
    category: u16,
    start: u32,
    count: u16,
) -> Vec<u8> {
    let mut body = Vec::with_capacity(20);
    body.push(market);
    let mut c = [0u8; 9];
    let b = code.as_bytes();
    let len = b.len().min(9);
    c[..len].copy_from_slice(&b[..len]);
    body.extend_from_slice(&c);
    body.extend_from_slice(&category.to_le_bytes());
    body.extend_from_slice(&1u16.to_le_bytes());
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    ex_frame(0x23FF, &body)
}

pub fn parse_bars(body: &[u8], market: i64, category: i64) -> Result<Vec<ExBar>, String> {
    if body.len() < 20 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    cur.pos = 18;
    let ret_count = cur.u16()? as usize;
    let amount_market = EX_AMOUNT_MARKETS.contains(&market);
    let mut out = Vec::with_capacity(ret_count);
    let mut off = 20usize;
    for _ in 0..ret_count {
        if off + 32 > body.len() {
            break;
        }
        let (year, month, day, hour, minute, _) = get_datetime(category, body, off)?;
        let mut c = Cursor::new(body);
        c.pos = off + 4;
        let open_ = c.f32()? as f64;
        let high = c.f32()? as f64;
        let low = c.f32()? as f64;
        let close = c.f32()? as f64;
        let (amount, trade, position, settle) = if amount_market {
            // 权益类：槽位 5 = 成交额(float)，槽位 7 语义未知（保留不用）
            let amount = c.f32()? as f64;
            let trade = c.u32()? as i64;
            (amount, trade, 0i64, None)
        } else {
            // 期货/期权：槽位 5 = 持仓量，槽位 7 = 结算价（分钟线为 0 → None）
            let position = c.u32()? as i64;
            let trade = c.u32()? as i64;
            let settle = c.f32()? as f64;
            let settle = if settle == 0.0 { None } else { Some(settle) };
            (0.0f64, trade, position, settle)
        };
        out.push(ExBar {
            year,
            month,
            day,
            hour,
            minute,
            open: open_,
            high,
            low,
            close,
            amount,
            trade,
            position,
            settle,
        });
        off += 32;
    }
    Ok(out)
}

// ------------------------------------------------------------------ //
// 商品报价 0x23FA
// ------------------------------------------------------------------ //

pub fn build_quote_request(market: u8, code: &str) -> Vec<u8> {
    let mut body = Vec::with_capacity(10);
    body.push(market);
    let mut c = [0u8; 9];
    let b = code.as_bytes();
    let len = b.len().min(9);
    c[..len].copy_from_slice(&b[..len]);
    body.extend_from_slice(&c);
    ex_frame(0x23FA, &body)
}

pub fn parse_quote(body: &[u8], market: i64, code: &str) -> Result<Option<ExQuote>, String> {
    if body.len() < 150 {
        return Ok(None);
    }
    let mut cur = Cursor::new(body);
    cur.pos = 14;
    let pre_close = cur.f32()? as f64;
    let open_ = cur.f32()? as f64;
    let high = cur.f32()? as f64;
    let low = cur.f32()? as f64;
    let price = cur.f32()? as f64;
    let mut ints = [0u32; 9];
    for slot in ints.iter_mut() {
        *slot = cur.u32()?;
    }
    let zongliang = ints[2] as i64;
    let xianliang = ints[3] as i64;
    // 盘口（偏移 70 起）：买5价+买5量+卖5价+卖5量。按价>0 过滤有效档位。
    let mut bid = Vec::new();
    let mut ask = Vec::new();
    let mut p = 70usize;
    let mut bid_px = [0f64; 5];
    for slot in bid_px.iter_mut() {
        *slot = f32::from_le_bytes(body[p..p + 4].try_into().unwrap()) as f64;
        p += 4;
    }
    let mut bid_vol = [0f64; 5];
    for slot in bid_vol.iter_mut() {
        *slot = u32::from_le_bytes(body[p..p + 4].try_into().unwrap()) as f64;
        p += 4;
    }
    let mut ask_px = [0f64; 5];
    for slot in ask_px.iter_mut() {
        *slot = f32::from_le_bytes(body[p..p + 4].try_into().unwrap()) as f64;
        p += 4;
    }
    let mut ask_vol = [0f64; 5];
    for slot in ask_vol.iter_mut() {
        *slot = u32::from_le_bytes(body[p..p + 4].try_into().unwrap()) as f64;
        p += 4;
    }
    for i in 0..5 {
        if bid_px[i] > 0.0 {
            bid.push((bid_px[i], bid_vol[i]));
        }
        if ask_px[i] > 0.0 {
            ask.push((ask_px[i], ask_vol[i]));
        }
    }
    Ok(Some(ExQuote {
        market,
        code: code.to_string(),
        pre_close,
        open: open_,
        high,
        low,
        price,
        zongliang,
        xianliang,
        bid,
        ask,
    }))
}

// ------------------------------------------------------------------ //
// 商品列表/数量 0x23F5·0x23F0
// ------------------------------------------------------------------ //

pub fn build_instruments_request(start: u32, count: u16) -> Vec<u8> {
    let mut body = Vec::with_capacity(6);
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    ex_frame(0x23F5, &body)
}

pub fn parse_instruments(body: &[u8]) -> Result<Vec<ExInstrument>, String> {
    if body.len() < 6 {
        return Ok(vec![]);
    }
    let n = (body.len() - 6) / 64;
    let mut out = Vec::with_capacity(n);
    let mut off = 6usize;
    for _ in 0..n {
        if off + 64 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = off;
        let _cat = c.u8()?;
        let mkt = c.u8()? as i64;
        let _u3 = c.bytes(3)?;
        let code = decode_gbk(c.bytes(9)?);
        let name = decode_gbk(c.bytes(17)?);
        let desc = decode_gbk(c.bytes(9)?);
        out.push(ExInstrument {
            category: 0,
            market: mkt,
            code,
            name,
            desc,
        });
        off += 64;
    }
    Ok(out)
}

pub fn build_instrument_count_request() -> Vec<u8> {
    ex_frame(0x23F0, &[])
}

pub fn parse_instrument_count(body: &[u8]) -> Result<i64, String> {
    if body.len() < 23 {
        return Ok(0);
    }
    Ok(u32::from_le_bytes([body[19], body[20], body[21], body[22]]) as i64)
}

// ------------------------------------------------------------------ //
// 逐笔 0x23FC（当日）/ 0x2406（历史）
// ------------------------------------------------------------------ //

fn parse_ex_ticks(body: &[u8]) -> Result<Vec<ExTick>, String> {
    if body.len() < 16 {
        return Ok(vec![]);
    }
    let num = u16::from_le_bytes([body[14], body[15]]) as usize;
    let mut out = Vec::with_capacity(num);
    let mut off = 16usize;
    for _ in 0..num {
        if off + 16 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = off;
        let minutes = c.u16()? as i64;
        let price_int = c.u32()? as i64;
        let vol = c.u32()? as i64;
        let zengcang = c.i32()? as i64;
        let direction = c.u16()? as i64;
        out.push(ExTick {
            minutes,
            price: price_int as f64 / 1000.0, // 港股精确到0.001
            vol,
            zengcang,
            direction,
        });
        off += 16;
    }
    Ok(out)
}

pub fn build_tick_request(market: u8, code: &str, start: i32, count: u16) -> Vec<u8> {
    let mut body = Vec::with_capacity(16);
    body.push(market);
    let mut c = [0u8; 9];
    let b = code.as_bytes();
    let len = b.len().min(9);
    c[..len].copy_from_slice(&b[..len]);
    body.extend_from_slice(&c);
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    ex_frame(0x23FC, &body)
}

pub fn parse_ticks_today(body: &[u8]) -> Result<Vec<ExTick>, String> {
    parse_ex_ticks(body)
}

pub fn build_hist_tick_request(
    ymd: u32,
    market: u8,
    code: &str,
    start: i32,
    count: u16,
) -> Vec<u8> {
    let mut body = Vec::with_capacity(20);
    body.extend_from_slice(&ymd.to_le_bytes());
    body.push(market);
    let mut c = [0u8; 9];
    let b = code.as_bytes();
    let len = b.len().min(9);
    c[..len].copy_from_slice(&b[..len]);
    body.extend_from_slice(&c);
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    ex_frame(0x2406, &body)
}

pub fn parse_ticks_hist(body: &[u8]) -> Result<Vec<ExTick>, String> {
    parse_ex_ticks(body)
}

// ------------------------------------------------------------------ //
// 分时逐笔 tick 图 0x122D（MAC 帧走 EX 通道）
// ------------------------------------------------------------------ //

pub fn build_tickchart_request(market: u16, code: &str, ymd: u32) -> Vec<u8> {
    let mut body = Vec::with_capacity(38);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad22(code));
    body.extend_from_slice(&ymd.to_le_bytes());
    body.extend_from_slice(&1u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    body.extend_from_slice(&0u16.to_le_bytes());
    mac_request(0x122D, &body, MAC_HEAD_FLAG)
}

pub fn parse_tickchart(body: &[u8]) -> Result<Vec<ExTickChart>, String> {
    if body.len() < 35 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    let _market = cur.u16()?;
    let _code = cur.bytes(22)?;
    let _ymd = cur.u32()?;
    let _reserved = cur.u8()?;
    let _ref_price = cur.f32()?;
    let count = cur.u16()? as usize;
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let off = 35 + i * 18;
        if off + 18 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = off;
        let minutes = c.u16()? as i64;
        let price = c.f32()? as f64;
        let avg = c.f32()? as f64;
        let vol = c.u32()? as i64;
        let momentum = c.f32()? as f64;
        out.push(ExTickChart {
            minutes,
            price,
            avg,
            vol,
            momentum,
        });
    }
    Ok(out)
}

/// EX 通道帧首字节改写辅助（0x1C → 0x01）。
pub fn wire_rewrite(request: Vec<u8>) -> Vec<u8> {
    crate::frame::ex_rewrite(request)
}

#[allow(dead_code)]
fn _assert_flags() {
    let _ = (EX_HEAD_FLAG, MAC_HEAD_FLAG);
}
