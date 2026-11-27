//! 通达信协议解析（M0 spike：报价 0x053E 响应）。
//!
//! 与 Python 版逐字段对齐：
//! - `src/pytdxdata/protocol/price.py`（变长有符号整数）
//! - `src/pytdxdata/protocol/volume.py`（4 字节自定义浮点）
//! - `src/pytdxdata/protocol/commands/quotes.py`（报价记录布局、小数位、server_time）

/// 变长有符号整数解码：首字节 bit7=继续、bit6=符号、bit5~0=低 6 位；后续 7 位/字节。
pub fn get_price(data: &[u8], mut pos: usize) -> Result<(i64, usize), String> {
    let b = *data.get(pos).ok_or("price varint 截断")?;
    let mut value = (b & 0x3F) as i64;
    let negative = (b & 0x40) != 0;
    if b & 0x80 != 0 {
        let mut bit_shift = 6u32;
        loop {
            pos += 1;
            let b = *data.get(pos).ok_or("price varint 截断")?;
            value |= ((b & 0x7F) as i64) << bit_shift;
            bit_shift += 7;
            if b & 0x80 == 0 {
                break;
            }
        }
    }
    pos += 1;
    Ok((if negative { -value } else { value }, pos))
}

fn pow2(exp: i32) -> f64 {
    if exp >= 0 {
        if exp < 63 {
            (1u64 << exp) as f64
        } else {
            2f64.powi(exp)
        }
    } else if -exp < 63 {
        1.0 / (1u64 << (-exp)) as f64
    } else {
        2f64.powi(exp)
    }
}

/// 4 字节自定义浮点（成交额/股本专用）。
pub fn decode_volume(ivol: u32) -> f64 {
    if ivol == 0 {
        return 0.0;
    }
    let logpoint = ((ivol >> 24) & 0xFF) as i32;
    let hleax = ((ivol >> 16) & 0xFF) as u32;
    let lheax = ((ivol >> 8) & 0xFF) as u32;
    let lleax = (ivol & 0xFF) as u32;

    let base = pow2(logpoint * 2 - 0x7F);
    let exp_h = logpoint * 2 - 0x86;
    let hi = if hleax > 0x80 {
        pow2(exp_h) * 128.0 + (hleax & 0x7F) as f64 * pow2(exp_h + 1)
    } else {
        pow2(exp_h) * hleax as f64
    };
    let mut mid = pow2(logpoint * 2 - 0x8E) * lheax as f64;
    let mut lo = pow2(logpoint * 2 - 0x96) * lleax as f64;
    if hleax & 0x80 != 0 {
        mid *= 2.0;
        lo *= 2.0;
    }
    base + hi + mid + lo
}

/// 报价小数位（静态前缀规则，与 `price_decimal_digits` 兜底一致）。
///
/// 查找顺序在 Python 侧是「权威表 → 静态规则」；spike 阶段只带静态规则，
/// 权威表（证券清单灌入）在 M1 上收。
pub fn decimal_digits_static(market: u8, code: &str) -> u32 {
    if market == 1 {
        if code.starts_with('5') {
            return 3; // 基金/ETF/LOF
        }
        if code.starts_with("900") {
            return 3; // B股
        }
        if code.starts_with("000")
            || code.starts_with("36")
            || code.starts_with("88")
            || code.starts_with("99")
            || code.starts_with('7')
            || code.starts_with('6')
        {
            return 2; // 指数/板块/优先股/配售/股票
        }
        return 4; // 债券/回购/ABS
    }
    if market == 0 {
        const THREE: [&str; 15] = [
            "080", "158", "159", "160", "161", "162", "163", "164", "165", "166", "167", "168",
            "169", "180", "181",
        ];
        const TWO: [&str; 13] = [
            "000", "001", "002", "003", "070", "140", "200", "201", "300", "301", "302", "395",
            "399",
        ];
        if THREE.iter().any(|p| code.starts_with(p)) {
            return 3;
        }
        if TWO.iter().any(|p| code.starts_with(p)) {
            return 2;
        }
        return 4;
    }
    2
}

/// A股指数判定：88 开头板块指数 / 沪市 000 / 深市 399。深市 000001 是股票不是指数。
pub fn is_cn_index(market: u8, code: &str) -> bool {
    code.starts_with("88")
        || (code.starts_with("000") && market == 1)
        || (code.starts_with("399") && market == 0)
}

