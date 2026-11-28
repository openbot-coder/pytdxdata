//! 输出记录类型。字段名与 Python `models/__init__.py` dataclass **逐一对应**
//! （黄金样本 expected.json 按这些名字序列化）。

use serde::Serialize;
use std::collections::BTreeMap;

pub type Fields = BTreeMap<String, f64>;

#[derive(Debug, Clone, Default, Serialize)]
pub struct SecurityBar {
    pub market: i64,
    pub code: String,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub vol: f64,
    pub amount: f64,
    pub year: i64,
    pub month: i64,
    pub day: i64,
    pub hour: i64,
    pub minute: i64,
    pub symbol: String,
    pub settle: Option<f64>,
    pub position: Option<f64>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct SecurityQuote {
    pub market: i64,
    pub code: String,
    pub price: f64,
    pub pre_close: f64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub vol: f64,
    pub amount: f64,
    pub s_vol: f64,
    pub b_vol: f64,
    pub bid: Vec<(f64, f64)>,
    pub ask: Vec<(f64, f64)>,
    pub server_time: String,
    pub trading_status: i64,
    pub cur_vol: f64,
    pub rise_speed: f64,
    pub limit_up: f64,
    pub limit_down: f64,
    pub decimal_point: i64,
    pub open_amount: f64,
    pub symbol: String,
    pub name: String,
    pub fields: Fields,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct SecurityInfo {
    pub market: i64,
    pub code: String,
    pub name: String,
    pub volunit: i64,
    pub decimal_point: i64,
    pub pre_close: f64,
    pub symbol: String,
    pub kind: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct TransactionRecord {
    pub market: i64,
    pub code: String,
    pub time: String,
    pub price: f64,
    pub vol: f64,
    pub trade_count: i64,
    pub bs_flag: i64,
    pub symbol: String,
    pub fields: Fields,
    pub trade_count_available: bool,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct MinuteBar {
    pub price: f64,
    pub vol: f64,
    pub avg_price: f64,
    pub hour: i64,
    pub minute: i64,
    pub symbol: String,
    pub market: i64,
    pub code: String,
    pub date: i64,
    pub fields: Fields,
    pub day_offset: i64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct XdxrRecord {
    pub market: i64,
    pub code: String,
    pub year: i64,
    pub month: i64,
    pub day: i64,
    pub category: i64,
    pub name: String,
    pub fenhong: f64,
    pub peigujia: f64,
    pub songzhuangu: f64,
    pub peigu: f64,
    pub suogu: f64,
    pub xingquanjia: f64,
    pub fenshu: f64,
    pub panqian_liutong: f64,
    pub qian_zongguben: f64,
    pub panhou_liutong: f64,
    pub hou_zongguben: f64,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct FinanceRecord {
    pub market: i64,
    pub code: String,
    pub liutong_guben: f64,
    pub zong_guben: f64,
    pub guojia_gu: f64,
    pub faqiren_faren_gu: f64,
    pub faren_gu: f64,
    pub b_gu: f64,
    pub h_gu: f64,
    pub zhigong_gu: f64,
    pub province: i64,
    pub industry: i64,
    pub updated_date: i64,
    pub ipo_date: i64,
    pub gudong_renshu: f64,
    pub zong_zichan: f64,
    pub liudong_zichan: f64,
    pub guding_zichan: f64,
    pub wuxing_zichan: f64,
    pub liudong_fuzhai: f64,
    pub changqi_fuzhai: f64,
    pub ziben_gongjijin: f64,
    pub jing_zichan: f64,
    pub zhuying_shouru: f64,
    pub zhuying_lirun: f64,
    pub yingshou_zhangkuan: f64,
    pub yingye_lirun: f64,
    pub touzi_shouyu: f64,
    pub jingying_xianjinliu: f64,
    pub zong_xianjinliu: f64,
    pub cunhuo: f64,
    pub lirun_zonghe: f64,
    pub shuihou_lirun: f64,
    pub jing_lirun: f64,
    pub weifen_lirun: f64,
    pub meigujing_zichan: f64,
    pub reserve2: f64,
    pub symbol: String,
}

// ===== MAC 扩展命令模型 =====

#[derive(Debug, Clone, Default, Serialize)]
pub struct BoardInfo {
    pub market: i64,
    pub code: String,
    pub name: String,
    pub price: f64,
    pub rise_speed: f64,
    pub pre_close: f64,
    pub symbol_market: i64,
    pub symbol_code: String,
    pub symbol_name: String,
    pub symbol_price: f64,
    pub symbol_rise_speed: f64,
    pub symbol_pre_close: f64,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct MemberQuote {
    pub market: i64,
    pub code: String,
    pub name: String,
    pub fields: Fields,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct BelongBoard {
    pub market: i64,
    pub board_code: String,
    pub board_name: String,
    pub close: f64,
    pub pre_close: f64,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct AuctionItem {
    pub time: String,
    pub price: f64,
    pub matched: i64,
    pub unmatched: i64,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct UnusualItem {
    pub market: i64,
    pub code: String,
    pub name: String,
    #[serde(rename = "type")]
    pub type_: i64,
    pub desc: String,
    pub value: f64,
    pub time: String,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct SymbolSnapshot {
    pub market: i64,
    pub code: String,
    pub name: String,
    pub date: i64,
    pub time: i64,
    pub activity: i64,
    pub pre_close: f64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub vol: f64,
    pub amount: f64,
    pub turnover: f64,
    pub avg_price: f64,
    pub symbol: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct GoodsItem {
    pub category: i64,
    pub name: String,
    pub code: f64,
    pub switch: i64,
    pub index: i64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct ServerInfo {
    pub date: i64,
    pub last_trade_date: i64,
    pub sessions: Vec<(i64, i64)>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct CapitalFlow {
    pub market: i64,
    pub code: String,
    pub main_buy: f64,
    pub main_sell: f64,
    pub retail_buy: f64,
    pub retail_sell: f64,
    pub buy5: f64,
    pub sell5: f64,
    pub big5: f64,
    pub mid5: f64,
    pub symbol: String,
}

// ===== std_ext 普通类（非 dataclass，__slots__） =====

#[derive(Debug, Clone, Default, Serialize)]
pub struct CompanyInfoCategory {
    pub name: String,
    pub filename: String,
    pub start: i64,
    pub length: i64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct BlockInfo {
    pub size: i64,
    pub md5: String,
    pub filename: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct FileMeta {
    pub offset: i64,
    pub size: i64,
    pub flag: i64,
    pub md5: String,
}

// ===== EX 通道记录 =====

#[derive(Debug, Clone, Default, Serialize)]
pub struct ExMarketInfo {
    pub market: i64,
    pub category: i64,
    pub name: String,
    pub short_name: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct ExBar {
    pub year: i64,
    pub month: i64,
    pub day: i64,
    pub hour: i64,
    pub minute: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub amount: f64,
    pub trade: i64,
    pub position: i64,
    pub settle: Option<f64>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct ExQuote {
    pub market: i64,
    pub code: String,
    pub pre_close: f64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub price: f64,
    pub zongliang: i64,
    pub xianliang: i64,
    pub bid: Vec<(f64, f64)>,
    pub ask: Vec<(f64, f64)>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct ExInstrument {
    pub category: i64,
    pub market: i64,
    pub code: String,
    pub name: String,
    pub desc: String,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct ExTick {
    pub minutes: i64,
    pub price: f64,
    pub vol: i64,
    pub zengcang: i64,
    pub direction: i64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct ExTickChart {
    pub minutes: i64,
    pub price: f64,
    pub avg: f64,
    pub vol: i64,
    pub momentum: f64,
}

/// bytes 结果的 JSON 表示（与 Python `to_jsonable` 的 `{"__bytes__": hex}` 对齐）。
pub fn bytes_to_json(data: &[u8]) -> serde_json::Value {
    serde_json::json!({ "__bytes__": hex_encode(data) })
}

fn hex_encode(data: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(data.len() * 2);
    for b in data {
        s.push(HEX[(b >> 4) as usize] as char);
        s.push(HEX[(b & 0xF) as usize] as char);
    }
    s
}
