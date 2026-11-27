//! 黄金样本回放调度：按命令名 + args JSON 解析/构造请求，输出与 Python
//! `to_jsonable` 同形态的 JSON。tests/golden.rs 与 tdxd-bench 共用。

use crate::types::bytes_to_json;
use serde_json::Value;

fn a_i64(args: &Value, k: &str) -> Result<i64, String> {
    args.get(k)
        .and_then(|v| v.as_i64())
        .ok_or_else(|| format!("args 缺少整数字段 {k}"))
}

fn a_u8(args: &Value, k: &str) -> Result<u8, String> {
    Ok(a_i64(args, k)? as u8)
}

fn a_u16(args: &Value, k: &str) -> Result<u16, String> {
    Ok(a_i64(args, k)? as u16)
}

fn a_u32(args: &Value, k: &str) -> Result<u32, String> {
    Ok(a_i64(args, k)? as u32)
}

fn a_str(args: &Value, k: &str) -> Result<String, String> {
    args.get(k)
        .and_then(|v| v.as_str())
        .map(|s| s.to_string())
        .ok_or_else(|| format!("args 缺少字符串字段 {k}"))
}

fn a_stocks_u8(args: &Value, k: &str) -> Result<Vec<(u8, String)>, String> {
    let arr = args
        .get(k)
        .and_then(|v| v.as_array())
        .ok_or_else(|| format!("args 缺少 stocks 字段 {k}"))?;
    arr.iter()
        .map(|p| {
            let p = p.as_array().ok_or("stocks 元素应为 [market, code]")?;
            Ok((
                p[0].as_i64().ok_or("market 应为整数")? as u8,
                p[1].as_str().ok_or("code 应为字符串")?.to_string(),
            ))
        })
        .collect()
}

fn a_stocks_u16(args: &Value, k: &str) -> Result<Vec<(u16, String)>, String> {
    Ok(a_stocks_u8(args, k)?
        .into_iter()
        .map(|(m, c)| (m as u16, c))
        .collect())
}

/// 默认基础字段位（0x00~0x07），与 Python `_MEMBER_BASIC_BITS` / `range(0,8)` 一致。
fn default_bits() -> Vec<usize> {
    (0..8).collect()
}

