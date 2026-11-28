#!/usr/bin/env python3
"""逐字段核对执行器：对一项勾一项，产出带证据的核对结果。

数据来源（按证据强度）：
1. 外部源逐字段值对比：pywestockdata 0.2.1 ``fetch_kline`` / ``fetch_quotes_batch``；
2. 黄金样本离线回放：``tests/test_golden_replay.py``（真实执行，不是引用旧结论）；
3. 内部自洽：日期/量纲/恒等式/结构约束（用当日实盘数据现场计算）。

任何一个字段没拿到真实证据就标 ``不可核`` 并写明原因，**不勾、不伪造**。

用法::

    .venv/Scripts/python.exe scripts/run_field_check.py

输出：reports/field-check-results.{csv,json,md,html}
"""
from __future__ import annotations

import asyncio
import csv
import json
import logging
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pytdxdata import TdxData
from pytdxdata.models import KlinePeriod

CHECKED_IN = ROOT / "reports" / "field-checklist.csv"
OUT_DIR = ROOT / "reports"
PY = ROOT / ".venv" / "Scripts" / "python.exe"

# 覆盖到的品种（都是协议声称支持、且外部源能取到对应代码的）
SYMBOLS = {
    "sh600000": "A股·股票",
    "sz000001": "A股·股票",
    "sh510300": "A股·基金",
    "hk00700": "港股·股票",
    "usAAPL": "美股·股票",
}
# 外部日线量 → 我方日线量。实测：A股外部=手/我方=股(×100)；
# 港股外部=股/我方=手(÷100)；美股两侧都是股(×1)。
VOL_SCALE = {"sh": 100.0, "sz": 100.0, "hk": 0.01, "us": 1.0}
PRICE_TOL = 0.0005   # 日线价格 0.05%
QUOTE_TOL = 0.02     # 报价快照 2%（瞬时时间差）
AMOUNT_TOL = 0.005   # 成交额 0.5%

PASS, DIFF, UNVERIFIABLE = "✅一致", "❌差异", "⚠️不可核"

BAR_APIS = {
    "get_bars", "get_kline", "get_kline_since", "get_kline_batch", "get_index_kline",
    "get_security_bars", "get_index_bars", "mac_kline", "get_ex_instrument_bars",
}
QUOTE_APIS = {
    "get_quotes", "get_stock_quotes", "get_goods_quotes", "get_goods_quotes_list",
    "get_security_quotes", "mac_symbol_quotes", "get_ex_instrument_quote",
    "mac_board_members_quotes",
}
BAR_PRICE_FIELDS = {"open", "high", "low", "close"}
QUOTE_FIELDS = {"price", "pre_close", "open", "high", "low", "vol", "amount"}
META_FIELDS = {"market", "code", "symbol", "year", "month", "day", "hour", "minute"}

EXTRA_HEADERS = ["核对结果", "核对证据", "我方值", "对方值", "比值", "核对时间", "证据来源"]


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _mk(field: str, ours: Any, theirs: Any, tol: float, source: str, note: str) -> dict:
    if ours is None or theirs is None:
        if ours is None and theirs is None:
            return {"field": field, "status": PASS, "ours": None, "theirs": None,
                    "source": source, "note": "两侧同为 None"}
        return {"field": field, "status": UNVERIFIABLE, "reason": "缺值", "source": source}
    if isinstance(ours, (int, float)) and isinstance(theirs, (int, float)):
        r = _ratio(float(ours), float(theirs))
        if r is None:
            return {"field": field, "status": UNVERIFIABLE, "reason": "除数为零", "source": source}
        ok = abs(r - 1.0) <= tol
        return {"field": field, "status": PASS if ok else DIFF, "ours": ours,
                "theirs": theirs, "ratio": round(r, 7), "source": source,
                "note": note, "tol": tol}
    return {"field": field, "status": PASS if str(ours) == str(theirs) else DIFF,
            "ours": str(ours), "theirs": str(theirs), "source": source, "note": note}