/// 服务端怪癖：SS 落在 50~59 时写成 90~99（编码值多 40 秒）。
pub const SERVER_TIME_SKEW: i64 = 40;

/// 报价快照时间解码：十进制位拼接 `HH MM SS` + `digits` 位小数。
pub fn format_server_time(raw: i64, digits: u32) -> String {
    if raw <= 0 {
        return String::new();
    }
    let d = if digits <= 6 { digits } else { 2 };
    let scale = 10i64.pow(d);
    let frac = raw % scale;
    let rest = raw / scale;
    let mut seconds = rest % 100;
    let minutes = (rest / 100) % 100;
    let hours = rest / 10000;
    if seconds >= 60 {
        seconds -= SERVER_TIME_SKEW;
    }
    if hours > 23 || minutes > 59 || !(0..=59).contains(&seconds) {
        return String::new();
    }
    format!(
        "{:02}:{:02}:{:02}.{:0width$}",
        hours,
        minutes,
        seconds,
        frac,
        width = d as usize
    )
}

/// 一条报价记录（价格已按小数位还原）。
#[derive(Debug, Clone, Default)]
pub struct QuoteRow {
    pub market: u8,
    pub code: String,
    pub price: f64,
    pub pre_close: f64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub vol: f64,
    pub amount: f64,
    pub cur_vol: f64,
    pub s_vol: f64,
    pub b_vol: f64,
    pub open_amount: f64,
    pub rise_speed: f64,
    pub trading_status: u16,
    pub decimal_point: u8,
    pub server_time: String,
    pub bid_price: [f64; 5],
    pub bid_vol: [f64; 5],
    pub ask_price: [f64; 5],
    pub ask_vol: [f64; 5],
}

/// 解析 0x053E 响应 body（解压后）。
pub fn parse_quotes(body: &[u8]) -> Result<Vec<QuoteRow>, String> {
    let mut pos = 2usize; // 跳过 2 字节魔数
    if body.len() < 4 {
        return Err("quotes 响应过短".into());
    }
    let num = u16::from_le_bytes([body[pos], body[pos + 1]]) as usize;
    pos += 2;
    let mut out = Vec::with_capacity(num);

    for _ in 0..num {
        if pos + 9 > body.len() {
            return Err(format!("quote record header 截断 @{pos}"));
        }
        let market = body[pos];
        let code = String::from_utf8_lossy(&body[pos + 1..pos + 7])
            .trim_end_matches('\0')
            .to_string();
        pos += 9;

        let (price_raw, p) = get_price(body, pos)?;
        let (last_close_diff, p) = get_price(body, p)?;
        let (open_diff, p) = get_price(body, p)?;
        let (high_diff, p) = get_price(body, p)?;
        let (low_diff, p) = get_price(body, p)?;
        let (unknown_0, p) = get_price(body, p)?; // server_time 原始
        let (_unknown_1, p) = get_price(body, p)?;
        let (vol, p) = get_price(body, p)?;
        let (cur_vol, p) = get_price(body, p)?;
        if p + 4 > body.len() {
            return Err(format!("volume 截断 @{p}"));
        }
        let ivol = u32::from_le_bytes([body[p], body[p + 1], body[p + 2], body[p + 3]]);
        let amount = decode_volume(ivol);
        let mut pos2 = p + 4;
        let (s_vol, p) = get_price(body, pos2)?;
        let (b_vol, p) = get_price(body, p)?;
        let (_unknown_2, p) = get_price(body, p)?;
        let (unknown_3, p) = get_price(body, p)?;
        pos2 = p;

        let mut bid_price = [0f64; 5];
        let mut bid_vol = [0f64; 5];
        let mut ask_price = [0f64; 5];
        let mut ask_vol = [0f64; 5];
        let mut p = pos2;
        for d in 0..5 {
            let (bd, q) = get_price(body, p)?;
            let (ad, q) = get_price(body, q)?;
            let (bv, q) = get_price(body, q)?;
            let (av, q) = get_price(body, q)?;
            p = q;
            // 价格差分先存原始整数，最后统一除以 10**dp
            bid_price[d] = bd as f64;
            ask_price[d] = ad as f64;
            bid_vol[d] = bv as f64;
            ask_vol[d] = av as f64;
        }
        if p + 2 > body.len() {
            return Err(format!("quote tail 截断 @{p}"));
        }
        let trading_status = u16::from_le_bytes([body[p], body[p + 1]]);
        p += 2;
        for _ in 0..4 {
            let (_, q) = get_price(body, p)?;
            p = q;
        }
        if p + 4 > body.len() {
            return Err(format!("quote tail2 截断 @{p}"));
        }
        let rise_speed = i16::from_le_bytes([body[p], body[p + 1]]) as f64 / 100.0;
        pos = p + 4;

        let dp = decimal_digits_static(market, &code);
        let div = 10f64.powi(dp as i32);
        let price = price_raw as f64 / div;
        let server_time = if is_cn_index(market, &code) {
            String::new()
        } else {
            format_server_time(unknown_0, dp)
        };
        for d in 0..5 {
            bid_price[d] = (price_raw as f64 + bid_price[d]) / div;
            ask_price[d] = (price_raw as f64 + ask_price[d]) / div;
        }
        out.push(QuoteRow {
            market,
            code,
            price,
            pre_close: (price_raw + last_close_diff) as f64 / div,
            open: (price_raw + open_diff) as f64 / div,
            high: (price_raw + high_diff) as f64 / div,
            low: (price_raw + low_diff) as f64 / div,
            vol: vol as f64,
            amount,
            cur_vol: cur_vol as f64,
            s_vol: s_vol as f64,
            b_vol: b_vol as f64,
            open_amount: unknown_3 as f64,
            rise_speed,
            trading_status,
            decimal_point: dp as u8,
            server_time,
            bid_price,
            bid_vol,
            ask_price,
            ask_vol,
        });
    }
    Ok(out)
}

