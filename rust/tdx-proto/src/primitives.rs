//! 协议原语：变长整数、自定义浮点、价格标度、server_time。
//!
//! 与 Python 版逐字对齐：
//! - `src/pytdxdata/protocol/price.py`（变长有符号整数）
//! - `src/pytdxdata/protocol/volume.py`（4 字节自定义浮点）
//! - `src/pytdxdata/protocol/commands/quotes.py`（小数位、server_time）

use std::collections::{HashMap, HashSet};
use std::sync::Mutex;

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

/// 将整数编码为变长格式（构造请求包用），与 Python `put_price` 同格式。
pub fn put_price(value: i64) -> Vec<u8> {
    let negative = value < 0;
    let mut value = value.unsigned_abs();
    let mut first = (value & 0x3F) as u8;
    value >>= 6;
    if negative {
        first |= 0x40;
    }
    if value != 0 {
        first |= 0x80;
    }
    let mut result = vec![first];
    while value != 0 {
        let mut b = (value & 0x7F) as u8;
        value >>= 7;
        if value != 0 {
            b |= 0x80;
        }
        result.push(b);
    }
    result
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

// ====================================================================== //
// 权威小数位表（由证券清单 SecurityInfo.decimal_point 灌入）
// ====================================================================== //

#[derive(Default)]
struct DecimalState {
    prefix: HashMap<(u8, String), u32>,
    code: HashMap<(u8, String), u32>,
    mixed: HashSet<(u8, String)>,
    source: String,
}

static DECIMAL: Mutex<Option<DecimalState>> = Mutex::new(None);

/// 用证券清单灌入权威小数位表（按三位代码前缀归并，混合前缀退化为逐代码查表）。
/// 与 Python `install_decimal_map` 同算法。
pub fn install_decimal_map(items: &[(u8, String, u32)]) -> (usize, usize, usize) {
    let mut votes: HashMap<(u8, String), HashMap<u32, usize>> = HashMap::new();
    let mut per_code: HashMap<(u8, String), u32> = HashMap::new();
    for (market, code, dp) in items {
        let c = code.trim_end_matches('\0').to_string();
        if c.len() < 3 {
            continue;
        }
        let m = *market;
        if m != 0 && m != 1 {
            continue;
        }
        if *dp == 0 {
            continue;
        }
        per_code.insert((m, c.clone()), *dp);
        let key = (m, c[..3].to_string());
        *votes.entry(key).or_default().entry(*dp).or_default() += 1;
    }
    let mut st = DecimalState::default();
    let mut mixed: HashSet<(u8, String)> = HashSet::new();
    for (key, bucket) in &votes {
        if bucket.len() == 1 {
            st.prefix.insert(key.clone(), *bucket.keys().next().unwrap());
        } else {
            mixed.insert(key.clone());
        }
    }
    for ((m, c), d) in &per_code {
        if mixed.contains(&(*m, c[..3].to_string())) {
            st.code.insert((*m, c.clone()), *d);
        }
    }
    let n_mixed = mixed.len();
    let stats = (st.prefix.len(), st.code.len(), n_mixed);
    st.mixed = mixed;
    st.source = "universe".to_string();
    *DECIMAL.lock().unwrap() = Some(st);
    stats
}

/// 清空权威表（回到纯静态前缀规则；测试与排障用）。
pub fn clear_decimal_map() {
    *DECIMAL.lock().unwrap() = None;
}

/// 静态前缀规则（兜底），与 Python `_decimal_digits_static` 一致。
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

/// 报价小数位：权威表 → 静态前缀规则。与 Python `price_decimal_digits` 同查找顺序。
pub fn price_decimal_digits(market: u8, code: &str) -> u32 {
    let code = code.trim_end_matches('\0');
    let guard = DECIMAL.lock().unwrap();
    if let Some(st) = guard.as_ref() {
        if market == 0 || market == 1 {
            let key3 = (market, code[..code.len().min(3)].to_string());
            if let Some(hit) = st.prefix.get(&key3) {
                return *hit;
            }
            if let Some(hit) = st.code.get(&(market, code.to_string())) {
                return *hit;
            }
        }
    }
    decimal_digits_static(market, code)
}

/// A股指数判定：88 开头板块指数 / 沪市 000 / 深市 399。深市 000001 是股票不是指数。
pub fn is_cn_index(market: u8, code: &str) -> bool {
    code.starts_with("88")
        || (code.starts_with("000") && market == 1)
        || (code.starts_with("399") && market == 0)
}

/// 逐笔 `trade_count` 是否是真实成交笔数（指数/多数场内基金为 False）。
/// 与 Python `symbols.has_order_count` 同规则。
pub fn has_order_count(market: u8, code: &str) -> bool {
    if is_cn_index(market, code) {
        return false;
    }
    if market == 1 {
        return !matches!(&code[..code.len().min(2)], "51" | "52" | "56" | "58");
    }
    if market == 0 {
        let c3 = &code[..code.len().min(3)];
        let c2 = &code[..code.len().min(2)];
        return !(c3 == "159" || matches!(c2, "15" | "16" | "17" | "18"));
    }
    true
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn varint_roundtrip() {
        let (v, pos) = get_price(&[0x3F], 0).unwrap();
        assert_eq!((v, pos), (63, 1));
        let (v, _) = get_price(&[0x7F, 0x01], 0).unwrap();
        assert_eq!(v, -63);
        let (v, _) = get_price(&[0x81, 0x01], 0).unwrap();
        assert_eq!(v, 65);
        assert_eq!(put_price(63), vec![0x3F]);
        assert_eq!(put_price(-63), vec![0x7F]); // 规范编码（[0x7F,0x01] 解码同为 -63，0x01 不消费）
        assert_eq!(put_price(65), vec![0x81, 0x01]);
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
        assert_eq!(format_server_time(13229502, 2), "13:22:55.02");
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
        assert_eq!(decimal_digits_static(1, "000001"), 2);
    }

    #[test]
    fn index_and_order_count() {
        assert!(is_cn_index(1, "000001"));
        assert!(is_cn_index(0, "399001"));
        assert!(!is_cn_index(0, "000001"));
        assert!(!has_order_count(1, "510050")); // 沪 ETF
        assert!(has_order_count(1, "600000"));
        assert!(has_order_count(1, "113050")); // 可转债
        assert!(!has_order_count(0, "159919")); // 深 ETF
    }
}
