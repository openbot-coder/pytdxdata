//! 通用 parquet/Arrow 输出：M1 replay 的 JSON 记录 → Arrow RecordBatch → parquet。
//!
//! 41 个 Cmd 共用同一条路径，字段单位/标度/语义写进 schema metadata（schema 版本化）。

use std::collections::{BTreeMap, HashMap};
use std::fs::File;
use std::path::Path;
use std::sync::Arc;

use anyhow::{Context, Result};
use arrow::array::{ArrayRef, BooleanArray, Float64Array, Int64Array, StringArray};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use parquet::arrow::ArrowWriter;
use parquet::basic::Compression;
use parquet::file::properties::WriterProperties;
use serde_json::Value;

/// parquet schema 版本。变更字段布局时必须 bump（下游按此判断兼容）。
pub const SCHEMA_VERSION: &str = "1.0.0";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ScalarKind {
    Null,
    Int,
    Float,
    Bool,
    Str,
}

impl ScalarKind {
    fn widen(self, other: Self) -> Self {
        match (self, other) {
            (Self::Null, x) | (x, Self::Null) => x,
            (Self::Int, Self::Int) => Self::Int,
            (Self::Bool, Self::Bool) => Self::Bool,
            (Self::Str, _) | (_, Self::Str) => Self::Str, // 混合类型退化为字符串，绝不丢行
            _ => Self::Float,
        }
    }

    fn data_type(self) -> DataType {
        match self {
            Self::Bool => DataType::Boolean,
            Self::Int => DataType::Int64,
            Self::Float => DataType::Float64,
            Self::Str | Self::Null => DataType::Utf8,
        }
    }
}

type Flat = BTreeMap<String, Value>;

/// 嵌套对象/数组展开成 `a_b_0_c` 形式的扁平列；标量数组（字节等）保持为 JSON 字符串列。
fn flatten(value: &Value, prefix: &str, out: &mut Flat) {
    match value {
        Value::Object(map) => {
            for (k, v) in map {
                let p = if prefix.is_empty() {
                    k.clone()
                } else {
                    format!("{prefix}_{k}")
                };
                flatten(v, &p, out);
            }
        }
        // 数组的数组（如 bid=[[价,量],…]）必须逐元素逐槽展开成 bid_0_0 / bid_0_1。
        Value::Array(arr)
            if !arr.is_empty()
                && arr.iter().all(|v| {
                    v.as_array().is_some_and(|inner| {
                        !inner.is_empty()
                            && inner
                                .iter()
                                .all(|x| !matches!(x, Value::Array(_) | Value::Object(_)))
                    })
                }) =>
        {
            for (i, inner) in arr.iter().enumerate() {
                for (j, v) in inner.as_array().unwrap().iter().enumerate() {
                    flatten(v, &format!("{prefix}_{i}_{j}"), out);
                }
            }
        }
        Value::Array(arr)
            if !arr.is_empty()
                && arr
                    .iter()
                    .all(|v| matches!(v, Value::Array(_) | Value::Object(_))) =>
        {
            for (i, v) in arr.iter().enumerate() {
                flatten(v, &format!("{prefix}_{i}"), out);
            }
        }
        Value::Null => {
            out.insert(prefix.to_string(), Value::Null);
        }
        scalar => {
            out.insert(
                prefix.to_string(),
                if scalar.is_string() {
                    scalar.clone()
                } else {
                    Value::String(scalar.to_string())
                },
            );
        }
    }
}

fn flat_rows(rows: &[Value]) -> Vec<Flat> {
    let mut out = Vec::with_capacity(rows.len());
    for row in rows {
        let mut flat = Flat::new();
        flatten(row, "", &mut flat);
        out.push(flat);
    }
    out
}

fn kind_of(v: &Value) -> ScalarKind {
    match v {
        Value::Null => ScalarKind::Null,
        Value::Bool(_) => ScalarKind::Bool,
        Value::String(_) => ScalarKind::Str,
        Value::Number(n) if n.is_i64() || n.is_u64() => ScalarKind::Int,
        Value::Number(_) => ScalarKind::Float,
        _ => ScalarKind::Str,
    }
}

