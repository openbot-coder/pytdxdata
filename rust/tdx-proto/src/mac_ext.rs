//! MAC 扩展命令：板块/集合竞价/异动/个股快照/扩展市场/服务器信息/资金流/文件。

use crate::cursor::{decode_gbk, Cursor};
use crate::frame::{mac_request, MAC_HEAD_FLAG};
use crate::std_ext::decode_ascii_trim;
use crate::transaction::pad22;
use crate::types::*;
use serde_json::Value;

fn gbk_pad(name: &str, n: usize) -> Vec<u8> {
    let (enc, _, _) = encoding_rs::GBK.encode(name);
    let mut v = enc.into_owned();
    v.truncate(n);
    v.resize(n, 0);
    v
}

/// GBK 解码，错误**忽略**（丢弃非法字节）——与 Python `errors="ignore"` 同口径。
fn decode_gbk_ignore(bytes: &[u8]) -> String {
    let (s, _, _) = encoding_rs::GBK.decode(bytes);
    s.replace('\u{FFFD}', "")
}

fn field_is_uint(bit: usize) -> bool {
    matches!(
        bit,
        0x05 | 0x08 | 0x09 | 0x0A | 0x0B | 0x13 | 0x14 | 0x15 | 0x18 | 0x19 | 0x1A
    )
}

fn field_is_int(bit: usize) -> bool {
    bit == 0x2E
}

/// 读一个字段值（统一返回 f64，与 Python `float(v)` 同）。
fn read_field(cur: &mut Cursor, bit: usize) -> Result<f64, String> {
    if field_is_uint(bit) {
        Ok(cur.u32()? as f64)
    } else if field_is_int(bit) {
        Ok(cur.i32()? as f64)
    } else {
        Ok(cur.f32()? as f64)
    }
}

fn field_key(bit: usize) -> String {
    format!("0x{bit:x}")
}

fn parse_member_rows(body: &[u8]) -> Result<Vec<MemberQuote>, String> {
    let resp_bitmap = body.get(..20).ok_or("members bitmap 截断")?;
    let mut cur = Cursor::new(body);
    cur.pos = 20;
    let _total = cur.u32()?;
    let row_count = cur.u16()? as usize;
    let mut out = Vec::with_capacity(row_count);
    for _ in 0..row_count {
        let market = cur.u16()? as i64;
        let code = decode_gbk(cur.bytes(22)?);
        let name = decode_gbk(cur.bytes(44)?);
        let mut fields = Fields::new();
        for i in 0..160 {
            if resp_bitmap[i / 8] & (1 << (i % 8)) != 0 {
                let v = read_field(&mut cur, i)?;
                fields.insert(field_key(i), v);
            }
        }
        out.push(MemberQuote {
            market,
            code,
            name,
            fields,
            symbol: String::new(),
        });
    }
    Ok(out)
}

// ------------------------------------------------------------------ //
// 板块列表 0x1231
// ------------------------------------------------------------------ //

pub fn build_board_list_request(page_size: u16, board_type: u16, start: u16) -> Vec<u8> {
    let mut body = Vec::with_capacity(18);
    body.extend_from_slice(&page_size.to_le_bytes());
    body.extend_from_slice(&board_type.to_le_bytes());
    body.push(0);
    body.push(0);
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&1u16.to_le_bytes());
    body.extend_from_slice(&[0u8; 8]);
    mac_request(0x1231, &body, MAC_HEAD_FLAG)
}