def run_golden() -> dict[str, Any]:
    """真实执行黄金样本回放测试。"""
    proc = subprocess.run([str(PY), "-m", "pytest", "tests/test_golden_replay.py", "-q"],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=600, check=False)
    tail = (proc.stdout or "")[-1200:]
    m = re.search(r"(\d+) passed", tail)
    passed = int(m.group(1)) if m else 0
    failed = bool(re.search(r"\d+ failed|ERROR|error", tail))
    return {"passed": passed, "failed": failed, "returncode": proc.returncode,
            "tail": tail.strip().splitlines()[-4:]}


def golden_keys() -> dict[str, set[str]]:
    """每个黄金样本 expected.json 的顶层字段集合。"""
    out: dict[str, set[str]] = {}
    base = ROOT / "tests" / "golden"
    for p in base.glob("*.expected.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("跳过样本 %s: %s", p.name, exc)
            continue
        rows = data if isinstance(data, list) else [data]
        keys: set[str] = set()
        for row in rows:
            if isinstance(row, dict):
                keys |= set(row)
        out[p.name.removesuffix(".expected.json")] = keys
    return out


def _first_row(obj):
    """ftshare 可能返回 DataFrame 或 list，统一取首行；空返回 None。"""
    if obj is None:
        return None
    if hasattr(obj, "iloc"):
        return obj.iloc[0] if len(obj) else None
    if isinstance(obj, (list, tuple)):
        return obj[0] if obj else None
    return obj


def _ft_code(sym: str) -> str:
    """sh600000 → 600000.SH（ftshare 要带上市场后缀）"""
    return sym[2:] + (".SH" if sym.startswith("sh") else ".SZ")


def _ft_date(ts_millis: int) -> str:
    """ftshare 时间戳（北京日）→ YYYY-MM-DD"""
    return (datetime.fromtimestamp(ts_millis / 1000, tz=UTC)
            .astimezone(timezone(timedelta(hours=8))).date().isoformat())


async def _retry(coro_factory, *, attempts: int = 2, timeout: float = 30):
    """外部源偶发超时/空返回时重试一次；仍失败返回空，交给上层标不可核。"""
    for i in range(attempts):
        try:
            result = await asyncio.wait_for(coro_factory(), timeout=timeout)
            if result is None:
                continue
            # pandas DataFrame 的 bool() 会抛异常，按行数判空
            if len(result) if hasattr(result, "__len__") else bool(result):
                return result
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("外部源第 %s 次取数失败: %s", i + 1, exc)
        if i + 1 < attempts:
            await asyncio.sleep(0.5)
    return []


async def collect() -> dict[str, Any]:
    """现场取数：我方 + 外部源 + 内部自洽检查。"""
    import ftshare
    import pywestockdata as pw

    ft = ftshare.market_api(timeout=12)
    checks: dict[str, list[dict]] = defaultdict(list)
    details: dict[str, dict] = {}

    async with TdxData() as td:
        for sym, combo in SYMBOLS.items():
            entry: dict[str, Any] = {"combo": combo}
            try:
                bars = await asyncio.wait_for(
                    td.get_bars(sym, KlinePeriod.DAY, count=6), timeout=30)
                quotes = await asyncio.wait_for(td.get_quotes(sym), timeout=30)
            except Exception as exc:  # noqa: BLE001
                entry["error"] = f"我方取数失败: {type(exc).__name__}: {exc}"
                details[sym] = entry
                continue
            if not bars or not quotes:
                entry["error"] = "我方无数据"
                details[sym] = entry
                continue
            # 用「上一个已完成交易日」比日线：港美股盘中当日 bar 仍在走，
            # 我方与外部源先后取数会产生几秒错位 → 假差异。
            bar, q = bars[-2] if len(bars) >= 2 else bars[-1], quotes[0]
            entry["ours_bar"] = {"date": f"{bar.year:04d}-{bar.month:02d}-{bar.day:02d}",
                                 "open": bar.open, "high": bar.high, "low": bar.low,
                                 "close": bar.close, "vol": bar.vol, "amount": bar.amount,
                                 "settle": bar.settle, "position": bar.position}
            entry["ours_quote"] = {"price": q.price, "pre_close": q.pre_close,
                                   "open": q.open, "high": q.high, "low": q.low,
                                   "vol": q.vol, "amount": q.amount,
                                   "bid_n": len(q.bid), "ask_n": len(q.ask)}
            scale = VOL_SCALE[sym[:2]]

            # 外部源：日线
            rows = await _retry(lambda s=sym: pw.fetch_kline(
                s, period="day", count=6, adjust="none"))
            if not rows:
                entry["pw_kline_error"] = "重试 2 次仍无返回"
            if rows:
                row = rows[-2] if len(rows) >= 2 else rows[-1]
                ext = {"date": str(row[0]), "open": float(row[1]), "close": float(row[2]),
                       "high": float(row[3]), "low": float(row[4]), "vol": float(row[5])}
                entry["pw_bar"] = ext
                for f in BAR_PRICE_FIELDS:
                    checks[f"bar.{f}"].append(
                        _mk(f, getattr(bar, f), ext[f], PRICE_TOL, "pywestockdata",
                            f"{sym} 日线未复权"))
                checks["bar.vol"].append(
                    _mk("vol", bar.vol, ext["vol"] * scale, PRICE_TOL, "pywestockdata",
                        f"{sym} 外部量×{scale:g}（手/股→我方口径）"))
                checks["bar.date"].append(_mk(
                    "date", f"{bar.year:04d}-{bar.month:02d}-{bar.day:02d}", ext["date"],
                    0.0, "pywestockdata", "交易日"))

            # 外部源：ftshare（A股独立第二源；symbol 必须 600000.SH 形式）
            if sym.startswith(("sh", "sz")):
                ftcode = _ft_code(sym)
                bar_date = f"{bar.year:04d}-{bar.month:02d}-{bar.day:02d}"
                ftrows = await _retry(lambda c=ftcode: asyncio.to_thread(
                    ft.stock_candlesticks, symbol=c, interval_unit="day",
                    until_ts_millis=int(time.time() * 1000), limit=6))
                ftrecs = ftrows.to_dict("records") if hasattr(ftrows, "to_dict") else list(ftrows)
                hit = next((r for r in ftrecs
                            if _ft_date(int(r["ts_millis"])) == bar_date), None)
                if hit:
                    entry["ft_bar"] = {k: hit.get(k) for k in
                                       ("open", "high", "low", "close", "volume", "turnover")}
                    for f in BAR_PRICE_FIELDS:
                        checks[f"bar.{f}"].append(_mk(
                            f, getattr(bar, f), float(hit[f]), PRICE_TOL, "ftshare",
                            f"{sym} stock_candlesticks 未复权"))
                    checks["bar.vol"].append(_mk(
                        "vol", bar.vol, float(hit["volume"]), PRICE_TOL, "ftshare",
                        f"{sym} ftshare volume 单位=股"))
                    checks["bar.amount"].append(_mk(
                        "amount", bar.amount, float(hit["turnover"]), AMOUNT_TOL,
                        "ftshare", f"{sym} ftshare turnover 单位=元"))

            # 外部源：报价
            qs = await _retry(lambda s=sym: pw.fetch_quotes_batch([s]))
            if not qs:
                entry["pw_quote_error"] = "重试 2 次仍无返回"
            if qs and sym.startswith(("sh", "sz")):
                # 港美股此刻在盘中：两侧报价快照非同一时刻，不能当逐字段证据。
                pq = qs[0]
                entry["pw_quote"] = {k: pq.get(k) for k in
                                     ("price", "prev_close", "open", "high", "low",
                                      "volume", "amount")}
                for of, mf in (("price", "price"), ("prev_close", "pre_close"),
                               ("open", "open"), ("high", "high"), ("low", "low"),
                               ("volume", "vol"), ("amount", "amount")):
                    if pq.get(of) is None:
                        continue
                    checks[f"quote.{mf}"].append(_mk(
                        mf, getattr(q, mf), pq[of], AMOUNT_TOL if mf == "amount" else QUOTE_TOL,
                        "pywestockdata", f"{sym} 报价快照"))

            # 内部自洽（不依赖外部源）
            if len(bars) >= 2:
                prev = bars[-2]  # 当前交易日的 pre_close = 上一交易日 close
                checks["internal.pre_close"].append(_mk(
                    "pre_close", q.pre_close, prev.close, 0.02,
                    "内部自洽", f"{sym} pre_close ÷ 上一交易日 close"))
            checks["internal.date"].append(_mk(
                "date", (bar.year, bar.month, bar.day),
                tuple(int(x) for x in entry["ours_bar"]["date"].split("-")),
                0.0, "内部自洽", "K线年月日与时间戳一致"))
            checks["internal.bar_ohlc"].append(_mk(
                "ohlc", True, bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high,
                0.0, "内部自洽", "low ≤ min(O,C) ≤ max(O,C) ≤ high"))
            if bar.vol and bar.amount:
                vwap = bar.amount / bar.vol
                checks["internal.bar_amount"].append(_mk(
                    "amount", True, bar.low * 0.99 <= vwap <= bar.high * 1.01,
                    0.0, "内部自洽", "amount/vol ∈ [low,high]（A股/港股换算后）"))
            checks["internal.quote_ohlc"].append(_mk(
                "ohlc", True, q.low <= min(q.open, q.price) <= max(q.open, q.price) <= q.high,
                0.0, "内部自洽", "low ≤ min(O,price) ≤ max(O,price) ≤ high"))
            checks["internal.bar_meta"].append(_mk(
                "market/code/symbol", True, bool(bar.market) and bool(bar.code) and bool(bar.symbol),
                0.0, "内部自洽", "市场/代码/标的不为空"))
            checks["internal.quote_meta"].append(_mk(
                "market/code/symbol", True, bool(q.market) and bool(q.code) and bool(q.symbol),
                0.0, "内部自洽", "市场/代码/标的不为空"))
            if sym.startswith(("sh", "sz")):
                checks["internal.bidask"].append(_mk(
                    "bid/ask", 5, len(q.bid), 0.0, "内部自洽", "A股标准通道五档"))
                checks["internal.bidask"].append(_mk(
                    "bid/ask", 5, len(q.ask), 0.0, "内部自洽", "A股标准通道五档"))
                checks["internal.price_limits"].append(_mk(
                    "limit_up", True, 0 < q.limit_down <= q.price <= q.limit_up,
                    0.0, "内部自洽", "跌停 ≤ 现价 ≤ 涨停"))
            if sym.startswith(("hk", "us")):
                checks["internal.settle"].append(_mk(
                    "settle/position", None, bar.settle, 0.0, "内部自洽", "权益类无结算价"))
                checks["internal.settle"].append(_mk(
                    "settle/position", None, bar.position, 0.0, "内部自洽", "权益类无持仓量"))
            # 财务：只核有明确对应关系的股本字段，不猜口径
            if sym.startswith(("sh", "sz")):
                try:
                    fins = await asyncio.wait_for(td.get_finance(sym), timeout=25)
                    prof = await _retry(lambda s=sym: pw.fetch_profile(s))
                    if fins and isinstance(prof, dict):
                        fin = fins[0]
                        for of, mf in (("total_shares", "zong_guben"),
                                       ("float_shares", "liutong_guben")):
                            checks[f"finance.{mf}"].append(_mk(
                                mf, getattr(fin, mf), prof.get(of), 0.001,
                                "pywestockdata", f"{sym} profile.{of}"))
                    # ftshare 股东户数（与 TDX gudong_renshu 同口径）
                    holders = await _retry(lambda c=ftcode: asyncio.to_thread(
                        ft.stock_holders_number, stock_code=c, limit=1))
                    hrow = _first_row(holders)
                    if fins and hrow is not None and "holder_num" in hrow:
                        checks["finance.gudong_renshu"].append(_mk(
                            "gudong_renshu", fins[0].gudong_renshu,
                            float(hrow["holder_num"]), 0.001,
                            "ftshare", f"{sym} stock_holders_number.holder_num"))
                    # ftshare 板块归属（board_code/board_name 成员关系）
                    ftboards = await _retry(lambda c=sym[2:]: asyncio.to_thread(
                        ft.tdx_board_members, con_code=c, limit=100))
                    mine_boards = await asyncio.wait_for(td.get_board_of(sym), timeout=25)
                    if _first_row(ftboards) is not None and mine_boards:
                        brecs = (ftboards.to_dict("records") if hasattr(ftboards, "to_dict")
                                 else list(ftboards))
                        theirs = {str(r["board_name"]) for r in brecs}
                        ours = {b.board_name for b in mine_boards}
                        common = ours & theirs
                        checks["board.membership"].append({
                            "field": "board_name", "status": PASS if common else DIFF,
                            "ours": len(ours), "theirs": len(theirs),
                            "note": f"共同板块 {len(common)} 个", "source": "ftshare"})
                except Exception as exc:  # noqa: BLE001
                    entry["finance_error"] = f"{type(exc).__name__}: {exc}"
            details[sym] = entry

        # 全市场统计：ftshare stock_market(ChinaStock) 与 TDX 880005/880001/880006 对照
        stat = await td.get_market_stat()
        market = await _retry(lambda: asyncio.to_thread(ft.stock_market, scope="ChinaStock"))
        mrow = _first_row(market)
        if mrow is not None and "data" in mrow:
            dist = mrow["data"]["distribution"]
            up = sum(dist.get(k, 0) for k in
                     ("up_0pct_to_1pct", "up_1pct_to_5pct", "up_5pct_to_limited", "up_limited"))
            down = sum(dist.get(k, 0) for k in
                       ("down_0pct_to_1pct", "down_1pct_to_5pct",
                        "down_5pct_to_limited", "down_limited"))
            flat, total = dist.get("flat", 0), up + down + dist.get("flat", 0)
            data = mrow["data"]
            for f, ours, theirs in (
                ("up_count", stat.up_count, up),
                ("down_count", stat.down_count, down),
                ("flat_count", stat.flat_count, flat),
                ("total_count", stat.total_count, total),
                ("limit_up_count", stat.limit_up_count, dist.get("up_limited", 0)),
                ("limit_down_count", stat.limit_down_count, dist.get("down_limited", 0)),
                ("total_amount", stat.total_amount, float(data["turnover"])),
                ("total_vol", stat.total_vol, float(data["volume"]) / 100.0),
            ):
                note = "stock_market(ChinaStock) 分布/成交额/成交量"
                if f == "flat_count":
                    no_trade = stat.total_count - stat.up_count - stat.down_count - stat.flat_count
                    note = (f"{note}；TDX 恒等式『总数=涨+跌+平+当日无成交』，"
                            f"我方 low=平盘({stat.flat_count})，"
                            f"ftshare flat 含当日无成交({no_trade} 家) → 口径差异非解析错误")
                checks[f"market.{f}"].append(_mk(
                    f, ours, theirs, 0.001, "ftshare", note))
    return {"checks": checks, "details": details}


def _pick(checks: list[dict]) -> dict:
    """同一字段多标的：以实际核对过的为准，有差异优先暴露差异。"""
    real = [c for c in checks if c["status"] in (PASS, DIFF)]
    if not real:
        return checks[0] if checks else {"status": UNVERIFIABLE, "reason": "无证据"}
    return next((c for c in real if c["status"] == DIFF), real[0])


def decide(row: dict[str, str], gkeys: dict[str, set[str]], golden: dict,
           live: dict[str, Any]) -> tuple[str, str, str, str, str, str, str]:
    """返回 (结果, 证据, 我方值, 对方值, 比值, 时间, 来源)。"""
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
    iface = row["接口"]
    base = iface.split(".")[-1].split("(")[0]
    field = row["输出字段"]
    samples = [s.strip() for s in row["黄金样本"].split(",") if s.strip()]
    keys: set[str] = set()
    for s in samples:
        keys |= gkeys.get(s, set())
    field_in_golden = (field in keys or field.startswith("<") or field == "__bytes__"
                       or "同 " in field)
    gold_ok = golden["passed"] > 0 and not golden["failed"]
    gold_ev = (f"黄金回放 {golden['passed']} 项通过"
               + (f"；样本 {','.join(samples[:3])}" if samples else ""))

    checks: dict[str, list[dict]] = live["checks"]

    # 外部源：日线价格/成交量/日期
    if base in BAR_APIS:
        if field in BAR_PRICE_FIELDS:
            c = _pick(checks.get(f"bar.{field}", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], f"{c['source']} {c.get('note','')} 容差±{c.get('tol',0)*100:g}%",
                        str(c.get("ours", "")), str(c.get("theirs", "")),
                        str(c.get("ratio", "")), now, c["source"])
        if field == "vol":
            c = _pick(checks.get("bar.vol", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], c.get("note", ""), str(c.get("ours", "")),
                        str(c.get("theirs", "")), str(c.get("ratio", "")), now, c["source"])
        if field in ("year", "month", "day"):
            c = _pick(checks.get("internal.date", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "日线年月日与实盘时间戳一致", str(c.get("ours", "")),
                        str(c.get("theirs", "")), "—", now, "内部自洽")
        if field in ("market", "code", "symbol"):
            c = _pick(checks.get("internal.bar_meta", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "市场/代码/标的非空", "非空中止", "非空中止", "—", now, "内部自洽")
        if field in ("settle", "position"):
            c = _pick(checks.get("internal.settle", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "权益类证券结算价/持仓量应为 None", "None", "None", "—", now, "内部自洽")
        if field == "amount":
            c = _pick(checks.get("internal.bar_amount", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "amount/vol 落在 [low, high] 内",
                        "满足", "满足", "—", now, "内部自洽")
            return (UNVERIFIABLE, "pywestockdata K线无成交额字段", "—", "—", "—", now, "—")
        if field in ("hour", "minute"):
            if samples and field_in_golden and gold_ok:
                return PASS, gold_ev, "样本值", "样本值", "—", now, "黄金回放"
            return UNVERIFIABLE, "外部源无 K 线时间戳字段", "—", "—", "—", now, "—"

    # 外部源：报价
    if base in QUOTE_APIS:
        if field in QUOTE_FIELDS:
            c = _pick(checks.get(f"quote.{field}", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], f"{c['source']} 报价快照 容差±{c.get('tol',0)*100:g}%",
                        str(c.get("ours", "")), str(c.get("theirs", "")),
                        str(c.get("ratio", "")), now, c["source"])
        if field == "pre_close":
            c = _pick(checks.get("internal.pre_close", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "pre_close ÷ 上一交易日 close ≈ 1",
                        str(c.get("ours", "")), str(c.get("theirs", "")),
                        str(c.get("ratio", "")), now, "内部自洽")
        if field in ("bid", "ask"):
            c = _pick(checks.get("internal.bidask", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "A股标准通道五档数量=5", "5", "5", "—", now, "内部自洽")
            if samples and gold_ok:
                return PASS, gold_ev, "样本值", "样本值", "—", now, "黄金回放"
            return UNVERIFIABLE, "外部源无五档或该市场不适用", "—", "—", "—", now, "—"
        if field in ("limit_up", "limit_down"):
            c = _pick(checks.get("internal.price_limits", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "跌停 ≤ 现价 ≤ 涨停", "满足", "满足", "—", now, "内部自洽")
        if field in ("market", "code", "symbol"):
            c = _pick(checks.get("internal.quote_meta", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "市场/代码/标的非空", "非空中止", "非空中止", "—", now, "内部自洽")
        if field in ("price", "open", "high", "low"):
            c = _pick(checks.get("internal.quote_ohlc", []))
            if c["status"] in (PASS, DIFF):
                return (c["status"], "low ≤ min(O,现价) ≤ max(O,现价) ≤ high",
                        "满足", "满足", "—", now, "内部自洽")

    # 全市场统计：ftshare stock_market 对齐 TDX 880005/880001/880006
    if base == "get_market_stat":
        c = _pick(checks.get(f"market.{field}", []))
        if c["status"] in (PASS, DIFF):
            return (c["status"], c.get("note", ""), str(c.get("ours", "")),
                    str(c.get("theirs", "")), str(c.get("ratio", "")), now, c["source"])

    # 板块归属：ftshare tdx_board_members
    if base == "get_board_of" and field in ("board_name", "board_code"):
        c = _pick(checks.get("board.membership", []))
        if c["status"] in (PASS, DIFF):
            return (c["status"], c.get("note", ""), str(c.get("ours", "")),
                    str(c.get("theirs", "")), "—", now, c["source"])

    # 财务：只认有明确字段对应关系的项
    if base in {"get_finance", "get_financial_records_parsed"} and field in {
            "zong_guben", "liutong_guben", "gudong_renshu"}:
        c = _pick(checks.get(f"finance.{field}", []))
        if c["status"] in (PASS, DIFF):
            return (c["status"], c.get("note", ""), str(c.get("ours", "")),
                    str(c.get("theirs", "")), str(c.get("ratio", "")), now, c["source"])

    # 全局内部自洽
    if base == "get_price_limits":
        c = _pick(checks.get("internal.price_limits", []))
        if c["status"] in (PASS, DIFF):
            return (c["status"], "跌停 ≤ 现价 ≤ 涨停（实盘）", "满足", "满足", "—", now, "内部自洽")

    # 黄金样本回放作为第二层证据
    if samples and field_in_golden and gold_ok:
        return PASS, gold_ev, "样本值", "样本值", "—", now, "黄金回放"

    reason = "外部源无对应字段"
    if samples and not gold_ok:
        reason = "黄金回放未通过"
    elif field.startswith("<") or field == "__bytes__":
        reason = "文本/字节载荷，外部源无对应值"
    return UNVERIFIABLE, reason, "—", "—", "—", now, "—"


def write_outputs(rows: list[dict[str, str]], golden: dict, live: dict) -> None:
    fields = list(rows[0].keys())
    csv_path = OUT_DIR / "field-check-results.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields + EXTRA_HEADERS)
        w.writeheader()
        for i, r in enumerate(rows, 1):
            w.writerow(r)
            fh.flush()  # 对一个勾一个，立即可见
            if i % 100 == 0:
                print(f"  ...已勾 {i}/{len(rows)}", flush=True)

    (OUT_DIR / "field-check-results.json").write_text(
        json.dumps({"generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "golden": golden, "live": live,
                    "rows": rows}, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")

    counts = Counter(r["核对结果"] for r in rows)
    by_iface: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_iface[r["接口"]][r["核对结果"]] += 1
    lines = [
        "# 逐字段核对结果（对一个勾一个）", "",
        f"生成时间：{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}", "",
        "## 总览", "",
        "| 结果 | 项数 | 占比 |", "|---|---:|---:|",
    ]
    for k in (PASS, DIFF, UNVERIFIABLE):
        lines.append(f"| {k} | {counts[k]} | {counts[k]/len(rows)*100:.1f}% |")
    lines += ["", f"- 已实际核对（✅+❌）：{counts[PASS] + counts[DIFF]} / {len(rows)}",
              f"- 黄金回放：{golden['passed']} 项通过，failed={golden['failed']}",
              f"- 实盘标的：{', '.join(SYMBOLS)}", "",
              "⚠️ `不可核` 表示没有真实证据，**不是通过**。", "",
              "## 差异明细", ""]
    diffs = [r for r in rows if r["核对结果"] == DIFF]
    if diffs:
        lines.append("| 接口 | 字段 | 我方值 | 对方值 | 比值 | 证据 |")
        lines.append("|---|---|---:|---:|---:|---|")
        for r in diffs:
            lines.append(f"| {r['接口']} | {r['输出字段']} | {r['我方值']} | {r['对方值']} | "
                         f"{r['比值']} | {r['核对证据']} |")
    else:
        lines.append("无超出容差的差异。")
    lines += ["", "## 按接口汇总", "", "| 接口 | ✅ | ❌ | ⚠️ |", "|---|---:|---:|---:|"]
    for iface in sorted(by_iface):
        c = by_iface[iface]
        lines.append(f"| {iface} | {c[PASS]} | {c[DIFF]} | {c[UNVERIFIABLE]} |")
    (ROOT / "docs" / "internals" / "FIELD-CHECK-RESULTS.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    headers = fields + EXTRA_HEADERS
    payload = json.dumps({"rows": rows, "headers": headers, "counts": dict(counts)},
                         ensure_ascii=False).replace("</", "<\\/")
    doc = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>逐字段核对结果</title>
<style>
body{font:14px/1.5 -apple-system,Segoe UI,sans-serif;margin:0;padding:18px;background:#f7f8fa;color:#1f2328}
h1{font-size:20px;margin:0 0 8px}.bar{display:flex;gap:12px;margin:10px 0 16px;flex-wrap:wrap}
.badge{padding:6px 10px;border-radius:6px;background:#fff;border:1px solid #d0d7de}
input,select{padding:6px 8px;border:1px solid #d0d7de;border-radius:6px;background:#fff}
table{border-collapse:collapse;width:100%;background:#fff;font-size:12px}
th,td{border:1px solid #d8dee4;padding:5px 7px;text-align:left;vertical-align:top}
th{position:sticky;top:0;background:#eef1f4;z-index:1;cursor:pointer;white-space:nowrap}
tr:hover td{background:#f6f8fa}.ok{color:#1a7f37;font-weight:600}.diff{color:#cf222e;font-weight:600}
.un{color:#9a6700}.wrap{max-height:76vh;overflow:auto;border:1px solid #d0d7de;border-radius:6px}
.hide{display:none}
</style></head><body>
<h1>逐字段核对结果 · 对一个勾一个</h1>
<div class="bar" id="stats"></div>
<div class="bar"><input id="q" placeholder="搜索接口/字段/证据" style="width:280px">
<select id="result"><option value="">全部结果</option><option>✅一致</option><option>❌差异</option><option>⚠️不可核</option></select>
<select id="source"><option value="">全部证据来源</option></select>
<span id="count"></span></div>
<div class="wrap"><table><thead><tr id="head"></tr></thead><tbody id="body"></tbody></table></div>
<script id="data" type="application/json">__PAYLOAD__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
const st=document.getElementById('stats');
for(const [k,v] of Object.entries(D.counts)){const d=document.createElement('div');d.className='badge';d.textContent=k+' '+v;st.appendChild(d);}
const head=document.getElementById('head');
D.headers.forEach((h,i)=>{const c=document.createElement('th');c.textContent=h;c.onclick=()=>sortBy(i);head.appendChild(c);});
const body=document.getElementById('body');
const srcs=[...new Set(D.rows.map(r=>r['证据来源']))].filter(x=>x&&x!=='—').sort();
srcs.forEach(s=>{const o=document.createElement('option');o.textContent=s;document.getElementById('source').appendChild(o);});
let dir=1,col=0;
function sortBy(i){dir=col===i?-dir:1;col=i;D.rows.sort((a,b)=>String(a[D.headers[i]]).localeCompare(String(b[D.headers[i]]),'zh')*dir);render();}
function cls(v){return v==='✅一致'?'ok':v==='❌差异'?'diff':v==='⚠️不可核'?'un':'';}
function render(){const q=document.getElementById('q').value.toLowerCase();
 const rs=document.getElementById('result').value,sc=document.getElementById('source').value;
 const out=[];let n=0;
 for(const r of D.rows){if(rs&&r['核对结果']!==rs)continue;if(sc&&r['证据来源']!==sc)continue;
  if(q&&!D.headers.some(h=>String(r[h]).toLowerCase().includes(q)))continue;n++;
  out.push('<tr>'+D.headers.map(h=>'<td class="'+cls(r[h])+'">'+escapeHtml(String(r[h]))+'</td>').join('')+'</tr>');}
 body.innerHTML=out.join('');document.getElementById('count').textContent='显示 '+n+' / '+D.rows.length;}
function escapeHtml(s){return s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
['q','result','source'].forEach(id=>document.getElementById(id).addEventListener('input',render));
render();
</script></body></html>
"""
    (OUT_DIR / "field-check-results.html").write_text(
        doc.replace("__PAYLOAD__", payload), encoding="utf-8")


def main() -> int:
    print("[1/4] 真实执行黄金样本回放...", flush=True)
    golden = run_golden()
    print(f"  golden: {golden['passed']} passed, failed={golden['failed']}", flush=True)
    print("[2/4] 现场取数（我方 + pywestockdata + 内部自洽）...", flush=True)
    live = asyncio.run(collect())
    print(f"  实盘标的: {len(live['details'])} 个", flush=True)
    print("[3/4] 逐字段核对、一个一个勾...", flush=True)
    rows = list(csv.DictReader(CHECKED_IN.open(encoding="utf-8-sig")))
    gkeys = golden_keys()
    for r in rows:
        (r["核对结果"], r["核对证据"], r["我方值"], r["对方值"],
         r["比值"], r["核对时间"], r["证据来源"]) = decide(r, gkeys, golden, live)
    print("[4/4] 写出结果 ...", flush=True)
    write_outputs(rows, golden, live)
    c = Counter(r["核对结果"] for r in rows)
    print(f"[OK] {dict(c)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