/// 已知字段的语义字典：{unit, scale, semantics}。未列出的字段 unit="unknown"。
/// M3 的字段字典会扩展成独立 JSON 文件；这里先把已验证的坑固化进 metadata。
/// parquet schema metadata 的字段字典：直接读 Python 侧权威 JSON（编译期嵌入），
/// 两侧共用一份真源，杜绝「Python 写了 unit、Rust 忘了改」的漂移。
pub fn field_dictionary(cmd: &str) -> HashMap<String, serde_json::Value> {
    const DICT: &str = include_str!("../../../src/pytdxdata/fields/dictionary.json");
    let raw: serde_json::Value =
        serde_json::from_str(DICT).expect("字段字典 dictionary.json 解析失败");
    let mut m = HashMap::new();
    if let Some(fields) = raw.get("fields").and_then(|v| v.as_object()) {
        for (name, info) in fields {
            let entry = serde_json::json!({
                "unit": info.get("unit").cloned().unwrap_or(serde_json::Value::Null),
                "scale": info.get("scale").cloned().unwrap_or(serde_json::Value::Null),
                "semantics": info.get("semantics").cloned().unwrap_or(serde_json::Value::Null),
            });
            m.insert(name.clone(), entry);
        }
    }
    // K线命令补「时间戳=周期结束时刻」提示，与 Python parquet_metadata() 同口径。
    if cmd.contains("Kline") || cmd.contains("Bars") {
        m.insert(
            "close".to_string(),
            serde_json::json!({
                "unit": "CNY",
                "scale": "decimal_point",
                "semantics": "收盘；K线时间戳是周期结束时刻",
            }),
        );
    }
    m
}

fn schema_for(cmd: &str, names: &[String], kinds: &[ScalarKind], nullable: &[bool]) -> Schema {
    let mut fields = Vec::with_capacity(names.len());
    for ((name, kind), null) in names.iter().zip(kinds).zip(nullable) {
        fields.push(Field::new(name.clone(), kind.data_type(), !null));
    }
    let mut meta = HashMap::new();
    meta.insert("tdx.schema.version".to_string(), SCHEMA_VERSION.to_string());
    meta.insert("tdx.cmd".to_string(), cmd.to_string());
    meta.insert(
        "tdx.fields".to_string(),
        serde_json::to_string(&field_dictionary(cmd)).unwrap_or_default(),
    );
    meta.insert(
        "tdx.flatten".to_string(),
        "嵌套对象/数组展开为 a_b_0_c；标量数组保留 JSON 文本".to_string(),
    );
    Schema::new_with_metadata(fields, meta)
}

fn column(name: &str, kind: ScalarKind, rows: &[Flat]) -> ArrayRef {
    match kind {
        ScalarKind::Bool => Arc::new(
            rows.iter()
                .map(|r| r.get(name).and_then(|v| v.as_bool()))
                .collect::<BooleanArray>(),
        ),
        ScalarKind::Int => Arc::new(
            rows.iter()
                .map(|r| {
                    r.get(name).and_then(|v| match v {
                        Value::Number(n) => n.as_i64().or_else(|| n.as_u64().map(|x| x as i64)),
                        Value::String(s) => s.parse::<i64>().ok(),
                        _ => None,
                    })
                })
                .collect::<Int64Array>(),
        ),
        ScalarKind::Float => Arc::new(
            rows.iter()
                .map(|r| {
                    r.get(name).and_then(|v| match v {
                        Value::Number(n) => n.as_f64(),
                        Value::String(s) => s.parse::<f64>().ok(),
                        _ => None,
                    })
                })
                .collect::<Float64Array>(),
        ),
        ScalarKind::Str | ScalarKind::Null => Arc::new(
            rows.iter()
                .map(|r| {
                    r.get(name).map(|v| match v {
                        Value::String(s) => s.clone(),
                        other => other.to_string(),
                    })
                })
                .collect::<StringArray>(),
        ),
    }
}