pub fn parse_board_list(body: &[u8]) -> Result<Vec<BoardInfo>, String> {
    let mut out = Vec::new();
    let mut pos = 4usize; // 跳过 2B count_all + 2B total
    while pos + 160 <= body.len() {
        let mut seg = Cursor::new(body);
        seg.pos = pos;
        let market = seg.u16()? as i64;
        let code = decode_gbk(seg.bytes(6)?);
        let _pad = seg.bytes(16)?;
        let name = decode_gbk(seg.bytes(44)?);
        let price = seg.f32()? as f64;
        let rise = seg.f32()? as f64;
        let pre = seg.f32()? as f64;
        let mut sseg = Cursor::new(body);
        sseg.pos = pos + 80;
        let s_mkt = sseg.u16()? as i64;
        let s_code = decode_gbk(sseg.bytes(6)?);
        let _pad2 = sseg.bytes(16)?;
        let s_name = decode_gbk(sseg.bytes(44)?);
        let s_price = sseg.f32()? as f64;
        let s_rise = sseg.f32()? as f64;
        let s_pre = sseg.f32()? as f64;
        out.push(BoardInfo {
            market,
            code,
            name,
            price,
            rise_speed: rise,
            pre_close: pre,
            symbol_market: s_mkt,
            symbol_code: s_code,
            symbol_name: s_name,
            symbol_price: s_price,
            symbol_rise_speed: s_rise,
            symbol_pre_close: s_pre,
            symbol: String::new(),
        });
        pos += 160;
    }
    Ok(out)
}

// ------------------------------------------------------------------ //
// 板块成分报价 0x122C / 批量字段报价 0x122B
// ------------------------------------------------------------------ //

fn build_bitmap(bits: &[usize], size: usize) -> Vec<u8> {
    let mut bm = vec![0u8; size];
    for &b in bits {
        if b / 8 < size {
            bm[b / 8] |= 1 << (b % 8);
        }
    }
    bm
}

pub fn build_board_members_request(
    board_code: u32,
    sort_type: u16,
    start: u32,
    page_size: u16,
    bits: &[usize],
) -> Vec<u8> {
    let mut body = Vec::with_capacity(43);
    body.extend_from_slice(&board_code.to_le_bytes());
    body.extend_from_slice(&[0u8; 9]);
    body.extend_from_slice(&sort_type.to_le_bytes());
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&page_size.to_le_bytes());
    body.push(0);
    body.push(0);
    body.extend_from_slice(&build_bitmap(bits, 16));
    body.extend_from_slice(&[0, 0, 0, 1]);
    mac_request(0x122C, &body, MAC_HEAD_FLAG)
}

pub fn parse_board_members(body: &[u8]) -> Result<Vec<MemberQuote>, String> {
    parse_member_rows(body)
}

pub fn build_symbol_quotes_request(stocks: &[(u16, String)], bits: &[usize]) -> Vec<u8> {
    let mut body = build_bitmap(bits, 20);
    body.extend_from_slice(&(stocks.len() as u16).to_le_bytes());
    for (m, code) in stocks {
        body.extend_from_slice(&m.to_le_bytes());
        body.extend_from_slice(&pad22(code));
    }
    mac_request(0x122B, &body, MAC_HEAD_FLAG)
}

pub fn parse_symbol_quotes(body: &[u8]) -> Result<Vec<MemberQuote>, String> {
    parse_member_rows(body)
}

// ------------------------------------------------------------------ //
// 个股所属板块 0x1218 (head=1) / 资金流 0x1218 (head=2)：GBK JSON
// ------------------------------------------------------------------ //

fn build_1218_request(market: u16, code: &str, tag: &str, head_flag: u8) -> Vec<u8> {
    let mut body = Vec::with_capacity(47);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad6_n8(code));
    body.extend_from_slice(&[0u8; 16]);
    body.extend_from_slice(&gbk_pad(tag, 21));
    mac_request(0x1218, &body, head_flag)
}

fn pad6_n8(code: &str) -> [u8; 8] {
    let mut c = [0u8; 8];
    let b = code.as_bytes();
    let len = b.len().min(8);
    c[..len].copy_from_slice(&b[..len]);
    c
}

pub fn build_belong_request(market: u16, code: &str) -> Vec<u8> {
    build_1218_request(market, code, "Stock_GLHQ", 1)
}

