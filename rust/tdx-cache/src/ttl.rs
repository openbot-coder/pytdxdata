//! TTL 分级策略：与 Python `cache/ttl.py` 逐条对齐（上海时区 UTC+8）。

use std::time::{SystemTime, UNIX_EPOCH};

const MINUTE_PERIODS: [&str; 5] = ["MIN_1", "MIN_5", "MIN_15", "MIN_30", "MIN_60"];

fn shanghai_now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
        .saturating_add(8 * 3600)
}

fn shanghai_today_ymd() -> i64 {
    let local = shanghai_now();
    let days = (local / 86_400) as i64;
    // Unix epoch (1970-01-01) 起算的 civil date，算法与 Howard Hinnant 相同。
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = mp + if mp < 10 { 3 } else { -9 };
    let y = if m <= 2 { y + 1 } else { y };
    y * 10_000 + m * 100 + d
}

/// 距次日 00:30（上海时区）秒数，12h 兜底。
fn until_next_midnight() -> f64 {
    let local = shanghai_now();
    let next = (local / 86_400 + 1) * 86_400 + 30 * 60;
    next.saturating_sub(local).min(12 * 3600) as f64
}

/// 0=不过期；负数=立即失效。
pub fn ttl_for(category: &str, period: Option<&str>, adjust: Option<&str>, date: Option<i64>) -> f64 {
    match category {
        "quote" => 5.0,
        "kline" => {
            if period.is_some_and(|p| MINUTE_PERIODS.contains(&p)) {
                60.0
            } else if matches!(adjust, Some("QFQ" | "HFQ")) {
                86_400.0
            } else {
                until_next_midnight()
            }
        }
        "transaction" => {
            if date.is_none() || date == Some(shanghai_today_ymd()) {
                60.0
            } else {
                0.0
            }
        }
        "minute" => 60.0,
        "list" | "count" | "xdxr" | "finance" => 86_400.0,
        // ---- 聚合接口（1.0.0 M5；与 Python cache/ttl.py 逐条同步） ----
        "file" => 86_400.0, // block/industry/financial 文件下载，1 天
        "board_members" | "index_members" => 5.0, // 成员列表=分页报价
        "f10" => 86_400.0,                        // F10 公司资料，静态，1 天
        // server_info 含「当日/上一交易日」，跨日必须失效——不能进 1 天组。
        "boards" | "auction" | "flow" | "board_of" | "unusual" | "server_info" => 60.0,
        _ => 60.0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tier_values_match_python() {
        assert_eq!(ttl_for("quote", None, None, None), 5.0);
        assert_eq!(ttl_for("kline", Some("MIN_1"), None, None), 60.0);
        assert_eq!(ttl_for("kline", Some("DAY"), Some("QFQ"), None), 86_400.0);
        assert_eq!(ttl_for("minute", None, None, None), 60.0);
        assert_eq!(ttl_for("list", None, None, None), 86_400.0);
        assert_eq!(ttl_for("other", None, None, None), 60.0);
        let t = ttl_for("kline", Some("DAY"), None, None);
        assert!((0.0..=43200.0).contains(&t));
        assert_eq!(ttl_for("transaction", None, None, Some(20200101)), 0.0);
        assert_eq!(
            ttl_for("transaction", None, None, Some(shanghai_today_ymd())),
            60.0
        );
    }

    #[test]
    fn shanghai_date_is_plausible() {
        let ymd = shanghai_today_ymd();
        assert!((2020_01_01..=2100_12_31).contains(&ymd), "ymd={ymd}");
    }

    /// 聚合接口类目 TTL：与 Python `cache/ttl.py` 逐条对齐（交叉断言表）。
    #[test]
    fn aggregation_categories_match_python() {
        let cases: &[(&str, f64)] = &[
            ("file", 86_400.0),
            ("board_members", 5.0),
            ("index_members", 5.0),
            ("f10", 86_400.0),
            ("server_info", 60.0), // 含「当日/上一交易日」，跨日必须失效
            ("boards", 60.0),
            ("auction", 60.0),
            ("flow", 60.0),
            ("board_of", 60.0),
            ("unusual", 60.0),
        ];
        for (cat, want) in cases {
            assert_eq!(
                ttl_for(cat, None, None, None),
                *want,
                "TTL 分级与 Python 不一致: {cat}"
            );
        }
    }
}
