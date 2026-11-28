//! `_core`：pytdxdata 1.0 的 PyO3 绑定层。
//!
//! 无状态纯函数（协议编解码、parquet 写出、字段字典）+ 有状态缓存
//! `NativeCache`（编排决策下沉 Rust，Python 只提供 fetcher 与 pickle
//! 编解码回调）。扩展缺失时 Python 侧能安全降级到纯 Python 实现。
//!
//! ⚠️ 本模块不是公开 API。`pytdxdata._native` 是唯一允许调用它的地方。

pub mod cache;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use serde_json::Value;
use std::path::Path;

fn err<E: std::fmt::Display>(e: E) -> PyErr {
    PyValueError::new_err(e.to_string())
}

fn parse_args(args_json: &str) -> PyResult<Value> {
    serde_json::from_str(args_json).map_err(err)
}

fn to_json(v: &Value) -> PyResult<String> {
    serde_json::to_string(v).map_err(err)
}

/// 解析通达信响应帧 body → JSON（与 Python `to_jsonable` 同形态）。
/// 41 个 Cmd 由 `cmd` 分派，args 为命令构造参数的 JSON 对象。
#[pyfunction]
fn replay_parse(cmd: &str, args_json: &str, body: &[u8]) -> PyResult<String> {
    let args = parse_args(args_json)?;
    let v = tdx_proto::replay_parse(cmd, &args, body).map_err(err)?;
    to_json(&v)
}

/// 构造请求帧 body（不含 4B 帧头），返回 bytes。
#[pyfunction]
fn replay_build<'py>(
    py: Python<'py>,
    cmd: &str,
    args_json: &str,
    channel: &str,
) -> PyResult<Bound<'py, PyBytes>> {
    let args = parse_args(args_json)?;
    let buf = tdx_proto::replay_build(cmd, &args, channel).map_err(err)?;
    Ok(PyBytes::new(py, &buf))
}

/// 解析 0x053E 报价响应 → JSON 数组（M0 类型化快路径）。
#[pyfunction]
fn parse_quotes(body: &[u8]) -> PyResult<String> {
    // 走 M1 replay 的统一解析路径，输出与 Python expected.json 同形态；
    // 不直接 serde 序列化 QuoteRow（它只是 M0 的内部兼容视图）。
    let args = serde_json::json!({});
    let v = tdx_proto::replay_parse("GetSecurityQuotesCmd", &args, body).map_err(err)?;
    to_json(&v)
}

/// 构造 0x053E 报价请求，返回 bytes。
#[pyfunction]
fn build_quotes_request<'py>(py: Python<'py>, stocks: Vec<(u8, String)>) -> Bound<'py, PyBytes> {
    PyBytes::new(py, &tdx_proto::build_quotes_request(&stocks))
}

/// 41 Cmd 通用 JSON → parquet，返回写入行数。
#[pyfunction]
fn to_parquet(cmd: &str, rows_json: &str, path: &str) -> PyResult<usize> {
    let rows: Vec<Value> = serde_json::from_str(rows_json).map_err(err)?;
    tdx_format::json_to_parquet(cmd, &rows, Path::new(path)).map_err(err)
}

/// 完整字段字典 JSON（Python 与 Rust 的单一真源）。
#[pyfunction]
fn field_dictionary() -> PyResult<String> {
    const DICT: &str = include_str!("../../../src/pytdxdata/fields/dictionary.json");
    Ok(DICT.to_string())
}

/// 指定 Cmd 的字段元数据 JSON。
#[pyfunction]
fn command_fields(cmd: &str) -> PyResult<String> {
    to_json(&serde_json::to_value(tdx_format::field_dictionary(cmd)).map_err(err)?)
}

/// parquet schema 版本（变更列布局时必须 bump）。
#[pyfunction]
fn parquet_schema_version() -> &'static str {
    tdx_format::SCHEMA_VERSION
}

/// 构建信息，用于干净环境验收确认加载的是哪个 wheel。
#[pyfunction]
fn build_info() -> String {
    format!(
        "tdx-core {} / rustc {} / parquet schema {}",
        env!("CARGO_PKG_VERSION"),
        option_env!("RUSTC_VERSION").unwrap_or("unknown"),
        tdx_format::SCHEMA_VERSION
    )
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(replay_parse, m)?)?;
    m.add_function(wrap_pyfunction!(replay_build, m)?)?;
    m.add_function(wrap_pyfunction!(parse_quotes, m)?)?;
    m.add_function(wrap_pyfunction!(build_quotes_request, m)?)?;
    m.add_function(wrap_pyfunction!(to_parquet, m)?)?;
    m.add_function(wrap_pyfunction!(field_dictionary, m)?)?;
    m.add_function(wrap_pyfunction!(command_fields, m)?)?;
    m.add_function(wrap_pyfunction!(parquet_schema_version, m)?)?;
    m.add_function(wrap_pyfunction!(build_info, m)?)?;
    cache::register(m)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