fn json_tail(body: &[u8]) -> Result<Value, String> {
    let raw = body.get(27..).unwrap_or_default();
    let text = decode_gbk(raw);
    serde_json::from_str(&text).map_err(|e| format!("json 解析失败: {e}"))
}

fn json_to_i64(v: &Value) -> i64 {
    match v {
        Value::Number(n) => n
            .as_i64()
            .or_else(|| n.as_f64().map(|f| f as i64))
            .unwrap_or(0),
        Value::String(s) => s.trim().parse::<i64>().unwrap_or(0),
        _ => 0,
    }
}

fn json_to_f64(v: &Value) -> f64 {
    match v {
        Value::Number(n) => n.as_f64().unwrap_or(0.0),
        Value::String(s) => {
            let s = s.trim();
            if s.is_empty() {
                0.0
            } else {
                s.parse::<f64>().unwrap_or(0.0)
            }
        }
        Value::Null => 0.0,
        Value::Bool(true) => 1.0,
        Value::Bool(false) => 0.0,
        _ => 0.0,
    }
}

pub fn parse_belong(body: &[u8]) -> Result<Vec<BelongBoard>, String> {
    let rows = match json_tail(body) {
        Ok(Value::Array(a)) => a,
        Ok(_) => return Ok(vec![]),
        Err(_) => return Ok(vec![]), // Python try/except → 空
    };
    let mut out = Vec::new();
    for row in &rows {
        let arr = match row.as_array() {
            Some(a) if a.len() >= 6 => a,
            _ => continue,
        };
        out.push(BelongBoard {
            market: json_to_i64(&arr[1]),
            board_code: json_to_string(&arr[2]),
            board_name: json_to_string(&arr[3]),
            close: json_to_f64(&arr[4]),
            pre_close: json_to_f64(&arr[5]),
            symbol: String::new(),
        });
    }
    Ok(out)
}

fn json_to_string(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}

pub fn build_capital_flow_request(market: u16, code: &str) -> Vec<u8> {
    build_1218_request(market, code, "Stock_ZJLX", 2)
}

pub fn parse_capital_flow(
    body: &[u8],
    market: i64,
    code: &str,
) -> Result<Option<CapitalFlow>, String> {
    let rows = match json_tail(body) {
        Ok(Value::Array(a)) => a,
        _ => return Ok(None),
    };
    if rows.len() < 2 {
        return Ok(None);
    }
    let r0 = rows[0].as_array();
    let r1 = rows[1].as_array();
    let (r0, r1) = match (r0, r1) {
        (Some(a), Some(b)) => (a, b),
        _ => return Ok(None),
    };
    if r0.len() < 4 || r1.len() < 5 {
        return Ok(None);
    }
    Ok(Some(CapitalFlow {
        market,
        code: code.to_string(),
        main_buy: json_to_f64(&r0[0]),
        main_sell: json_to_f64(&r0[1]),
        retail_buy: json_to_f64(&r0[2]),
        retail_sell: json_to_f64(&r0[3]),
        buy5: json_to_f64(&r1[0]),
        sell5: json_to_f64(&r1[1]),
        big5: json_to_f64(&r1[3]),
        mid5: json_to_f64(&r1[4]),
        symbol: String::new(),
    }))
}

// ------------------------------------------------------------------ //
// 集合竞价 0x123D / 市场异动 0x1237
// ------------------------------------------------------------------ //

pub fn build_auction_request(market: u16, code: &str, start: u32, count: u32) -> Vec<u8> {
    let mut body = Vec::with_capacity(42);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad22(code));
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    body.extend_from_slice(&[0u8; 10]);
    mac_request(0x123D, &body, MAC_HEAD_FLAG)
}

