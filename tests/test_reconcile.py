"""对账体系离线回归：覆盖矩阵、差异检测、unverifiable 口径。

不联网、不依赖 pywestockdata/yfinance。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "reconcile.py"


def test_dry_run_reports_dependencies_and_matrix():
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--dry-run"],
        capture_output=True, text=True, cwd=ROOT, check=False,
    )
    assert out.returncode == 0
    data = json.loads(out.stdout)
    assert set(data["sources"]) == {"pywestockdata", "yfinance"}
    assert any("不可核对" in row["strength"] for row in data["matrix"])


def test_compare_detects_diff_and_unverifiable():
    sys.path.insert(0, str(ROOT / "scripts"))
    import reconcile
    assert reconcile._compare("close", 10.0, 10.01)["status"] == "match"
    assert reconcile._compare("close", 10.0, 11.0)["status"] == "diff"
    assert reconcile._compare("close", None, 10.0)["status"] == "unverifiable"
    assert abs(reconcile._compare("close", 10.0, 8.0)["ratio"] - 1.25) < 1e-9


async def test_run_marks_missing_sources_unverifiable():
    sys.path.insert(0, str(ROOT / "scripts"))
    import reconcile
    ours = {"sh600000": {"close": 10.0, "pre_close": 9.9, "prev_close": 9.9}}
    with mock.patch.object(reconcile, "_available", return_value=False), \
         mock.patch.object(reconcile, "_ours", side_effect=lambda syms: {s: ours[s] for s in syms}):
        report = await reconcile.run(["sh600000"])
    assert report["summary"]["unexplained_diffs"] == 0
    assert report["summary"]["unverifiable"] == 2
    for src in report["symbols"]["sh600000"]["sources"].values():
        assert src["status"] == "unavailable"


async def test_run_detects_external_diff():
    sys.path.insert(0, str(ROOT / "scripts"))
    import reconcile
    ours = {"sh600000": {"close": 10.0, "pre_close": 9.9, "prev_close": 9.9}}
    with mock.patch.object(reconcile, "_available", side_effect=lambda m: m == "yfinance"), \
         mock.patch.object(reconcile, "_ours", side_effect=lambda syms: {s: ours[s] for s in syms}), \
         mock.patch.object(reconcile, "_theirs_yfinance", return_value={"close": 11.0}):
        report = await reconcile.run(["sh600000"])
    assert report["summary"]["unexplained_diffs"] >= 1
    # 0.2.1 适配器把 yfinance 日线字段带上下文命名（day.close），不是裸 close。
    assert any(d["field"] == "day.close" and d["status"] == "diff"
               for d in report["diffs"])
