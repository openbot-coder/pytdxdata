//! 报价记录 → Arrow RecordBatch → parquet。
//!
//! 量纲写进 schema metadata（1.0 的「更准」承诺的载体）。
//! M2 新增 `json` 模块：41 Cmd 的 replay JSON → parquet 通用路径。

pub mod json;

pub use json::{field_dictionary, json_to_arrow, json_to_parquet, SCHEMA_VERSION};

use std::collections::HashMap;
use std::fs::File;
use std::path::Path;
use std::sync::Arc;

use anyhow::Result;
use arrow::array::{ArrayRef, Float64Array, StringArray, UInt16Array, UInt8Array};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use parquet::arrow::ArrowWriter;
use parquet::basic::Compression;
use parquet::file::properties::WriterProperties;
use tdx_proto::QuoteRow;

pub fn schema() -> Schema {
    let mut fields: Vec<Field> = vec![
        Field::new("market", DataType::UInt8, false),
        Field::new("code", DataType::Utf8, false),
        Field::new("price", DataType::Float64, false),
        Field::new("pre_close", DataType::Float64, false),
        Field::new("open", DataType::Float64, false),
        Field::new("high", DataType::Float64, false),
        Field::new("low", DataType::Float64, false),
        Field::new("vol", DataType::Float64, false),
        Field::new("amount", DataType::Float64, false),
        Field::new("cur_vol", DataType::Float64, false),
        Field::new("s_vol", DataType::Float64, false),
        Field::new("b_vol", DataType::Float64, false),
        Field::new("open_amount", DataType::Float64, false),
        Field::new("rise_speed", DataType::Float64, false),
        Field::new("trading_status", DataType::UInt16, false),
        Field::new("decimal_point", DataType::UInt8, false),
        Field::new("server_time", DataType::Utf8, false),
    ];
    for side in ["bid", "ask"] {
        for i in 1..=5 {
            fields.push(Field::new(
                format!("{side}{i}_price"),
                DataType::Float64,
                false,
            ));
            fields.push(Field::new(
                format!("{side}{i}_vol"),
                DataType::Float64,
                false,
            ));
        }
    }
    let mut meta = HashMap::new();
    meta.insert("tdx.schema".to_string(), "security_quote/v1".to_string());
    meta.insert("tdx.schema.version".to_string(), SCHEMA_VERSION.to_string());
    meta.insert(
        "tdx.fields".to_string(),
        serde_json::to_string(&json::field_dictionary("GetSecurityQuotesCmd")).unwrap_or_default(),
    );
    meta.insert(
        "tdx.price".to_string(),
        "已按 decimal_point 还原；单位：元".to_string(),
    );
    meta.insert(
        "tdx.amount".to_string(),
        "成交额，单位：元（4B 自定义浮点解码）".to_string(),
    );
    meta.insert(
        "tdx.vol".to_string(),
        "成交量，单位随品种（股票=手，可转债=手×10张）".to_string(),
    );
    meta.insert(
        "tdx.server_time".to_string(),
        "HH:MM:SS.fff（小数位随价格精度）；指数为 NULL".to_string(),
    );
    Schema::new_with_metadata(fields, meta)
}

pub fn to_record_batch(rows: &[QuoteRow]) -> Result<RecordBatch> {
    let mut cols: Vec<ArrayRef> = vec![
        Arc::new(rows.iter().map(|r| Some(r.market)).collect::<UInt8Array>()),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.code.clone()))
                .collect::<StringArray>(),
        ),
        Arc::new(rows.iter().map(|r| Some(r.price)).collect::<Float64Array>()),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.pre_close))
                .collect::<Float64Array>(),
        ),
        Arc::new(rows.iter().map(|r| Some(r.open)).collect::<Float64Array>()),
        Arc::new(rows.iter().map(|r| Some(r.high)).collect::<Float64Array>()),
        Arc::new(rows.iter().map(|r| Some(r.low)).collect::<Float64Array>()),
        Arc::new(rows.iter().map(|r| Some(r.vol)).collect::<Float64Array>()),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.amount))
                .collect::<Float64Array>(),
        ),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.cur_vol))
                .collect::<Float64Array>(),
        ),
        Arc::new(rows.iter().map(|r| Some(r.s_vol)).collect::<Float64Array>()),
        Arc::new(rows.iter().map(|r| Some(r.b_vol)).collect::<Float64Array>()),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.open_amount))
                .collect::<Float64Array>(),
        ),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.rise_speed))
                .collect::<Float64Array>(),
        ),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.trading_status))
                .collect::<UInt16Array>(),
        ),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.decimal_point))
                .collect::<UInt8Array>(),
        ),
        Arc::new(
            rows.iter()
                .map(|r| Some(r.server_time.clone()))
                .collect::<StringArray>(),
        ),
    ];
    for (prices, vols) in [
        (
            &rows.iter().map(|r| r.bid_price).collect::<Vec<_>>(),
            &rows.iter().map(|r| r.bid_vol).collect::<Vec<_>>(),
        ),
        (
            &rows.iter().map(|r| r.ask_price).collect::<Vec<_>>(),
            &rows.iter().map(|r| r.ask_vol).collect::<Vec<_>>(),
        ),
    ] {
        for i in 0..5 {
            cols.push(Arc::new(
                prices.iter().map(|p| Some(p[i])).collect::<Float64Array>(),
            ));
            cols.push(Arc::new(
                vols.iter().map(|v| Some(v[i])).collect::<Float64Array>(),
            ));
        }
    }
    Ok(RecordBatch::try_new(Arc::new(schema()), cols)?)
}

/// 写 parquet，返回行数。
pub fn write_parquet(rows: &[QuoteRow], path: &Path) -> Result<usize> {
    let batch = to_record_batch(rows)?;
    let file = File::create(path)?;
    let props = WriterProperties::builder()
        .set_compression(Compression::SNAPPY)
        .build();
    let mut writer = ArrowWriter::try_new(file, batch.schema(), Some(props))?;
    writer.write(&batch)?;
    writer.close()?;
    Ok(rows.len())
}