pub fn parse_auction(body: &[u8]) -> Result<Vec<AuctionItem>, String> {
    if body.len() < 28 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    cur.pos = 24;
    let count = cur.u32()? as usize;
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let off = 36 + i * 16;
        if off + 16 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = off;
        let time_sec = c.i32()? as i64;
        let price = c.f32()? as f64;
        let matched = c.u32()? as i64;
        let unmatched = c.i32()? as i64;
        let (h, m, s) = (time_sec / 3600, time_sec % 3600 / 60, time_sec % 60);
        out.push(AuctionItem {
            time: format!("{h:02}:{m:02}:{s:02}"),
            price,
            matched,
            unmatched,
            symbol: String::new(),
        });
    }
    Ok(out)
}

pub fn build_unusual_request(market: u16, start: u16, count: u16) -> Vec<u8> {
    let mut body = Vec::with_capacity(24);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&[0u8; 2]);
    body.extend_from_slice(&count.to_le_bytes());
    body.extend_from_slice(&[0u8; 2]);
    for v in [1u16, 200, 30, 40, 50, 200] {
        body.extend_from_slice(&v.to_le_bytes());
    }
    mac_request(0x1237, &body, MAC_HEAD_FLAG)
}

fn unusual_desc(utype: i64, data: &[u8]) -> (String, f64) {
    if data.len() < 13 {
        return (String::new(), 0.0);
    }
    let mut c = Cursor::new(data);
    let _v1 = c.u8();
    let v2 = c.f32().unwrap_or(0.0) as f64;
    let name = match utype {
        0x03 => "主力买卖",
        0x04 => "加速拉升",
        0x05 => "加速下跌",
        0x06 => "低位反弹",
        0x07 => "高位回落",
        0x08 => "撑杆跳高",
        0x09 => "平台跳水",
        0x0A => "单笔冲涨跌",
        0x0B => "区间放量",
        0x0C => "区间缩量",
        0x10 => "大单托盘",
        0x11 => "大单压盘",
        0x12 => "大单锁盘",
        0x13 => "竞价试买",
        0x14 => "竞价涨跌",
        _ => return (utype.to_string(), v2),
    };
    (name.to_string(), v2)
}

pub fn parse_unusual(body: &[u8]) -> Result<Vec<UnusualItem>, String> {
    let mut cur = Cursor::new(body);
    let count = cur.u16()? as usize;
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let off = 2 + i * 32;
        if off + 32 > body.len() {
            break;
        }
        let mut c = Cursor::new(body);
        c.pos = off;
        let market = c.u16()? as i64;
        let code = decode_gbk(c.bytes(6)?);
        let _p1 = c.u8()?;
        let utype = c.u8()? as i64;
        let _p2 = c.u8()?;
        let _idx = c.u16()?;
        let _z = c.u16()?;
        let (desc, value) = unusual_desc(utype, body.get(off + 15..off + 28).unwrap_or_default());
        let hour = *body.get(off + 29).ok_or("unusual time 截断")? as i64;
        let minute_sec = u16::from_le_bytes([body[off + 30], body[off + 31]]) as i64;
        out.push(UnusualItem {
            market,
            code,
            name: String::new(),
            type_: utype,
            desc,
            value,
            time: format!("{hour:02}:{:02}:{:02}", minute_sec / 100, minute_sec % 100),
            symbol: String::new(),
        });
    }
    // 文本段: 股票名
    let text_raw = body.get(2 + count * 32..).unwrap_or_default();
    let text = decode_gbk_ignore(text_raw);
    let text = text.trim_matches(',');
    for (i, item) in out.iter_mut().enumerate() {
        if i == 0 && text.is_empty() {
            break;
        }
        let names: Vec<&str> = text.split(',').collect();
        if i < names.len() {
            item.name = names[i].to_string();
        }
    }
    Ok(out)
}

// ------------------------------------------------------------------ //
// 个股特征快照 0x122A / 扩展市场商品 0x2562 / 服务器信息 0x120F
// ------------------------------------------------------------------ //

