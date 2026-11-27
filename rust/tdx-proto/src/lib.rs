//! tdx-proto：通达信协议编解码（M1 全量 41 Cmd + 三通道帧）。
//!
//! 与 Python `src/pytdxdata/protocol/` 逐字段对齐，黄金样本回放交叉验证见
//! `tests/golden.rs`（样本在项目根 `tests/golden/`，由 `scripts/spike/golden.py` 录制）。

pub mod cursor;
pub mod datetime;
pub mod ex;
pub mod finance;
pub mod frame;
pub mod kline;
pub mod mac_ext;
pub mod minute;
pub mod primitives;
pub mod quotes;
pub mod replay;
pub mod seclist;
pub mod std_ext;
pub mod transaction;
pub mod types;

pub use primitives::{
    decode_volume, decimal_digits_static, format_server_time, get_price, has_order_count,
    install_decimal_map, is_cn_index, price_decimal_digits, put_price, clear_decimal_map,
};
pub use quotes::build_quotes_request;
pub use replay::{json_diff, json_eq, replay_build, replay_parse};

// ====================================================================== //
// M0 兼容视图：旧 QuoteRow 形状（tdx-net / tdx-format / tdxd-bench 在用）
// ====================================================================== //

/// 一条报价记录（价格已按小数位还原）。M0 形状：五档为定长数组。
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

impl From<types::SecurityQuote> for QuoteRow {
    fn from(q: types::SecurityQuote) -> Self {
        let mut bid_price = [0.0; 5];
        let mut bid_vol = [0.0; 5];
        let mut ask_price = [0.0; 5];
        let mut ask_vol = [0.0; 5];
        for (i, (p, v)) in q.bid.iter().enumerate().take(5) {
            bid_price[i] = *p;
            bid_vol[i] = *v;
        }
        for (i, (p, v)) in q.ask.iter().enumerate().take(5) {
            ask_price[i] = *p;
            ask_vol[i] = *v;
        }
        QuoteRow {
            market: q.market as u8,
            code: q.code,
            price: q.price,
            pre_close: q.pre_close,
            open: q.open,
            high: q.high,
            low: q.low,
            vol: q.vol,
            amount: q.amount,
            cur_vol: q.cur_vol,
            s_vol: q.s_vol,
            b_vol: q.b_vol,
            open_amount: q.open_amount,
            rise_speed: q.rise_speed,
            trading_status: q.trading_status as u16,
            decimal_point: q.decimal_point as u8,
            server_time: q.server_time,
            bid_price,
            bid_vol,
            ask_price,
            ask_vol,
        }
    }
}

/// 解析 0x053E 响应（M0 兼容入口，返回旧 QuoteRow 形状）。
pub fn parse_quotes(body: &[u8]) -> Result<Vec<QuoteRow>, String> {
    Ok(quotes::parse_quotes(body)?
        .into_iter()
        .map(QuoteRow::from)
        .collect())
}
