"""字段字典：覆盖黄金样本全字段 + Rust parquet metadata 同源。

字段字典是 1.0「更准」承诺的机器可读载体：Python 与 Rust 共用同一份 JSON
（Rust 侧 ``include_str!`` 编译期嵌入），本测试保证不出现双写漂移。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pytdxdata import fields

ROOT = Path(__file__).resolve().parent.parent


def test_dictionary_covers_all_golden_fields():
    defined = set(fields.load()["fields"])
    golden: set[str] = set()
    for path in sorted((ROOT / "tests" / "golden").glob("*.expected.json")):
        data = json.loads(path.read_text(encoding="utf-8"))

        def walk(obj: object) -> None:
            if isinstance(obj, dict):
                for key, value in obj.items():
                    golden.add(key)
                    walk(value)
            elif isinstance(obj, list):
                for value in obj:
                    walk(value)

        walk(data)
    assert golden <= defined, f"字典缺字段: {sorted(golden - defined)}"
    assert len(defined) >= 140


def test_every_field_has_unit_scale_semantics():
    for name, info in fields.load()["fields"].items():
        for key in ("unit", "scale", "semantics", "verifiable_by"):
            assert key in info, (name, key)
        assert isinstance(info["verifiable_by"], list)
        assert info["unit"] and info["semantics"]


def test_semantic_traps_recorded():
    ids = {c["id"] for c in fields.conventions()}
    for must in ("convertible_bond_scale", "index_tick_semantics", "kline_bar_end",
                 "trading_date_cross_day", "server_time_encoding", "pre_close_check",
                 "ex_bar_slot", "finance_units"):
        assert must in ids
    assert fields.field_info("trade_count")["unit"].startswith("count")


def test_unverifiable_fields_explicit():
    """五档/逐笔/板块领域必须显式 verifiable_by=[]，不能假装核过。"""
    for name in ("bid", "ask", "position", "settle", "server_time", "trade_count"):
        assert fields.field_info(name)["verifiable_by"] == []
    matrix = fields.reconciliation_matrix()
    assert any("不可核对" in row["strength"] for row in matrix)


def test_parquet_metadata_shares_contract():
    md = fields.parquet_metadata("GetSecurityBarsCmd")
    assert md["price"]["unit"] == "CNY"
    assert "周期结束" in md["close"]["semantics"]
    md_quotes = fields.parquet_metadata("GetSecurityQuotesCmd")
    assert "周期结束" not in md_quotes["close"]["semantics"]


def test_rust_dictionary_is_same_source():
    """Rust 侧必须 include_str! 同一份 JSON（防双写）。"""
    rust = (ROOT / "rust" / "tdx-format" / "src" / "json.rs").read_text(encoding="utf-8")
    assert 'include_str!("../../../src/pytdxdata/fields/dictionary.json")' in rust
    assert "pub fn field_dictionary(" in rust