pub fn build_symbol_info_request(market: u16, code: &str) -> Vec<u8> {
    let mut body = Vec::with_capacity(40);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad22(code));
    body.extend_from_slice(&1u32.to_le_bytes());
    body.extend_from_slice(&[0u8; 12]);
    mac_request(0x122A, &body, MAC_HEAD_FLAG)
}

pub fn parse_symbol_info(body: &[u8], market: i64) -> Result<SymbolSnapshot, String> {
    let mut cur = Cursor::new(body);
    cur.pos = 8;
    let _market = cur.u16()?;
    let code = decode_gbk(cur.bytes(22)?);
    let name = decode_gbk(cur.bytes(44)?);
    cur.pos = 96;
    let date = cur.u32()? as i64;
    let t = cur.u32()? as i64;
    let activity = cur.u32()? as i64;
    let pre_close = cur.f32()? as f64;
    let open_ = cur.f32()? as f64;
    let high = cur.f32()? as f64;
    let low = cur.f32()? as f64;
    let close = cur.f32()? as f64;
    let _momentum = cur.f32()?;
    let vol = cur.u32()? as i64;
    let amount = cur.f32()? as f64;
    let _in_vol = cur.u32()?;
    let _out_vol = cur.u32()?;
    cur.pos = 148;
    let turnover = cur.u32()? as f64;
    let avg_price = cur.f32()? as f64;
    Ok(SymbolSnapshot {
        market,
        code,
        name,
        date,
        time: t,
        activity,
        pre_close,
        open: open_,
        high,
        low,
        close,
        vol: vol as f64,
        amount,
        turnover,
        avg_price,
        symbol: String::new(),
    })
}

pub fn build_goods_list_request(market: u16, start: u32, count: u32) -> Vec<u8> {
    let mut body = Vec::with_capacity(10);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&start.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    mac_request(0x2562, &body, MAC_HEAD_FLAG)
}

pub fn parse_goods_list(body: &[u8]) -> Result<Vec<GoodsItem>, String> {
    let mut cur = Cursor::new(body);
    let count = cur.u16()? as usize;
    let mut out = Vec::with_capacity(count);
    for _ in 0..count {
        let off = cur.pos;
        if off + 48 > body.len() {
            break;
        }
        let category = cur.u16()? as i64;
        let name = decode_gbk(cur.bytes(23)?);
        let _u = cur.u16()?;
        let index = cur.u32()? as i64;
        let switch = cur.u8()? as i64;
        let v1 = cur.f32()? as f64;
        let _v2 = cur.f32()?;
        let _v3 = cur.f32()?;
        let _c1 = cur.u16()?;
        let _c2 = cur.u16()?;
        out.push(GoodsItem {
            category,
            name,
            code: v1,
            switch,
            index,
        });
    }
    Ok(out)
}

pub fn build_server_info_request() -> Vec<u8> {
    let mut body = Vec::with_capacity(68);
    body.extend_from_slice(&[0x04, 0x00, 0x2d, 0x31]);
    body.extend_from_slice(&[0u8; 8]);
    body.extend_from_slice(&[0x00, 0x27, 0x06, 0x0e]);
    body.extend_from_slice(&[0u8; 52]);
    mac_request(0x120F, &body, MAC_HEAD_FLAG)
}

pub fn parse_server_info(body: &[u8]) -> Result<ServerInfo, String> {
    if body.len() < 87 {
        return Ok(ServerInfo {
            date: 0,
            last_trade_date: 0,
            sessions: vec![],
        });
    }
    let mut cur = Cursor::new(body);
    cur.pos = 22; // 2 count + 8 flags + 3 tag + 9 reserved
    let date = cur.u32()? as i64;
    cur.skip(4)?; // ts1
    let mut sessions = Vec::new();
    for _ in 0..2 {
        let t0 = cur.u16()? as i64;
        let t1 = cur.u16()? as i64;
        cur.skip(12)?; // 8H 块共 16B，取前 2 个（570=09:30, 690=11:30）
        sessions.push((t0, t1));
    }
    cur.skip(1)?; // flag
    let last_date = cur.u32()? as i64;
    Ok(ServerInfo {
        date,
        last_trade_date: last_date,
        sessions,
    })
}