/// JSON 记录 → Arrow RecordBatch（零第三方 Python 依赖的交换格式）。
pub fn json_to_arrow(cmd: &str, rows: &[Value]) -> Result<RecordBatch> {
    let flat = flat_rows(rows);
    let mut names: Vec<String> = Vec::new();
    for r in &flat {
        for k in r.keys() {
            if !names.contains(k) {
                names.push(k.clone());
            }
        }
    }
    names.sort();
    let mut kinds = vec![ScalarKind::Null; names.len()];
    let mut nullable = vec![false; names.len()];
    for r in &flat {
        for (i, name) in names.iter().enumerate() {
            match r.get(name) {
                None | Some(Value::Null) => nullable[i] = true,
                Some(v) => kinds[i] = kinds[i].widen(kind_of(v)),
            }
        }
    }
    let cols: Vec<ArrayRef> = names
        .iter()
        .zip(kinds.iter().copied())
        .map(|(name, kind)| column(name, kind, &flat))
        .collect();
    let schema = Arc::new(schema_for(cmd, &names, &kinds, &nullable));
    Ok(RecordBatch::try_new(schema, cols)?)
}

/// 写 parquet，返回行数。metadata 带 schema 版本与字段字典。
pub fn json_to_parquet(cmd: &str, rows: &[Value], path: &Path) -> Result<usize> {
    // 报价是主吞吐路径：走 M0 类型化 Arrow 列（54,963 行 ~110ms），
    // 通用 JSON 展开路径留给其余 40 个 Cmd。
    if cmd == "GetSecurityQuotesCmd" {
        if let Ok(typed) = tdx_proto::quote_rows_from_json(&Value::Array(rows.to_vec())) {
            return crate::write_parquet(&typed, path);
        }
    }
    let batch = json_to_arrow(cmd, rows)?;
    let file = File::create(path).with_context(|| format!("创建 {:?} 失败", path))?;
    let props = WriterProperties::builder()
        .set_compression(Compression::SNAPPY)
        .build();
    let mut writer = ArrowWriter::try_new(file, batch.schema(), Some(props))?;
    writer.write(&batch)?;
    writer.close()?;
    Ok(rows.len())
}

#[cfg(test)]
mod tests {
    use super::*;
    use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
    use serde_json::json;

    fn golden(name: &str) -> Vec<u8> {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/golden")
            .join(name);
        std::fs::read(path).unwrap()
    }

    #[test]
    fn flatten_and_infer_types() {
        let rows = vec![
            json!({"market": 1, "price": 10.5, "bid": [[10.0, 100], [9.9, 200]], "server_time": ""}),
            json!({"market": 0, "price": 11.5, "bid": [[11.0, 300], [10.9, 400]], "server_time": null}),
        ];
        let batch = json_to_arrow("GetSecurityQuotesCmd", &rows).unwrap();
        let s = batch.schema();
        assert_eq!(
            s.metadata().get("tdx.schema.version").unwrap(),
            SCHEMA_VERSION
        );
        let names: Vec<&str> = s.fields().iter().map(|f| f.name().as_str()).collect();
        assert!(names.contains(&"bid_0_0"));
        assert!(names.contains(&"price"));
        assert_eq!(batch.num_rows(), 2);
    }

    #[test]
    fn golden_quotes_roundtrip_parquet() {
        let body = golden("std_quotes.bin");
        let rows = tdx_proto::replay_parse(
            "GetSecurityQuotesCmd",
            &json!({"stocks": [[1, "600000"]]}),
            &body,
        )
        .unwrap();
        let path = std::env::temp_dir().join(format!("tdx-format-{}.parquet", std::process::id()));
        let n = json_to_parquet("GetSecurityQuotesCmd", rows.as_array().unwrap(), &path).unwrap();
        let file = File::open(&path).unwrap();
        let builder = ParquetRecordBatchReaderBuilder::try_new(file).unwrap();
        let schema = builder.schema().clone(); // RecordBatch::schema() 不保留文件级 metadata
        assert_eq!(
            schema.metadata().get("tdx.schema.version").unwrap(),
            SCHEMA_VERSION
        );
        let meta: serde_json::Value =
            serde_json::from_str(schema.metadata().get("tdx.fields").unwrap()).unwrap();
        assert!(meta.get("price").is_some());
        let reader = builder.build().unwrap();
        let mut total = 0;
        for batch in reader {
            total += batch.unwrap().num_rows();
        }
        assert_eq!(total, n);
        let _ = std::fs::remove_file(path);
    }
}
