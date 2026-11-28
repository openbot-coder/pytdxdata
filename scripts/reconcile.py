#!/usr/bin/env python3
"""第三方对账（每日独立 job，**不进 PR CI**：网络波动会假红）。

已定源：``pywestockdata`` + ``yfinance``。覆盖矩阵来自
``pytdxdata.fields.reconciliation_matrix()``；两个源都偏日线/权益，通达信特有的
五档/逐笔/板块/期货持仓量**核不了**，报告里显式标 ``unverifiable``，不假装核过。

量纲核对用「比值 = 1.0」验收法（``pre_close ÷ 上一交易日日线 close``）。
成交量按品种换算：A 股日线我方为「股」，腾讯日线为「手」（×100）；报价两侧同为「手」。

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
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pytdxdata import (
    TdxData,
    fields,
)
from pytdxdata.models import KlinePeriod

TOLERANCE = 0.005  # 0.5%：复权口径差异容差
QUOTE_TOL = 0.02   # 2%：报价是瞬时快照，允许微小时间差


def _available(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _compare(field: str, ours: Any, theirs: Any, *, tol: float = TOLERANCE,
             scale: float = 1.0, note: str = "") -> dict:
    """逐字段比对。scale 是对方→我方的换算系数。"""
    if ours is None or theirs is None:
        return {"field": field, "status": "unverifiable", "reason": "缺值"}
    if isinstance(ours, (int, float)) and isinstance(theirs, (int, float)):
        theirs_scaled = float(theirs) * scale
        r = _ratio(float(ours), theirs_scaled)
        if r is None:
            return {"field": field, "status": "unverifiable", "reason": "除数为零"}
        ok = abs(r - 1.0) <= tol
        return {"field": field, "ours": ours, "theirs": theirs_scaled,
                "theirs_raw": theirs, "scale": scale, "ratio": round(r, 6),
                "note": note, "status": "match" if ok else "diff"}
    return {"field": field, "ours": str(ours), "theirs": str(theirs),
            "status": "match" if str(ours) == str(theirs) else "diff"}


async def _ours(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """从 pytdxdata 取日线 + 昨收，构造我方值。"""
    out: dict[str, dict[str, Any]] = {}
    async with TdxData() as td:
        for sym in symbols:
            try:
                bars = await td.get_bars(sym, KlinePeriod.DAY, count=6)
                quotes = await td.get_quotes(sym)
            except Exception as exc:  # noqa: BLE001 - 单标的失败不影响整批
                out[sym] = {"error": f"{type(exc).__name__}: {exc}"}
                continue
            if not bars or not quotes:
                out[sym] = {"error": "无数据"}
                continue
            last = bars[-1]
            q = quotes[0]
            out[sym] = {
                "date": f"{last.year:04d}{last.month:02d}{last.day:02d}",
                "open": last.open, "high": last.high, "low": last.low,
                "close": last.close, "vol": last.vol, "amount": last.amount,
                "pre_close": q.pre_close,
                "prev_close": bars[-2].close if len(bars) >= 2 else None,
                "quote": {"price": q.price, "pre_close": q.pre_close,
                          "open": q.open, "high": q.high, "low": q.low,
                          "vol": q.vol, "amount": q.amount},
            }
    return out


async def _theirs_pywestsock(symbol: str) -> dict[str, Any]:
    """pywestockdata 0.2.1 异步接口：fetch_kline / fetch_quotes_batch。

    不猜接口名：模块缺函数或缺依赖就返回空，上层显式标 ``unverifiable``。
    ``fetch_kline`` 返回 ``[date, open, close, high, low, volume]``（腾讯口径，
    close 在第 2 位），volume 单位是「手」。
    """
    try:
        import pywestockdata as pw  # type: ignore[import-not-found]
    except ImportError:
        return {}
    kline_fn = getattr(pw, "fetch_kline", None)
    quote_fn = getattr(pw, "fetch_quotes_batch", None)
    if kline_fn is None or quote_fn is None:
        return {}
    out: dict[str, Any] = {}
    try:
        rows = await kline_fn(symbol, period="day", count=6, adjust="none")
    except Exception:  # noqa: BLE001 - 外部源失败按不可核处理
        rows = []
    if rows:
        row = rows[-1]
        out["kline"] = {"date": str(row[0]), "open": float(row[1]),
                        "close": float(row[2]), "high": float(row[3]),
                        "low": float(row[4]), "vol": float(row[5])}
    try:
        quotes = await quote_fn([symbol])
    except Exception:  # noqa: BLE001
        quotes = []
    if quotes:
        q = quotes[0]
        out["quote"] = {k: q.get(k) for k in
                        ("price", "prev_close", "open", "high", "low", "volume", "amount")
                        if q.get(k) is not None}
    return out


async def _theirs_yfinance(symbol: str) -> dict[str, Any]:
    """yfinance 日线（需 A 股后缀）。同步 SDK 放到线程里跑，避免阻塞事件循环。"""
    try:
        import yfinance as yf  # type: ignore[import-not-found]
    except ImportError:
        return {}

    def _fetch() -> dict[str, Any]:
        suffix = ""
        if symbol.startswith("sh"):
            suffix = ".SS"
        elif symbol.startswith("sz"):
            suffix = ".SZ"
        ticker = symbol[2:] + suffix
        try:
            hist = yf.Ticker(ticker).history(period="1mo")
        except Exception:  # noqa: BLE001
            return {}
        if hist.empty:
            return {}
        last = hist.iloc[-1]
        return {"open": float(last["Open"]), "high": float(last["High"]),
                "low": float(last["Low"]), "close": float(last["Close"]),
                "vol": float(last["Volume"])}

    return await asyncio.to_thread(_fetch)


def _checks_for(sym: str, mine: dict[str, Any], source: str,
                theirs: dict[str, Any]) -> list[dict]:
    checks: list[dict] = []
    if source == "pywestockdata":
        k = theirs.get("kline", {})
        for f in ("open", "high", "low", "close"):
            if f in k:
                checks.append(_compare(f"day.{f}", mine.get(f), k[f]))
        if "vol" in k:
            checks.append(_compare("day.vol", mine.get("vol"), k["vol"],
                                   scale=100.0, note="腾讯日线手→我方股"))
        q = theirs.get("quote", {})
        qmap = {"price": "price", "prev_close": "pre_close", "open": "open",
                "high": "high", "low": "low", "volume": "vol", "amount": "amount"}
        for tf, of in qmap.items():
            if tf in q:
                checks.append(_compare(f"quote.{of}",
                                       mine.get("quote", {}).get(of), q[tf],
                                       tol=QUOTE_TOL))
    else:  # yfinance
        for f in ("open", "high", "low", "close"):
            if f in theirs:
                checks.append(_compare(f"day.{f}", mine.get(f), theirs[f]))
        if "vol" in theirs:
            checks.append(_compare("day.vol", mine.get("vol"), theirs["vol"],
                                   scale=100.0, note="yfinance 手→我方股"))
    # 量纲自检：我方 pre_close ÷ 上一交易日日线 close 应≈1（不依赖外部源）。
    if mine.get("pre_close") and mine.get("prev_close"):
        checks.append(_compare("pre_close_vs_prev_close",
                               mine["pre_close"], mine["prev_close"], tol=0.02))
    return checks


async def run(symbols: list[str]) -> dict[str, Any]:
    sources = {"pywestockdata": _available("pywestockdata"), "yfinance": _available("yfinance")}
    report: dict[str, Any] = {
        "generated_at": datetime.now().astimezone().date().isoformat(),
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
            theirs = (await _theirs_pywestsock(sym) if name == "pywestockdata"
                      else await _theirs_yfinance(sym))
            if not theirs:
                entry["sources"][name] = {"status": "unverifiable", "reason": "外部源无返回"}
                continue
            checks = _checks_for(sym, mine, name, theirs)
            if not checks:
                entry["sources"][name] = {"status": "unverifiable", "reason": "无可比字段"}
                continue
            entry["sources"][name] = {
                "status": "ok" if all(c["status"] != "diff" for c in checks) else "diff",
                "checks": checks,
            }
            diffs.extend({**c, "symbol": sym, "source": name}
                         for c in checks if c["status"] == "diff")
        report["symbols"][sym] = entry
    report["diffs"] = diffs
    report["summary"] = {
        "symbols": len(symbols),
        "unexplained_diffs": len(diffs),
        "unverifiable": sum(1 for s in report["symbols"].values()
                            for v in s["sources"].values()
                            if v["status"] in ("unavailable", "unverifiable")),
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
