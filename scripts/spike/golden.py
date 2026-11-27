"""M1 黄金样本工具：录制 41 个 Cmd 的原始报文 + 生成 Python 解析基线。

用法（仓库根目录）::

    .venv\\Scripts\\python.exe scripts/spike/golden.py record            # 联网录制
    .venv\\Scripts\\python.exe scripts/spike/golden.py record --only a,b  # 只录部分
    .venv\\Scripts\\python.exe scripts/spike/golden.py expected           # 生成期望 JSON

产出（tests/golden/）::

    <name>.bin            解压后的响应 body（parse_response 的输入）
    <name>.req            线上请求帧原始字节（请求构造回归用）
    <name>.expected.json  Python 解析基线（Rust/Python 共享的确定性期望）
    manifest.json         样本索引：cmd / channel / args / 主机 / 长度

录制与解析都以 **Python 实现为基线**：Rust 侧离线回放必须逐字段复现
expected.json（见 rust/tdx-proto/tests/golden.rs）。
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import struct
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

GOLDEN = ROOT / "tests" / "golden"

# ====================================================================== #
# 样本注册表
# ====================================================================== #
# channel: std=标准通道(7709) / mac=MAC通道(7709,MAC帧) / ex=EX通道(7727)
# args:    构造 Cmd 的关键字参数（record 时链式解析的样本 args 会被就地修正）


def _cmd_classes() -> dict[str, type]:
    from pytdxdata.protocol.commands.ex_ext import (
        GetExHistoryTransactionDataCmd,
        GetExInstrumentCountCmd,
        GetExInstrumentInfoCmd,
        GetExTransactionDataCmd,
        SymbolTickChartCmd,
    )
    from pytdxdata.protocol.commands.ex_proto import (
        ExSetupCmd,
        GetExInstrumentBarsCmd,
        GetExInstrumentQuoteCmd,
        GetMarketsCmd,
    )
    from pytdxdata.protocol.commands.finance import GetFinanceInfoCmd
    from pytdxdata.protocol.commands.kline import GetIndexBarsCmd, GetSecurityBarsCmd
    from pytdxdata.protocol.commands.mac import MacKlineCmd
    from pytdxdata.protocol.commands.mac_ext import (
        MacBelongBoardCmd,
        MacBoardListCmd,
        MacBoardMembersQuotesCmd,
        MacCapitalFlowCmd,
        MacChartSamplingCmd,
        MacAuctionCmd,
        MacFileDownloadCmd,
        MacFileListCmd,
        MacGoodsListCmd,
        MacKlineOffsetCmd,
        MacServerInfoCmd,
        MacSymbolInfoCmd,
        MacSymbolQuotesCmd,
        MacUnusualCmd,
    )
    from pytdxdata.protocol.commands.mac_tick import MacTickChartCmd
    from pytdxdata.protocol.commands.minute import GetHistoryMinuteTimeDataCmd
    from pytdxdata.protocol.commands.quotes import GetSecurityQuotesCmd
    from pytdxdata.protocol.commands.security_list import (
        GetSecurityCountCmd,
        GetSecurityListCmd,
    )
    from pytdxdata.protocol.commands.std_ext import (
        BlockInfo,
        CompanyInfoCategory,
        GetBlockInfoCmd,
        GetBlockInfoMetaCmd,
        GetCompanyInfoCategoryCmd,
        GetCompanyInfoContentCmd,
        GetReportFileCmd,
    )
    from pytdxdata.protocol.commands.transaction import (
        GetHistoryTransactionDataCmd,
        GetTransactionDataCmd,
        MacTransactionCmd,
    )
    from pytdxdata.protocol.commands.xdxr import GetXdxrInfoCmd

    return {
        "GetSecurityBarsCmd": GetSecurityBarsCmd,
        "GetIndexBarsCmd": GetIndexBarsCmd,
        "GetSecurityQuotesCmd": GetSecurityQuotesCmd,
        "GetTransactionDataCmd": GetTransactionDataCmd,
        "GetHistoryTransactionDataCmd": GetHistoryTransactionDataCmd,
        "GetHistoryMinuteTimeDataCmd": GetHistoryMinuteTimeDataCmd,
        "GetSecurityCountCmd": GetSecurityCountCmd,
        "GetSecurityListCmd": GetSecurityListCmd,
        "GetFinanceInfoCmd": GetFinanceInfoCmd,
        "GetXdxrInfoCmd": GetXdxrInfoCmd,
        "GetCompanyInfoCategoryCmd": GetCompanyInfoCategoryCmd,
        "GetCompanyInfoContentCmd": GetCompanyInfoContentCmd,
        "GetBlockInfoMetaCmd": GetBlockInfoMetaCmd,
        "GetBlockInfoCmd": GetBlockInfoCmd,
        "GetReportFileCmd": GetReportFileCmd,
        "MacKlineCmd": MacKlineCmd,
        "MacTransactionCmd": MacTransactionCmd,
        "MacTickChartCmd": MacTickChartCmd,
        "MacBoardListCmd": MacBoardListCmd,
        "MacBoardMembersQuotesCmd": MacBoardMembersQuotesCmd,
        "MacBelongBoardCmd": MacBelongBoardCmd,
        "MacAuctionCmd": MacAuctionCmd,
        "MacUnusualCmd": MacUnusualCmd,
        "MacSymbolInfoCmd": MacSymbolInfoCmd,
        "MacGoodsListCmd": MacGoodsListCmd,
        "MacServerInfoCmd": MacServerInfoCmd,
        "MacKlineOffsetCmd": MacKlineOffsetCmd,
        "MacCapitalFlowCmd": MacCapitalFlowCmd,
        "MacSymbolQuotesCmd": MacSymbolQuotesCmd,
        "MacFileListCmd": MacFileListCmd,
        "MacFileDownloadCmd": MacFileDownloadCmd,
        "MacChartSamplingCmd": MacChartSamplingCmd,
        "ExSetupCmd": ExSetupCmd,
        "GetMarketsCmd": GetMarketsCmd,
        "GetExInstrumentBarsCmd": GetExInstrumentBarsCmd,
        "GetExInstrumentQuoteCmd": GetExInstrumentQuoteCmd,
        "GetExInstrumentInfoCmd": GetExInstrumentInfoCmd,
        "GetExInstrumentCountCmd": GetExInstrumentCountCmd,
        "GetExTransactionDataCmd": GetExTransactionDataCmd,
        "GetExHistoryTransactionDataCmd": GetExHistoryTransactionDataCmd,
        "SymbolTickChartCmd": SymbolTickChartCmd,
    }


# 样本清单。带 `chain` 的样本在录制时从依赖样本的解析结果里取参数。
# 固定参考日：20261126（录制日 2026-11-27 的前一交易日）。
_REF_DATE = 20261126

SAMPLES: list[dict[str, Any]] = [
    # ---------- 标准通道 ----------
    dict(name="std_kline_stock", cmd="GetSecurityBarsCmd", channel="std",
         args=dict(market=1, code="600000", category=4, start=0, count=8)),
    dict(name="std_kline_index", cmd="GetIndexBarsCmd", channel="std",
         args=dict(market=1, code="000001", category=4, start=0, count=8)),
    dict(name="std_kline_minute", cmd="GetSecurityBarsCmd", channel="std",
         args=dict(market=1, code="600000", category=7, start=0, count=8)),
    dict(name="std_quotes", cmd="GetSecurityQuotesCmd", channel="std",
         args=dict(stocks=[[1, "600000"], [0, "000001"], [1, "510050"],
                           [1, "113050"], [1, "000001"]])),
    dict(name="std_quotes_sz399", cmd="GetSecurityQuotesCmd", channel="std",
         args=dict(stocks=[[0, "399001"], [0, "159919"]])),
    dict(name="std_tick_today", cmd="GetTransactionDataCmd", channel="std",
         args=dict(market=1, code="600000", start=0, count=20)),
    dict(name="std_tick_hist", cmd="GetHistoryTransactionDataCmd", channel="std",
         args=dict(market=1, code="600000", date=_REF_DATE, start=0, count=20)),
    dict(name="std_minute", cmd="GetHistoryMinuteTimeDataCmd", channel="std",
         args=dict(market=1, code="600000", date=_REF_DATE)),
    dict(name="std_count", cmd="GetSecurityCountCmd", channel="std",
         args=dict(market=1)),
    dict(name="std_list", cmd="GetSecurityListCmd", channel="std",
         args=dict(market=1, start=0)),
    dict(name="std_finance", cmd="GetFinanceInfoCmd", channel="std",
         args=dict(market=1, code="600000")),
    dict(name="std_xdxr", cmd="GetXdxrInfoCmd", channel="std",
         args=dict(market=1, code="600000")),
    dict(name="std_f10_category", cmd="GetCompanyInfoCategoryCmd", channel="std",
         args=dict(market=1, code="600000")),
    dict(name="std_f10_content", cmd="GetCompanyInfoContentCmd", channel="std",
         args=dict(market=1, code="600000", filename="GSGK.TXT", offset=0, length=2000),
         chain="f10_content"),
    dict(name="std_block_meta", cmd="GetBlockInfoMetaCmd", channel="std",
         args=dict(filename="block_gn.dat")),
    dict(name="std_block_data", cmd="GetBlockInfoCmd", channel="std",
         args=dict(filename="block_gn.dat", start=0, length=500)),
    dict(name="std_report_file", cmd="GetReportFileCmd", channel="std",
         args=dict(filename="tdxfin/gpcw.txt", start=0, length=1000)),
    # ---------- MAC 通道 ----------
    dict(name="mac_kline", cmd="MacKlineCmd", channel="mac",
         args=dict(market=1, code="600000", period=4, adjust=0, start=0, count=8, times=1)),
    dict(name="mac_kline_min", cmd="MacKlineCmd", channel="mac",
         args=dict(market=1, code="600000", period=7, adjust=0, start=0, count=8, times=1)),
    dict(name="mac_tick_hist", cmd="MacTransactionCmd", channel="mac",
         args=dict(market=1, code="600000", ymd=_REF_DATE, start=0, count=20)),
    dict(name="mac_tickchart", cmd="MacTickChartCmd", channel="mac",
         args=dict(market=1, code="600000", date=_REF_DATE)),
    dict(name="mac_board_list", cmd="MacBoardListCmd", channel="mac",
         args=dict(board_type=1, start=0, page_size=5)),
    dict(name="mac_board_members", cmd="MacBoardMembersQuotesCmd", channel="mac",
         args=dict(board_code=880001, sort_type=0, start=0, page_size=5),
         chain="board_code"),
    dict(name="mac_belong", cmd="MacBelongBoardCmd", channel="mac",
         args=dict(market=1, code="600000")),
    dict(name="mac_auction", cmd="MacAuctionCmd", channel="mac",
         args=dict(market=1, code="600000", start=0, count=10)),
    dict(name="mac_unusual", cmd="MacUnusualCmd", channel="mac",
         args=dict(market=1, start=0, count=5)),
    dict(name="mac_symbol_info", cmd="MacSymbolInfoCmd", channel="mac",
         args=dict(market=1, code="600000")),
    dict(name="mac_goods", cmd="MacGoodsListCmd", channel="ex",
         args=dict(market=30, start=0, count=5)),
    dict(name="mac_server_info", cmd="MacServerInfoCmd", channel="mac",
         args=dict()),
    dict(name="mac_kline_offset", cmd="MacKlineOffsetCmd", channel="mac",
         args=dict(offset=0, count=100)),
    dict(name="mac_capital_flow", cmd="MacCapitalFlowCmd", channel="mac",
         args=dict(market=1, code="600000")),
    dict(name="mac_symbol_quotes", cmd="MacSymbolQuotesCmd", channel="mac",
         args=dict(stocks=[[1, "600000"], [0, "000001"]])),
    dict(name="mac_file_list", cmd="MacFileListCmd", channel="mac",
         args=dict(filename="tdxhy.cfg")),
    dict(name="mac_file_download", cmd="MacFileDownloadCmd", channel="mac",
         args=dict(filename="tdxhy.cfg", index=0, offset=0, size=200),
         chain="file_download"),
    dict(name="mac_chart_sampling", cmd="MacChartSamplingCmd", channel="ex",
         args=dict(market=31, code="00700")),
    # ---------- EX 通道（7727） ----------
    dict(name="ex_setup", cmd="ExSetupCmd", channel="ex_setup", args=dict()),
    dict(name="ex_markets", cmd="GetMarketsCmd", channel="ex", args=dict()),
    dict(name="ex_bars_hk", cmd="GetExInstrumentBarsCmd", channel="ex",
         args=dict(market=31, code="00700", category=4, start=0, count=8)),
    dict(name="ex_bars_min_hk", cmd="GetExInstrumentBarsCmd", channel="ex",
         args=dict(market=31, code="00700", category=7, start=0, count=8)),
    dict(name="ex_quote_hk", cmd="GetExInstrumentQuoteCmd", channel="ex",
         args=dict(market=31, code="00700")),
    dict(name="ex_instruments", cmd="GetExInstrumentInfoCmd", channel="ex",
         args=dict(market=31, start=0, count=20)),
    dict(name="ex_instrument_count", cmd="GetExInstrumentCountCmd", channel="ex",
         args=dict()),
    dict(name="ex_tick_today", cmd="GetExTransactionDataCmd", channel="ex",
         args=dict(market=31, code="00700", start=0, count=20)),
    dict(name="ex_tick_hist", cmd="GetExHistoryTransactionDataCmd", channel="ex",
         args=dict(ymd=_REF_DATE, market=31, code="00700", start=0, count=20)),
    dict(name="ex_tickchart", cmd="SymbolTickChartCmd", channel="ex",
         args=dict(market=31, code="00700", ymd=_REF_DATE)),
]


def _convert_board_code(board_symbol: str) -> int:
    """板块代码转换（881001→20686 等，与 api.TdxData._convert_board_code 同规则）。"""
    s = board_symbol.strip()
    if s.startswith("US"):
        return 30000 + int(s[2:])
    if s.startswith("HK"):
        return 20000 + int(s[2:])
    if len(s) == 6:
        if s.startswith("88"):
            return int(s) - 880000 + 20000
        if s.startswith("399"):
            return int(s) - 399000 + 30000
        if s.startswith("899"):
            return int(s) - 899000 + 32000
        if s.startswith("000"):
            return 31000 + int(s)
    return int(s)


# ====================================================================== #
# JSON 序列化（Python 解析结果 → expected.json 的规范形态）
# ====================================================================== #

def to_jsonable(obj: Any) -> Any:
    """任意解析结果 → JSON 可写形态。bytes → {"__bytes__": hex}。"""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if hasattr(obj, "__slots__"):  # CompanyInfoCategory / BlockInfo / FileMeta 等
        return {s: to_jsonable(getattr(obj, s)) for s in obj.__slots__}
    if isinstance(obj, (bytes, bytearray)):
        return {"__bytes__": bytes(obj).hex()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, float):
        if obj != obj or obj in (float("inf"), float("-inf")):
            return str(obj)  # 防御：协议数据不应出现 NaN/Inf
        return obj
    return obj  # int / str / bool / None


def instantiate(cmd_name: str, args: dict[str, Any]):
    from pytdxdata.models import Adjust, KlinePeriod

    classes = _cmd_classes()
    cls = classes[cmd_name]
    kwargs = dict(args)
    if "stocks" in kwargs:
        kwargs["stocks"] = [tuple(s) for s in kwargs["stocks"]]
    # IntEnum 参数：JSON 里存的是 int，构造时还回枚举（MacKlineCmd.parse_response
    # 要用 period.is_minute 属性）
    if "period" in kwargs:
        kwargs["period"] = KlinePeriod(kwargs["period"])
    if "adjust" in kwargs:
        kwargs["adjust"] = Adjust(kwargs["adjust"])
    return cls(**kwargs)


# ====================================================================== #
# 裸通道（只收发帧，不解析）—— 与 pool/connection.py 同协议
# ====================================================================== #

class RawChannel:
    """一条裸连接：握手 + 逐条 请求→响应。返回**解压后** body。"""

    def __init__(self, host: str, port: int, handshake: str, timeout: float = 8.0) -> None:
        self.host = host
        self.port = port
        self.handshake = handshake  # "std" | "login" | "setup"
        self.timeout = timeout
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None

    async def open(self) -> None:
        from pytdxdata.protocol.commands.ex_proto import EX_SETUP_CMD
        from pytdxdata.protocol.commands.setup import SETUP_COMMANDS

        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout=self.timeout)
        if self.handshake == "std":
            for c in SETUP_COMMANDS:
                try:
                    self.writer.write(c)
                    await self.writer.drain()
                    await self._read_frame(soft=True)
                except Exception:
                    pass  # 部分服务器握手无响应
        elif self.handshake == "login":
            from pytdxdata.pool.ex_connection import MacExLoginCmd
            await self.roundtrip(MacExLoginCmd().build_request())
        elif self.handshake == "setup":
            await self.roundtrip(EX_SETUP_CMD)

    async def roundtrip(self, req: bytes) -> bytes:
        """发送请求帧 → 读 16B 头 + body → zlib 按需解压。"""
        assert self.writer is not None
        self.writer.write(req)
        await self.writer.drain()
        return await self._read_frame(soft=False)

    async def _read_frame(self, soft: bool) -> bytes:
        from pytdxdata.protocol.frame import HEADER_SIZE, decompress_body, parse_header

        assert self.reader is not None
        try:
            hdr_buf = await asyncio.wait_for(self._recv(HEADER_SIZE), timeout=self.timeout)
            header = parse_header(hdr_buf)
            raw = await asyncio.wait_for(self._recv(header.zipsize), timeout=self.timeout) \
                if header.zipsize else b""
            return decompress_body(header, raw)
        except Exception:
            if soft:
                return b""
            raise

    async def _recv(self, n: int) -> bytes:
        assert self.reader is not None
        buf = bytearray()
        while len(buf) < n:
            chunk = await self.reader.read(n - len(buf))
            if not chunk:
                raise ConnectionError(f"连接被关闭: {self.host}")
            buf.extend(chunk)
        return bytes(buf)

    async def close(self) -> None:
        if self.writer is not None:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass
        self.reader = self.writer = None


def channel_hosts(channel: str) -> list[str]:
    from pytdxdata.config import get_ex_hosts, get_mac_hosts, get_standard_hosts

    if channel.startswith("ex"):
        return get_ex_hosts()
    if channel == "mac":
        return get_mac_hosts()
    return get_standard_hosts()


def channel_params(channel: str) -> tuple[int, str]:
    """(port, handshake)。"""
    if channel == "ex":
        return 7727, "login"
    if channel == "ex_setup":
        return 7727, "setup"
    return 7709, "std"


# ====================================================================== #
# record：逐样录制
# ====================================================================== #

def _wire_request(cmd, channel: str) -> bytes:
    """构建线上请求帧（EX 通道首字节 0x1C → 0x01 改写）。"""
    req = cmd.build_request()
    if channel.startswith("ex") and req and req[0] == 0x1C:
        req = b"\x01" + req[1:]
    return req


async def _record_one(spec: dict[str, Any], ctx: dict[str, Any],
                      conns: dict[str, RawChannel]) -> dict[str, Any]:
    from pytdxdata.protocol.frame import parse_header  # noqa: F401  确保依赖就绪

    args = dict(spec["args"])
    chain = spec.get("chain")
    if chain:
        dep = {"f10_content": "std_f10_category",
               "board_code": "mac_board_list",
               "file_download": "mac_file_list"}[chain]
        src = ctx.get(dep)
        if src is None:  # 局部重录时从既有基线取依赖
            dep_file = GOLDEN / f"{dep}.expected.json"
            if dep_file.exists():
                src = json.loads(dep_file.read_text(encoding="utf-8"))
                ctx[dep] = src
        if chain == "f10_content" and src:
            args["filename"] = src[0]["filename"]
            args["length"] = 2000
        elif chain == "board_code" and src:
            args["board_code"] = _convert_board_code(str(src[0]["code"]))
        elif chain == "file_download" and src:
            args["offset"] = int(src["offset"])
            args["size"] = min(int(src["size"]), 200) or 200

    cmd = instantiate(spec["cmd"], args)
    req = _wire_request(cmd, spec["channel"])
    port, handshake = channel_params(spec["channel"])

    # 主机回退：逐台试，直到拿到响应帧
    last_err: Exception | None = None
    for host in channel_hosts(spec["channel"])[:6]:
        ch = conns.get(spec["channel"])
        try:
            if ch is None or ch.host != host or ch.writer is None:
                if ch is not None:
                    await ch.close()
                ch = RawChannel(host, port, handshake)
                await ch.open()
                conns[spec["channel"]] = ch
            body = await ch.roundtrip(req)
            (GOLDEN / f"{spec['name']}.bin").write_bytes(body)
            (GOLDEN / f"{spec['name']}.req").write_bytes(req)
            return dict(name=spec["name"], cmd=spec["cmd"], channel=spec["channel"],
                        args=args, host=host, body_len=len(body),
                        req_len=len(req), ok=True)
        except Exception as e:  # noqa: BLE001  录制器容错
            last_err = e
            conns.pop(spec["channel"], None)
            continue
    return dict(name=spec["name"], cmd=spec["cmd"], channel=spec["channel"],
                args=args, ok=False, error=f"{type(last_err).__name__}: {last_err}")


def cmd_record(only: list[str] | None) -> None:
    GOLDEN.mkdir(parents=True, exist_ok=True)
    todo = [s for s in SAMPLES if not only or s["name"] in only]

    async def run() -> list[dict[str, Any]]:
        conns: dict[str, RawChannel] = {}
        ctx: dict[str, Any] = {}
        out: list[dict[str, Any]] = []
        for spec in todo:
            t0 = time.monotonic()
            entry = await _record_one(spec, ctx, conns)
            if entry.get("ok"):
                # 链式依赖需要解析结果
                if spec.get("chain") or spec["name"] in (
                        "std_f10_category", "mac_board_list", "mac_file_list"):
                    body = (GOLDEN / f"{spec['name']}.bin").read_bytes()
                    ctx[spec["name"]] = to_jsonable(
                        instantiate(spec["cmd"], entry["args"]).parse_response(body))
            dt = time.monotonic() - t0
            status = "OK " if entry.get("ok") else "FAIL"
            print(f"[{status}] {spec['name']:<22} {dt * 1e3:7.0f}ms  "
                  f"body={entry.get('body_len', 0)}B")
            out.append(entry)
        for ch in conns.values():
            await ch.close()
        return out

    entries = asyncio.run(run())
    # 合并进已有 manifest（--only 局部重录时不丢其它样本）
    manifest_path = GOLDEN / "manifest.json"
    old: dict[str, Any] = {}
    if manifest_path.exists():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    merged: dict[str, dict[str, Any]] = {
        e["name"]: e for e in old.get("samples", []) if e.get("ok")}
    for e in entries:
        merged[e["name"]] = e
    samples = list(merged.values())
    manifest = dict(recorded_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                    count=len(samples),
                    ok=sum(1 for e in samples if e.get("ok")),
                    samples=samples)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n录制完成: {manifest['ok']}/{manifest['count']} → {GOLDEN}")


# ====================================================================== #
# expected：Python 解析基线
# ====================================================================== #

def cmd_expected(only: list[str] | None) -> None:
    from pytdxdata.protocol.commands.quotes import clear_decimal_map

    clear_decimal_map()  # 确定性：权威小数位表清空，走纯静态规则（Rust 同口径）
    manifest = json.loads((GOLDEN / "manifest.json").read_text(encoding="utf-8"))
    made = 0
    for entry in manifest["samples"]:
        if not entry.get("ok"):
            print(f"[skip] {entry['name']}: 录制失败")
            continue
        if only and entry["name"] not in only:
            continue
        body = (GOLDEN / f"{entry['name']}.bin").read_bytes()
        cmd = instantiate(entry["cmd"], entry["args"])
        try:
            result = cmd.parse_response(body)
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {entry['name']}: {type(e).__name__}: {e}")
            continue
        expected = to_jsonable(result)
        (GOLDEN / f"{entry['name']}.expected.json").write_text(
            json.dumps(expected, ensure_ascii=False, indent=1), encoding="utf-8")
        n = len(result) if isinstance(result, (list, dict, str, bytes)) else 1
        print(f"[OK ] {entry['name']:<22} records={n}")
        made += 1
    print(f"\n期望生成: {made} 份 → {GOLDEN}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["record", "expected"])
    ap.add_argument("--only", help="逗号分隔的样本名，只处理这些")
    ns = ap.parse_args()
    only = [s.strip() for s in ns.only.split(",")] if ns.only else None
    if ns.mode == "record":
        cmd_record(only)
    else:
        cmd_expected(only)


if __name__ == "__main__":
    main()