/// 解析响应 body → JSON 值（形态与 Python expected.json 一致）。
pub fn replay_parse(cmd: &str, args: &Value, body: &[u8]) -> Result<Value, String> {
    let v = match cmd {
        "GetSecurityBarsCmd" => serde_json::to_value(crate::kline::parse_std_bars(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
            a_i64(args, "category")?,
        )?),
        "GetIndexBarsCmd" => serde_json::to_value(crate::kline::parse_index_bars(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
            a_i64(args, "category")?,
        )?),
        "GetSecurityQuotesCmd" => serde_json::to_value(crate::quotes::parse_quotes(body)?),
        "GetTransactionDataCmd" => serde_json::to_value(crate::transaction::parse_std_ticks(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
        )?),
        "GetHistoryTransactionDataCmd" => serde_json::to_value(crate::transaction::parse_hist_ticks(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
        )?),
        "GetHistoryMinuteTimeDataCmd" => {
            serde_json::to_value(crate::minute::parse_minute_body(body, 6)?)
        }
        "GetSecurityCountCmd" => serde_json::to_value(crate::seclist::parse_count(body)?),
        "GetSecurityListCmd" => {
            serde_json::to_value(crate::seclist::parse_list(body, a_i64(args, "market")?)?)
        }
        "GetFinanceInfoCmd" => serde_json::to_value(crate::finance::parse_finance(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
        )?),
        "GetXdxrInfoCmd" => serde_json::to_value(crate::finance::parse_xdxr(body)?),
        "GetCompanyInfoCategoryCmd" => {
            serde_json::to_value(crate::std_ext::parse_f10_category(body)?)
        }
        "GetCompanyInfoContentCmd" => {
            serde_json::to_value(crate::std_ext::parse_f10_content(body)?)
        }
        "GetBlockInfoMetaCmd" => serde_json::to_value(crate::std_ext::parse_block_meta(
            body,
            &a_str(args, "filename")?,
        )?),
        "GetBlockInfoCmd" | "GetReportFileCmd" => {
            Ok(bytes_to_json(&crate::std_ext::parse_file_block(body)?))
        }
        "MacKlineCmd" => serde_json::to_value(crate::kline::parse_mac_kline(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
            a_i64(args, "period")?,
        )?),
        "MacTransactionCmd" => serde_json::to_value(crate::transaction::parse_mac_ticks(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
        )?),
        "MacTickChartCmd" => serde_json::to_value(crate::minute::parse_mac_tickchart(body)?),
        "MacBoardListCmd" => serde_json::to_value(crate::mac_ext::parse_board_list(body)?),
        "MacBoardMembersQuotesCmd" => {
            serde_json::to_value(crate::mac_ext::parse_board_members(body)?)
        }
        "MacBelongBoardCmd" => serde_json::to_value(crate::mac_ext::parse_belong(body)?),
        "MacAuctionCmd" => serde_json::to_value(crate::mac_ext::parse_auction(body)?),
        "MacUnusualCmd" => serde_json::to_value(crate::mac_ext::parse_unusual(body)?),
        "MacSymbolInfoCmd" => serde_json::to_value(crate::mac_ext::parse_symbol_info(
            body,
            a_i64(args, "market")?,
        )?),
        "MacGoodsListCmd" => serde_json::to_value(crate::mac_ext::parse_goods_list(body)?),
        "MacServerInfoCmd" => serde_json::to_value(crate::mac_ext::parse_server_info(body)?),
        "MacKlineOffsetCmd" => {
            let (total, returned) = crate::mac_ext::parse_kline_offset(body)?;
            Ok(serde_json::json!([total, returned]))
        }
        "MacCapitalFlowCmd" => serde_json::to_value(crate::mac_ext::parse_capital_flow(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
        )?),
        "MacSymbolQuotesCmd" => {
            serde_json::to_value(crate::mac_ext::parse_symbol_quotes(body)?)
        }
        "MacFileListCmd" => serde_json::to_value(crate::mac_ext::parse_file_list(body)?),
        "MacFileDownloadCmd" => {
            Ok(bytes_to_json(&crate::mac_ext::parse_file_download(body)?))
        }
        "MacChartSamplingCmd" => {
            serde_json::to_value(crate::mac_ext::parse_chart_sampling(body)?)
        }
        "ExSetupCmd" => serde_json::to_value(crate::ex::parse_setup(body)?),
        "GetMarketsCmd" => serde_json::to_value(crate::ex::parse_markets(body)?),
        "GetExInstrumentBarsCmd" => serde_json::to_value(crate::ex::parse_bars(
            body,
            a_i64(args, "market")?,
            a_i64(args, "category")?,
        )?),
        "GetExInstrumentQuoteCmd" => serde_json::to_value(crate::ex::parse_quote(
            body,
            a_i64(args, "market")?,
            &a_str(args, "code")?,
        )?),
        "GetExInstrumentInfoCmd" => {
            serde_json::to_value(crate::ex::parse_instruments(body)?)
        }
        "GetExInstrumentCountCmd" => {
            serde_json::to_value(crate::ex::parse_instrument_count(body)?)
        }
        "GetExTransactionDataCmd" => serde_json::to_value(crate::ex::parse_ticks_today(body)?),
        "GetExHistoryTransactionDataCmd" => {
            serde_json::to_value(crate::ex::parse_ticks_hist(body)?)
        }
        "SymbolTickChartCmd" => serde_json::to_value(crate::ex::parse_tickchart(body)?),
        other => return Err(format!("未知命令: {other}")),
    };
    v.map_err(|e| format!("序列化失败: {e}"))
}

