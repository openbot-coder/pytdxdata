#!/usr/bin/env python3
"""第三方对账（每日独立 job，**不进 PR CI**：网络波动会假红）。

已定源：``pywestockdata`` + ``yfinance``。覆盖矩阵来自
``pytdxdata.fields.reconciliation_matrix()``；两个源都偏日线/权益，通达信特有的
五档/逐笔/板块/期货持仓量**核不了**，报告里显式标 ``unverifiable``，不假装核过。

量纲核对用「比值 = 1.0」验收法（``pre_close ÷ 上一交易日日线 close``）。

用法::

    python scripts/reconcile.py --symbols sh600000,sz000001 --out reports/reconcile-20261127.json
    python scripts/reconcile.py --dry-run        # 不联网，只输出覆盖矩阵与依赖状态

退出码：0 = 无非零差异（含显式不可核对）；2 = 存在未解释差异；1 = 参数/运行错误。
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pytdxdata import fields  # noqa: E402
from pytdxdata import TdxData  # noqa: E402
from pytdxdata.models import KlinePeriod  # noqa: E402

TOLERANCE = 0.005  # 0.5%：复权口径差异容差


def _available(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _compare(field: str, ours: Any, theirs: Any, *, tol: float = TOLERANCE) -> dict:
    if ours is None or theirs is None:
        return {"field": field, "status": "unverifiable", "reason": "缺值"}
    if isinstance(ours, (int, float)) and isinstance(theirs, (int, float)):
        r = _ratio(float(ours), float(theirs))
        if r is None:
            return {"field": field, "status": "unverifiable", "reason": "除数为零"}
        ok = abs(r - 1.0) <= tol
        return {"field": field, "ours": ours, "theirs": theirs, "ratio": round(r, 6),
                "status": "match" if ok else "diff"}
    return {"field": field, "ours": str(ours), "theirs": str(theirs),
            "status": "match" if str(ours) == str(theirs) else "diff"}


async def _ours(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """从 pytdxdata 取日线 + 昨收，构造我方值。"""
    out: dict[str, dict[str, Any]] = {}
    async with TdxData() as td:
        for sym in symbols:
            bars = await td.get_bars(sym, KlinePeriod.DAY, count=5)
            quotes = await td.get_quotes(sym)
            if not bars or not quotes:
                out[sym] = {"error": "无数据"}
                continue
            last = bars[-1]
            out[sym] = {
                "date": f"{last.year:04d}{last.month:02d}{last.day:02d}",
                "open": last.open, "high": last.high, "low": last.low,
                "close": last.close, "vol": last.vol, "amount": last.amount,
                "pre_close": quotes[0].pre_close,
                "prev_close": bars[-2].close if len(bars) >= 2 else None,
            }
    return out


def _theirs_pywestsock(symbol: str) -> dict[str, Any]:
    """pywestockdata 日线。模块未装时返回空（上层标 unverifiable）。"""
    try:
        import pywestockdata as pw  # type: ignore[import-not-found]
    except ImportError:
        return {}
    # 接口形态随版本变化，按可用函数择一；不猜、不伪造。
    fn = getattr(pw, "get_daily", None) or getattr(pw, "get_history", None)
    if fn is None:
        return {}
    try:
        rows = fn(symbol)
    except Exception:
        return {}
    if not rows:
        return {}
    row = rows[-1]
    return {k: row.get(k) for k in ("open", "high", "low", "close", "vol", "amount") if k in row}


def _theirs_yfinance(symbol: str) -> dict[str, Any]:
    """yfinance 日线（需 A 股后缀）。延迟数据只做日线对账。"""
    try:
        import yfinance as yf  # type: ignore[import-not-found]
    except ImportError:
        return {}
    suffix = ""
    if symbol.startswith("sh"):
        suffix = ".SS"
    elif symbol.startswith("sz"):
        suffix = ".SZ"
    ticker = symbol[2:] + suffix
    try:
        hist = yf.Ticker(ticker).history(period="1mo")
    except Exception:
        return {}
    if hist.empty:
        return {}
    last = hist.iloc[-1]
    return {"open": float(last["Open"]), "high": float(last["High"]),
            "low": float(last["Low"]), "close": float(last["Close"]),
            "vol": float(last["Volume"])}


async def run(symbols: list[str]) -> dict[str, Any]:
    sources = {"pywestockdata": _available("pywestockdata"), "yfinance": _available("yfinance")}
    report: dict[str, Any] = {
        "generated_at": date.today().isoformat(),
        "sources": sources,
        "matrix": fields.reconciliation_matrix(),
        "note": "外部源未安装/无数据时标 unverifiable，不视为通过；不进 PR CI。",
        "symbols": {},
    }
    ours = await _ours(symbols)
    diffs: list[dict] = []
    for sym in symbols:
        mine = ours.get(sym, {})
        entry: dict[str, Any] = {"ours": mine, "sources": {}}
        for name, available in sources.items():
            if not available:
                entry["sources"][name] = {"status": "unavailable", "reason": "依赖未安装"}
                continue
            theirs = _theirs_pywestsock(sym) if name == "pywestockdata" else _theirs_yfinance(sym)
            if not theirs:
                entry["sources"][name] = {"status": "unverifiable", "reason": "外部源无返回"}
                continue
            checks = [_compare(k, mine.get(k), v) for k, v in theirs.items()]
            # 量纲自检：我方 pre_close ÷ 上一交易日日线 close 应≈1（不依赖外部源，
            # 外部 close 若与本方同日则不该参与，故这里只看本方两日序列）。
            if mine.get("pre_close") and mine.get("prev_close"):
                checks.append(_compare("pre_close_vs_prev_close",
                                       mine["pre_close"], mine["prev_close"], tol=0.02))
            entry["sources"][name] = {"status": "ok" if all(c["status"] != "diff" for c in checks)
                                      else "diff", "checks": checks}
            diffs.extend({**c, "symbol": sym, "source": name} for c in checks if c["status"] == "diff")
        report["symbols"][sym] = entry
    report["diffs"] = diffs
    report["summary"] = {
        "symbols": len(symbols),
        "unexplained_diffs": len(diffs),
        "unverifiable": sum(1 for s in report["symbols"].values()
                            for v in s["sources"].values() if v["status"] in ("unavailable", "unverifiable")),
    }
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", default="sh600000,sz000001")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="不联网，只输出覆盖矩阵与依赖状态")
    args = ap.parse_args()
    if args.dry_run:
        print(json.dumps({
            "sources": {s: _available(s) for s in ("pywestockdata", "yfinance")},
            "matrix": fields.reconciliation_matrix(),
        }, ensure_ascii=False, indent=2))
        return 0
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    if not symbols:
        print("[FAIL] --symbols 为空", file=sys.stderr)
        return 1
    report = asyncio.run(run(symbols))
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"[OK] 报告写入 {args.out}")
    else:
        print(text)
    return 2 if report["summary"]["unexplained_diffs"] else 0


if __name__ == "__main__":
    sys.exit(main())
