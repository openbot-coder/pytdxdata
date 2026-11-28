"""Rust ``_core`` 绑定层测试。

源码安装 / 未编译扩展时 ``HAS_NATIVE=False``：fallback 行为必须仍然可用；
官方 wheel 上 native 组用 M1 黄金样本验证编解码、请求帧与 parquet 写出。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pytdxdata import _native

GOLDEN = ROOT / "tests" / "golden"
MANIFEST = json.loads((GOLDEN / "manifest.json").read_text(encoding="utf-8"))
SAMPLES = {s["name"]: s for s in MANIFEST["samples"]}


def _sample(name: str) -> tuple[dict, bytes, dict]:
    entry = SAMPLES[name]
    body = (GOLDEN / f"{name}.bin").read_bytes()
    expected = json.loads((GOLDEN / f"{name}.expected.json").read_text(encoding="utf-8"))
    return entry, body, expected


def test_field_dictionary_available_without_native():
    d = _native.field_dictionary()
    assert len(d["fields"]) >= 142
    assert d["fields"]["close"]["semantics"]


def test_build_info_is_string():
    assert isinstance(_native.build_info(), str)
    assert isinstance(_native.parquet_schema_version(), str)


def test_require_native_raises_when_unavailable():
    if _native.HAS_NATIVE:
        assert _native.require_native() is not None
    else:
        with pytest.raises(_native.NativeUnavailable, match="maturin"):
            _native.require_native()


@pytest.mark.skipif(not _native.HAS_NATIVE, reason="源码安装未编译 _core 扩展")
def test_native_field_dictionary_matches_source():
    native = _native.require_native()
    assert json.loads(native.field_dictionary()) == _native.field_dictionary()


@pytest.mark.skipif(not _native.HAS_NATIVE, reason="源码安装未编译 _core 扩展")
def test_native_parse_quotes_matches_golden():
    entry, body, expected = _sample("std_quotes")
    native = _native.require_native()
    got = json.loads(native.replay_parse(entry["cmd"], json.dumps(entry["args"]), body))
    assert got == expected


@pytest.mark.skipif(not _native.HAS_NATIVE, reason="源码安装未编译 _core 扩展")
def test_native_build_request_matches_golden():
    entry, _, _ = _sample("std_quotes")
    want = (GOLDEN / "std_quotes.req").read_bytes()
    native = _native.require_native()
    got = bytes(native.replay_build(entry["cmd"], json.dumps(entry["args"]), entry["channel"]))
    assert got == want


@pytest.mark.skipif(not _native.HAS_NATIVE, reason="源码安装未编译 _core 扩展")
def test_native_quotes_helpers():
    native = _native.require_native()
    req = bytes(native.build_quotes_request([(1, "600000")]))
    assert req[:2] == b"\x0c\x01"
    # 请求帧不带 4B 头；body 长度 = 22 + 7 = 29
    assert len(req) == 29


@pytest.mark.skipif(not _native.HAS_NATIVE, reason="源码安装未编译 _core 扩展")
def test_native_to_parquet(tmp_path):
    _, _, rows = _sample("std_quotes")
    native = _native.require_native()
    path = tmp_path / "quotes.parquet"
    n = native.to_parquet("GetSecurityQuotesCmd", json.dumps(rows), str(path))
    assert n == len(rows)
    assert path.read_bytes()[:4] == b"PAR1"


@pytest.mark.skipif(not _native.HAS_NATIVE, reason="源码安装未编译 _core 扩展")
async def test_tdxdata_to_parquet_quotes_uses_native(tmp_path, monkeypatch):
    """报价落盘必须走 Rust 路径：本机不装 pyarrow 也能写。"""
    from pytdxdata import TdxData
    from pytdxdata.models import SecurityQuote

    calls: list[str] = []
    real = _native.to_parquet

    def spy(data, path, *, cmd):
        calls.append(cmd)
        return real(data, path, cmd=cmd)

    monkeypatch.setattr(_native, "to_parquet", spy)

    quote = SecurityQuote(
        market=1, code="600000", price=10.0, pre_close=9.9, open=9.95,
        high=10.1, low=9.9, vol=100.0, amount=1000.0, s_vol=40.0, b_vol=60.0,
        bid=[(9.99, 10.0)] * 5, ask=[(10.01, 20.0)] * 5,
        server_time="11:30:00.00", decimal_point=2,
    )
    path = await TdxData().to_parquet([quote], tmp_path / "quotes.parquet")

    assert calls == ["GetSecurityQuotesCmd"]
    assert path.exists() and path.read_bytes()[:4] == b"PAR1"