/// 构造请求帧（channel 含 "ex" 时套用 EX 首字节改写）→ 线上字节。
pub fn replay_build(cmd: &str, args: &Value, channel: &str) -> Result<Vec<u8>, String> {
    let req = match cmd {
        "GetSecurityBarsCmd" | "GetIndexBarsCmd" => crate::kline::build_std_bars_request(
            0x010C,
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u16(args, "category")?,
            a_u16(args, "start")?,
            a_u16(args, "count")?,
        ),
        "GetSecurityQuotesCmd" => {
            crate::quotes::build_quotes_request(&a_stocks_u8(args, "stocks")?)
        }
        "GetTransactionDataCmd" => crate::transaction::build_std_tick_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u16(args, "start")?,
            a_u16(args, "count")?,
        ),
        "GetHistoryTransactionDataCmd" => crate::transaction::build_hist_tick_request(
            a_u32(args, "date")?,
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u16(args, "start")?,
            a_u16(args, "count")?,
        ),
        "GetHistoryMinuteTimeDataCmd" => crate::minute::build_minute_request(
            a_u32(args, "date")?,
            a_u8(args, "market")?,
            &a_str(args, "code")?,
        ),
        "GetSecurityCountCmd" => crate::seclist::build_count_request(a_u16(args, "market")?),
        "GetSecurityListCmd" => crate::seclist::build_list_request(
            a_u16(args, "market")?,
            a_u16(args, "start")?,
        ),
        "GetFinanceInfoCmd" => crate::finance::build_finance_request(
            a_u8(args, "market")?,
            &a_str(args, "code")?,
        ),
        "GetXdxrInfoCmd" => crate::finance::build_xdxr_request(
            a_u8(args, "market")?,
            &a_str(args, "code")?,
        ),
        "GetCompanyInfoCategoryCmd" => crate::std_ext::build_f10_category_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
        ),
        "GetCompanyInfoContentCmd" => crate::std_ext::build_f10_content_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            &a_str(args, "filename")?,
            a_u32(args, "offset")?,
            a_u32(args, "length")?,
        ),
        "GetBlockInfoMetaCmd" => {
            crate::std_ext::build_block_meta_request(&a_str(args, "filename")?)
        }
        "GetBlockInfoCmd" | "GetReportFileCmd" => crate::std_ext::build_file_block_request(
            &a_str(args, "filename")?,
            a_u32(args, "start")?,
            a_u32(args, "length")?,
        ),
        "MacKlineCmd" => crate::kline::build_mac_kline_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_i64(args, "period")?,
            a_i64(args, "adjust")?,
            a_u32(args, "start")?,
            a_u16(args, "count")?,
            a_u16(args, "times")?,
        ),
        "MacTransactionCmd" => crate::transaction::build_mac_tick_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u32(args, "ymd")?,
            a_u32(args, "start")?,
            a_u16(args, "count")?,
        ),
        "MacTickChartCmd" => crate::minute::build_mac_tickchart_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u32(args, "date")?,
        ),
        "MacBoardListCmd" => crate::mac_ext::build_board_list_request(
            a_u16(args, "page_size")?,
            a_u16(args, "board_type")?,
            a_u16(args, "start")?,
        ),
        "MacBoardMembersQuotesCmd" => crate::mac_ext::build_board_members_request(
            a_u32(args, "board_code")?,
            a_u16(args, "sort_type")?,
            a_u32(args, "start")?,
            a_u16(args, "page_size")?,
            &default_bits(),
        ),
        "MacBelongBoardCmd" => crate::mac_ext::build_belong_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
        ),
        "MacAuctionCmd" => crate::mac_ext::build_auction_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u32(args, "start")?,
            a_u32(args, "count")?,
        ),
        "MacUnusualCmd" => crate::mac_ext::build_unusual_request(
            a_u16(args, "market")?,
            a_u16(args, "start")?,
            a_u16(args, "count")?,
        ),
        "MacSymbolInfoCmd" => crate::mac_ext::build_symbol_info_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
        ),
        "MacGoodsListCmd" => crate::mac_ext::build_goods_list_request(
            a_u16(args, "market")?,
            a_u32(args, "start")?,
            a_u32(args, "count")?,
        ),
        "MacServerInfoCmd" => crate::mac_ext::build_server_info_request(),
        "MacKlineOffsetCmd" => crate::mac_ext::build_kline_offset_request(
            a_u32(args, "offset")?,
            a_u32(args, "count")?,
        ),
        "MacCapitalFlowCmd" => crate::mac_ext::build_capital_flow_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
        ),
        "MacSymbolQuotesCmd" => crate::mac_ext::build_symbol_quotes_request(
            &a_stocks_u16(args, "stocks")?,
            &default_bits(),
        ),
        "MacFileListCmd" => crate::mac_ext::build_file_list_request(&a_str(args, "filename")?),
        "MacFileDownloadCmd" => crate::mac_ext::build_file_download_request(
            &a_str(args, "filename")?,
            a_u32(args, "index")?,
            a_u32(args, "offset")?,
            a_u32(args, "size")?,
        ),
        "MacChartSamplingCmd" => crate::mac_ext::build_chart_sampling_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
        ),
        "ExSetupCmd" => crate::ex::build_setup_request(),
        "GetMarketsCmd" => crate::ex::build_markets_request(),
        "GetExInstrumentBarsCmd" => crate::ex::build_bars_request(
            a_u8(args, "market")?,
            &a_str(args, "code")?,
            a_u16(args, "category")?,
            a_u32(args, "start")?,
            a_u16(args, "count")?,
        ),
        "GetExInstrumentQuoteCmd" => {
            crate::ex::build_quote_request(a_u8(args, "market")?, &a_str(args, "code")?)
        }
        "GetExInstrumentInfoCmd" => {
            crate::ex::build_instruments_request(a_u32(args, "start")?, a_u16(args, "count")?)
        }
        "GetExInstrumentCountCmd" => crate::ex::build_instrument_count_request(),
        "GetExTransactionDataCmd" => crate::ex::build_tick_request(
            a_u8(args, "market")?,
            &a_str(args, "code")?,
            a_i64(args, "start")? as i32,
            a_u16(args, "count")?,
        ),
        "GetExHistoryTransactionDataCmd" => crate::ex::build_hist_tick_request(
            a_u32(args, "ymd")?,
            a_u8(args, "market")?,
            &a_str(args, "code")?,
            a_i64(args, "start")? as i32,
            a_u16(args, "count")?,
        ),
        "SymbolTickChartCmd" => crate::ex::build_tickchart_request(
            a_u16(args, "market")?,
            &a_str(args, "code")?,
            a_u32(args, "ymd")?,
        ),
        other => return Err(format!("未知命令: {other}")),
    };
    if channel.starts_with("ex") {
        Ok(crate::frame::ex_rewrite(req))
    } else {
        Ok(req)
    }
}