// ------------------------------------------------------------------ //
// K线偏移 0x124A / 远程文件 0x1215·0x1217 / 分时缩略 0x254D
// ------------------------------------------------------------------ //

pub fn build_kline_offset_request(offset: u32, count: u32) -> Vec<u8> {
    let mut body = Vec::with_capacity(13);
    body.extend_from_slice(&offset.to_le_bytes());
    body.extend_from_slice(&count.to_le_bytes());
    body.extend_from_slice(&[0u8; 5]);
    mac_request(0x124A, &body, MAC_HEAD_FLAG)
}

/// 返回 (total, returned)。⚠️ total 是**大端**。
pub fn parse_kline_offset(body: &[u8]) -> Result<(i64, i64), String> {
    if body.len() < 8 {
        return Err("kline offset body 过短".into());
    }
    let total = u32::from_be_bytes([body[0], body[1], body[2], body[3]]) as i64;
    let returned = u32::from_le_bytes([body[4], body[5], body[6], body[7]]) as i64;
    Ok((total, returned))
}

pub fn build_file_list_request(filename: &str) -> Vec<u8> {
    let mut body = Vec::with_capacity(104);
    body.extend_from_slice(&0u32.to_le_bytes());
    body.extend_from_slice(&gbk_pad(filename, 70));
    body.extend_from_slice(&[0u8; 30]);
    mac_request(0x1215, &body, MAC_HEAD_FLAG)
}

pub fn parse_file_list(body: &[u8]) -> Result<FileMeta, String> {
    let mut cur = Cursor::new(body);
    let offset = cur.u32()? as i64;
    let size = cur.u32()? as i64;
    let flag = cur.u8()? as i64;
    let md5 = decode_ascii_trim(body.get(9..41).unwrap_or_default());
    Ok(FileMeta {
        offset,
        size,
        flag,
        md5,
    })
}

pub fn build_file_download_request(filename: &str, index: u32, offset: u32, size: u32) -> Vec<u8> {
    let mut body = Vec::with_capacity(112);
    body.extend_from_slice(&index.to_le_bytes());
    body.extend_from_slice(&offset.to_le_bytes());
    body.extend_from_slice(&size.to_le_bytes());
    body.extend_from_slice(&gbk_pad(filename, 70));
    body.extend_from_slice(&[0u8; 30]);
    mac_request(0x1217, &body, MAC_HEAD_FLAG)
}

pub fn parse_file_download(body: &[u8]) -> Result<Vec<u8>, String> {
    Ok(body.get(8..).unwrap_or_default().to_vec())
}

pub fn build_chart_sampling_request(market: u16, code: &str) -> Vec<u8> {
    let mut body = Vec::with_capacity(37);
    body.extend_from_slice(&market.to_le_bytes());
    body.extend_from_slice(&pad22(code));
    body.extend_from_slice(&1u16.to_le_bytes());
    body.extend_from_slice(&20u16.to_le_bytes());
    body.extend_from_slice(&[0u8; 9]);
    mac_request(0x254D, &body, MAC_HEAD_FLAG)
}

pub fn parse_chart_sampling(body: &[u8]) -> Result<Vec<f64>, String> {
    if body.len() < 42 {
        return Ok(vec![]);
    }
    let mut cur = Cursor::new(body);
    cur.pos = 40;
    let count = cur.u16()? as usize;
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let off = 42 + i * 4;
        if off + 4 > body.len() {
            break;
        }
        out.push(
            f32::from_le_bytes([body[off], body[off + 1], body[off + 2], body[off + 3]]) as f64,
        );
    }
    Ok(out)
}
