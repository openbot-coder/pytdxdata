//! 五档报价 0x053E（标准通道，最多 80 只/次）。

use crate::cursor::{decode_utf8, Cursor};
use crate::primitives::{format_server_time, is_cn_index, price_decimal_digits};
use crate::types::SecurityQuote;

pub const MAX_QUOTES: usize = 80;

/// 解析 0x053E 响应 body（解压后）。
pub fn parse_quotes(body: &[u8]) -> Result<Vec<SecurityQuote>, String> {
    if body.len() < 4 {
        return Err("quotes 响应过短".into());
    }
    let mut cur = Cursor::new(body);
    cur.skip(2)?; // 跳过 2 字节魔数
    let num = cur.u16()? as usize;
    let mut out = Vec::with_capacity(num);

    for _ in 0..num {
        let market = cur.u8()?;
        let code = decode_utf8(cur.bytes(6)?);
        cur.skip(2)?; // _active1

        let price_raw = cur.varint()?;
        let last_close_diff = cur.varint()?;
        let open_diff = cur.varint()?;
        let high_diff = cur.varint()?;
        let low_diff = cur.varint()?;
        let unknown_0 = cur.varint()?; // server_time 原始
        let _unknown_1 = cur.varint()?;
        let vol = cur.varint()?;
        let cur_vol = cur.varint()?;
        let amount = cur.volume()?;
        let s_vol = cur.varint()?;
        let b_vol = cur.varint()?;
        let _unknown_2 = cur.varint()?;
        let unknown_3 = cur.varint()?;

        let mut bid_raw = [0i64; 5];
        let mut ask_raw = [0i64; 5];
        let mut bid_vol = [0f64; 5];
        let mut ask_vol = [0f64; 5];
        for d in 0..5 {
            bid_raw[d] = cur.varint()?;
            ask_raw[d] = cur.varint()?;
            bid_vol[d] = cur.varint()? as f64;
            ask_vol[d] = cur.varint()? as f64;
        }
        let trading_status = cur.u16()? as i64;
        for _ in 0..4 {
            cur.varint()?;
        }
        let rise_speed = cur.i16()? as f64 / 100.0;
        cur.skip(2)?; // _active2

        let dp = price_decimal_digits(market, &code);
        let divisor = 10f64.powi(dp as i32);
        let price = price_raw as f64 / divisor;
        let server_time = if is_cn_index(market, &code) {
            String::new()
        } else {
            format_server_time(unknown_0, dp)
        };
        let mut bid = Vec::with_capacity(5);
        let mut ask = Vec::with_capacity(5);
        for d in 0..5 {
            bid.push(((price_raw + bid_raw[d]) as f64 / divisor, bid_vol[d]));
            ask.push(((price_raw + ask_raw[d]) as f64 / divisor, ask_vol[d]));
        }
        out.push(SecurityQuote {
            market: market as i64,
            code,
            price,
            pre_close: (price_raw + last_close_diff) as f64 / divisor,
            open: (price_raw + open_diff) as f64 / divisor,
            high: (price_raw + high_diff) as f64 / divisor,
            low: (price_raw + low_diff) as f64 / divisor,
            vol: vol as f64,
            amount,
            s_vol: s_vol as f64,
            b_vol: b_vol as f64,
            bid,
            ask,
            server_time,
            trading_status,
            cur_vol: cur_vol as f64,
            rise_speed,
            limit_up: 0.0,
            limit_down: 0.0,
            decimal_point: dp as i64,
            open_amount: unknown_3 as f64,
            symbol: String::new(),
            name: String::new(),
            fields: Default::default(),
        });
    }
    Ok(out)
}

/// 构造 0x053E 请求（80 只/次上限由调用方保证）。
pub fn build_quotes_request(stocks: &[(u8, String)]) -> Vec<u8> {
    let n = stocks.len();
    let payload_len = (n * 7 + 12) as u16;
    let mut buf = Vec::with_capacity(22 + n * 7);
    buf.extend_from_slice(&0x010cu16.to_le_bytes());
    buf.extend_from_slice(&0x0200_6320u32.to_le_bytes());
    buf.extend_from_slice(&payload_len.to_le_bytes());
    buf.extend_from_slice(&payload_len.to_le_bytes());
    buf.extend_from_slice(&0x0005_053eu32.to_le_bytes());
    buf.extend_from_slice(&0u32.to_le_bytes());
    buf.extend_from_slice(&0u16.to_le_bytes());
    buf.extend_from_slice(&(n as u16).to_le_bytes());
    for (m, code) in stocks {
        buf.push(*m);
        let mut c = [0u8; 6];
        let b = code.as_bytes();
        let len = b.len().min(6);
        c[..len].copy_from_slice(&b[..len]);
        buf.extend_from_slice(&c);
    }
    buf
}