/// JSON 逐值比对：数值按 f64 宽松相等（int vs float 兼容），其余严格。
pub fn json_eq(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Number(x), Value::Number(y)) => x.as_f64() == y.as_f64(),
        (Value::String(x), Value::String(y)) => x == y,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        (Value::Null, Value::Null) => true,
        (Value::Array(x), Value::Array(y)) => {
            x.len() == y.len() && x.iter().zip(y.iter()).all(|(a, b)| json_eq(a, b))
        }
        (Value::Object(x), Value::Object(y)) => {
            x.len() == y.len()
                && x.iter()
                    .all(|(k, v)| y.get(k).map_or(false, |w| json_eq(v, w)))
        }
        _ => false,
    }
}

/// 差异定位（失败信息用）：返回前 n 条 `path: got != want`。
pub fn json_diff(a: &Value, b: &Value, path: &str, out: &mut Vec<String>, limit: usize) {
    if out.len() >= limit {
        return;
    }
    match (a, b) {
        (Value::Array(x), Value::Array(y)) if x.len() != y.len() => {
            out.push(format!("{path}: 数组长度 {} != {}", x.len(), y.len()));
        }
        (Value::Array(x), Value::Array(y)) => {
            for (i, (a, b)) in x.iter().zip(y.iter()).enumerate() {
                json_diff(a, b, &format!("{path}[{i}]"), out, limit);
            }
        }
        (Value::Object(x), Value::Object(y)) => {
            for (k, v) in x {
                match y.get(k) {
                    Some(w) => json_diff(v, w, &format!("{path}.{k}"), out, limit),
                    None => out.push(format!("{path}.{k}: 多出字段 = {v}")),
                }
            }
            for k in y.keys() {
                if !x.contains_key(k) {
                    out.push(format!("{path}.{k}: 缺失字段"));
                }
            }
        }
        _ => {
            if !json_eq(a, b) {
                out.push(format!("{path}: got {a} != want {b}"));
            }
        }
    }
}
