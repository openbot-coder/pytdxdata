//! 缓存键：与 Python `cache/key.py` 完全同形，便于迁移与交叉验证。

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct CacheKey {
    /// kline | quote | transaction | list | minute | xdxr | finance
    pub category: String,
    pub market: Option<i64>,
    pub code: Option<String>,
    pub period: Option<String>,
    pub start: Option<i64>,
    pub count: Option<i64>,
    /// adjust / date / 股票集哈希 等规范化参数
    pub extra: String,
}

impl CacheKey {
    pub fn new(category: impl Into<String>) -> Self {
        Self {
            category: category.into(),
            market: None,
            code: None,
            period: None,
            start: None,
            count: None,
            extra: String::new(),
        }
    }

    pub fn to_str(&self) -> String {
        let opt = |v: Option<i64>| match v {
            Some(x) => x.to_string(),
            None => String::new(),
        };
        format!(
            "{}|{}|{}|{}|{}|{}|{}",
            self.category,
            opt(self.market),
            self.code.as_deref().unwrap_or(""),
            self.period.as_deref().unwrap_or(""),
            opt(self.start),
            opt(self.count),
            self.extra
        )
    }

    pub fn from_str(s: &str) -> Self {
        let mut parts: Vec<&str> = s.split('|').collect();
        while parts.len() < 7 {
            parts.push("");
        }
        let parse = |v: &str| v.parse::<i64>().ok();
        Self {
            category: parts[0].to_string(),
            market: parse(parts[1]),
            code: if parts[2].is_empty() {
                None
            } else {
                Some(parts[2].to_string())
            },
            period: if parts[3].is_empty() {
                None
            } else {
                Some(parts[3].to_string())
            },
            start: parse(parts[4]),
            count: parse(parts[5]),
            extra: parts[6].to_string(),
        }
    }

    /// 报价键：股票集排序后拼接，顺序无关可命中；tag 区分取数口径。
    pub fn quote_key(stocks: &[(u8, String)], tag: &str) -> Self {
        let mut norm: Vec<String> = stocks
            .iter()
            .map(|(m, c)| format!("{m}:{c}"))
            .collect();
        norm.sort();
        let list = norm.join(",");
        Self {
            category: "quote".to_string(),
            extra: if tag.is_empty() {
                list
            } else {
                format!("{tag}#{list}")
            },
            ..Self::new("quote")
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn matches_python_key_format() {
        let mut k = CacheKey::new("kline");
        k.market = Some(1);
        k.code = Some("600000".into());
        k.period = Some("MIN_1".into());
        k.start = Some(0);
        k.count = Some(240);
        k.extra = "QFQ".into();
        assert_eq!(k.to_str(), "kline|1|600000|MIN_1|0|240|QFQ");
        assert_eq!(CacheKey::from_str(&k.to_str()), k);
        // Python 侧 `CacheKey().to_str()` 同形：空字段保留分隔符。
        assert_eq!(CacheKey::new("list").to_str(), "list||||||");
    }

    #[test]
    fn quote_key_order_independent() {
        let a = [(1u8, "600000".to_string()), (0, "000001".to_string())];
        let b = [(0u8, "000001".to_string()), (1, "600000".to_string())];
        let ka = CacheKey::quote_key(&a, "mac");
        let kb = CacheKey::quote_key(&b, "mac");
        assert_eq!(ka, kb);
        assert_eq!(ka.to_str(), "quote||||||mac#0:000001,1:600000");
        assert_ne!(ka, CacheKey::quote_key(&a, "std"));
    }
}