/// 构造 0x053E 请求（80 只/次上限由调用方保证）。
pub fn build_quotes_request(stocks: &[(u8, String)]) -> Vec<u8> {
    let n = stocks.len();
    let payload_len = n * 7 + 12;
    let mut buf = Vec::with_capacity(22 + n * 7);
    buf.extend_from_slice(&0x010cu16.to_le_bytes());
    buf.extend_from_slice(&0x0200_6320u32.to_le_bytes());
    buf.extend_from_slice(&(payload_len as u16).to_le_bytes());
    buf.extend_from_slice(&(payload_len as u16).to_le_bytes());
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn varint_roundtrip() {
        // 与 Python put_price/get_price 对拍用的固定样例
        let (v, pos) = get_price(&[0x3F], 0).unwrap();
        assert_eq!((v, pos), (63, 1));
        let (v, _) = get_price(&[0x7F, 0x01], 0).unwrap();
        assert_eq!(v, -63);
        let (v, _) = get_price(&[0x81, 0x01], 0).unwrap();
        assert_eq!(v, 65);
    }

    #[test]
    fn volume_zero() {
        assert_eq!(decode_volume(0), 0.0);
    }

    #[test]
    fn server_time_examples() {
        assert_eq!(format_server_time(13224002, 2), "13:22:40.02");
        assert_eq!(format_server_time(132245903, 3), "13:22:45.903");
        assert_eq!(format_server_time(1310228050, 4), "13:10:22.8050");
        // SS=50~59 被服务端写成 90~99：13:22:55.02 编码为 ...95 02（多 40 秒）
        assert_eq!(format_server_time(13229502, 2), "13:22:55.02");
        // 指数/garbage 返回空
        assert_eq!(format_server_time(0, 2), "");
        assert_eq!(format_server_time(99999999, 2), "");
    }

    #[test]
    fn decimals_static() {
        assert_eq!(decimal_digits_static(1, "600000"), 2);
        assert_eq!(decimal_digits_static(1, "510300"), 3);
        assert_eq!(decimal_digits_static(1, "900901"), 3);
        assert_eq!(decimal_digits_static(1, "019547"), 4);
        assert_eq!(decimal_digits_static(0, "000001"), 2);
        assert_eq!(decimal_digits_static(1, "000001"), 2); // 上证指数
    }

    #[test]
    fn index_detection() {
        assert!(is_cn_index(1, "000001"));
        assert!(is_cn_index(0, "399001"));
        assert!(is_cn_index(1, "880001"));
        assert!(!is_cn_index(0, "000001")); // 平安银行
    }

    #[test]
    fn request_layout() {
        let req = build_quotes_request(&[(1, "600000".into())]);
        assert_eq!(req.len(), 22 + 7);
        assert_eq!(u16::from_le_bytes([req[0], req[1]]), 0x010C);
        assert_eq!(u16::from_le_bytes([req[20], req[21]]), 1); // n
    }
}
