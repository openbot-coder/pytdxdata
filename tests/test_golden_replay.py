"""黄金样本离线回放（Python 侧）：41 个 Cmd 用 tests/golden/*.bin 复现解析基线。

与 rust/tdx-proto/tests/golden.rs 共享同一批样本和 expected.json：
Rust 和 Python 都逐字段匹配同一基线 ⇒ 两套实现交叉一致。
样本由 scripts/spike/golden.py 录制，CI 不依赖网络。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts" / "spike"))

GOLDEN = ROOT / "tests" / "golden"

from golden import instantiate, to_jsonable  # noqa: E402
from pytdxdata.protocol.commands.quotes import clear_decimal_map  # noqa: E402


def _manifest():
    if not (GOLDEN / "manifest.json").exists():
        pytest.skip("缺少 tests/golden/manifest.json（先跑 scripts/spike/golden.py record/expected）")
    return json.loads((GOLDEN / "manifest.json").read_text(encoding="utf-8"))


def _ok_samples():
    return [s for s in _manifest()["samples"] if s.get("ok")]


def _ids(samples):
    return [s["name"] for s in samples]


@pytest.fixture(autouse=True)
def _static_decimals():
    """确定性：清空权威小数位表，走纯静态规则（与 Rust 同口径）。"""
    clear_decimal_map()
    yield
    clear_decimal_map()


def test_manifest_covers_41_cmds():
    samples = _ok_samples()
    assert len(samples) >= 41
    cmds = {s["cmd"] for s in samples}
    assert len(cmds) == 41, f"Cmd 覆盖不足: {sorted(cmds)}"


@pytest.mark.parametrize("entry", _ok_samples(), ids=_ids(_ok_samples()))
def test_replay_sample(entry):
    body = (GOLDEN / f"{entry['name']}.bin").read_bytes()
    expected = json.loads(
        (GOLDEN / f"{entry['name']}.expected.json").read_text(encoding="utf-8"))
    cmd = instantiate(entry["cmd"], entry["args"])
    result = to_jsonable(cmd.parse_response(body))
    assert result == expected, f"{entry['name']} 解析结果偏离基线"


@pytest.mark.parametrize("entry", _ok_samples(), ids=_ids(_ok_samples()))
def test_build_request_matches_recorded(entry):
    req_path = GOLDEN / f"{entry['name']}.req"
    if not req_path.exists():
        pytest.skip("无 .req")
    want = req_path.read_bytes()
    cmd = instantiate(entry["cmd"], entry["args"])
    got = cmd.build_request()
    if entry["channel"].startswith("ex") and got and got[0] == 0x1C:
        got = b"\x01" + got[1:]
    assert got == want, f"{entry['name']} 请求帧偏离录制字节"
