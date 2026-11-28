"""基础协议层（raw）：41 个 Cmd 1:1 直通，无缓存 / 无重试 / 无聚合。

与高层 :class:`pytdxdata.TdxData` 的区别：

* **不解析标的代码**：直接传协议原生 ``market: int, code: str``（不认 ``sz000001``）；
* **不做任何重试 / 换连接 / 熔断**：一次往返失败就把异常抛给调用方；
* **不读缓存、不写缓存、不碰小数位权威表**：价格标度就是命令类解析出的原值；
* **不分页、不切片**：80 只上限是协议限制，调用方自己控制。

出问题时用它绕过全部上层逻辑，直接看「这条命令服务器到底回了什么」。

用法::

    import pytdxdata.raw as raw

    async with await raw.TdxSession.connect() as s:
        bars = await s.get_security_bars(1, "600000", KlinePeriod.DAY, 0, 100)
        # 任意命令也可以用通用入口（自动按 cmd 类型选通道）
        quotes = await s.execute(GetSecurityQuotesCmd([(1, "600000")]))
"""
from __future__ import annotations

from typing import Any

from ..config import get_ex_handshakes, get_ex_hosts, get_mac_hosts, get_standard_hosts
from ..pool.connection import TdxConnection
from ..pool.ex_connection import ExTdxConnection
from ..protocol.commands.base import BaseCommand
from .commands import COMMANDS, CommandSpec  # noqa: F401  (re-export)

__all__ = ["TdxSession", "COMMANDS", "CommandSpec"]


class TdxSession:
    """裸会话：三条协议通道各一条连接，命令 1:1 直通。"""

    def __init__(self, std: TdxConnection | None, mac: TdxConnection | None,
                 ex: ExTdxConnection | None) -> None:
        self._std = std
        self._mac = mac
        self._ex = ex

    @classmethod
    async def connect(
        cls,
        *,
        standard_host: str | None = None,
        mac_host: str | None = None,
        ex_host: str | None = None,
        port: int = 7709,
        ex_port: int = 7727,
        ex_handshake: str | None = None,
        timeout: float = 5.0,
    ) -> "TdxSession":
        """建立三条裸连接（各带协议握手）。失败的连接直接抛，不做重试。"""
        std_host = standard_host or get_standard_hosts()[0]
        mac = mac_host or get_mac_hosts()[0]
        ex = ex_host or get_ex_hosts()[0]
        handshake = ex_handshake or get_ex_handshakes().get(ex, "login")
        std = TdxConnection(std_host, port=port, timeout=timeout)
        mac_conn = TdxConnection(mac, port=port, timeout=timeout)
        ex_conn = ExTdxConnection(ex, port=ex_port, timeout=timeout, handshake=handshake)
        await std.connect()
        await mac_conn.connect()
        await ex_conn.connect()
        return cls(std, mac_conn, ex_conn)

    async def close(self) -> None:
        for conn in (self._std, self._mac, self._ex):
            if conn is not None:
                await conn.close()

    async def __aenter__(self) -> "TdxSession":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def execute(self, cmd: BaseCommand[Any], *, channel: str | None = None) -> Any:
        """执行任意命令，按类型自动选通道（也可显式指定 ``channel``）。

        无缓存 / 无重试 / 无聚合：失败原样抛。
        """
        name = type(cmd).__name__
        spec = next((s for s in COMMANDS.values() if s.qualname == name), None)
        ch = channel or (spec.channel if spec else None)
        if ch is None:
            raise ValueError(f"未知命令 {name}，请显式传 channel='std'|'mac'|'ex'")
        conn = {"std": self._std, "mac": self._mac, "ex": self._ex}.get(ch)
        if conn is None:
            raise ValueError(f"通道 {ch!r} 不可用（connect 时未建立）")
        return await conn.execute(cmd)

    async def ex_setup(self) -> Any:
        """``ExSetupCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_proto import ExSetupCmd
        return await self.execute(ExSetupCmd())

    async def get_block_info(self, filename: str, start: int = 0, length: int = 0) -> Any:
        """``GetBlockInfoCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.std_ext import GetBlockInfoCmd
        return await self.execute(GetBlockInfoCmd(filename=filename, start=start, length=length))

    async def get_block_info_meta(self, filename: str) -> Any:
        """``GetBlockInfoMetaCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.std_ext import GetBlockInfoMetaCmd
        return await self.execute(GetBlockInfoMetaCmd(filename=filename))

    async def get_company_info_category(self, market: Market, code: str) -> Any:
        """``GetCompanyInfoCategoryCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.std_ext import GetCompanyInfoCategoryCmd
        return await self.execute(GetCompanyInfoCategoryCmd(market=market, code=code))

    async def get_company_info_content(self, market: Market, code: str, filename: str, offset: int = 0, length: int = 65535) -> Any:
        """``GetCompanyInfoContentCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.std_ext import GetCompanyInfoContentCmd
        return await self.execute(GetCompanyInfoContentCmd(market=market, code=code, filename=filename, offset=offset, length=length))

    async def get_ex_history_transaction_data(self, ymd: int, market: int, code: str, start: int = 0, count: int = 1800) -> Any:
        """``GetExHistoryTransactionDataCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_ext import GetExHistoryTransactionDataCmd
        return await self.execute(GetExHistoryTransactionDataCmd(ymd=ymd, market=market, code=code, start=start, count=count))

    async def get_ex_instrument_bars(self, market: int, code: str, category: int = 0, start: int = 0, count: int = 700) -> Any:
        """``GetExInstrumentBarsCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_proto import GetExInstrumentBarsCmd
        return await self.execute(GetExInstrumentBarsCmd(market=market, code=code, category=category, start=start, count=count))

    async def get_ex_instrument_count(self) -> Any:
        """``GetExInstrumentCountCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_ext import GetExInstrumentCountCmd
        return await self.execute(GetExInstrumentCountCmd())

    async def get_ex_instrument_info(self, market: int, start: int = 0, count: int = 100) -> Any:
        """``GetExInstrumentInfoCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_ext import GetExInstrumentInfoCmd
        return await self.execute(GetExInstrumentInfoCmd(market=market, start=start, count=count))

    async def get_ex_instrument_quote(self, market: int, code: str) -> Any:
        """``GetExInstrumentQuoteCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_proto import GetExInstrumentQuoteCmd
        return await self.execute(GetExInstrumentQuoteCmd(market=market, code=code))

    async def get_ex_transaction_data(self, market: int, code: str, start: int = 0, count: int = 1800) -> Any:
        """``GetExTransactionDataCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_ext import GetExTransactionDataCmd
        return await self.execute(GetExTransactionDataCmd(market=market, code=code, start=start, count=count))

    async def get_finance_info(self, market: int, code: str) -> Any:
        """``GetFinanceInfoCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.finance import GetFinanceInfoCmd
        return await self.execute(GetFinanceInfoCmd(market=market, code=code))

    async def get_history_minute_time_data(self, market: int, code: str, date: int) -> Any:
        """``GetHistoryMinuteTimeDataCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.minute import GetHistoryMinuteTimeDataCmd
        return await self.execute(GetHistoryMinuteTimeDataCmd(market=market, code=code, date=date))

    async def get_history_transaction_data(self, market: int, code: str, date: int, start: int, count: int = 800) -> Any:
        """``GetHistoryTransactionDataCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.transaction import GetHistoryTransactionDataCmd
        return await self.execute(GetHistoryTransactionDataCmd(market=market, code=code, date=date, start=start, count=count))

    async def get_index_bars(self) -> Any:
        """``GetIndexBarsCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.kline import GetIndexBarsCmd
        return await self.execute(GetIndexBarsCmd())

    async def get_markets(self) -> Any:
        """``GetMarketsCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_proto import GetMarketsCmd
        return await self.execute(GetMarketsCmd())

    async def get_report_file(self, filename: str, start: int = 0, length: int = 30000) -> Any:
        """``GetReportFileCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.std_ext import GetReportFileCmd
        return await self.execute(GetReportFileCmd(filename=filename, start=start, length=length))

    async def get_security_bars(self, market: int, code: str, category: KlinePeriod, start: int, count: int = 800) -> Any:
        """``GetSecurityBarsCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.kline import GetSecurityBarsCmd
        return await self.execute(GetSecurityBarsCmd(market=market, code=code, category=category, start=start, count=count))

    async def get_security_count(self, market: int) -> Any:
        """``GetSecurityCountCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.security_list import GetSecurityCountCmd
        return await self.execute(GetSecurityCountCmd(market=market))

    async def get_security_list(self, market: int, start: int) -> Any:
        """``GetSecurityListCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.security_list import GetSecurityListCmd
        return await self.execute(GetSecurityListCmd(market=market, start=start))

    async def get_security_quotes(self, stocks: list[tuple[int, str]]) -> Any:
        """``GetSecurityQuotesCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.quotes import GetSecurityQuotesCmd
        return await self.execute(GetSecurityQuotesCmd(stocks=stocks))

    async def get_transaction_data(self, market: int, code: str, start: int, count: int = 800) -> Any:
        """``GetTransactionDataCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.transaction import GetTransactionDataCmd
        return await self.execute(GetTransactionDataCmd(market=market, code=code, start=start, count=count))

    async def get_xdxr_info(self, market: int, code: str) -> Any:
        """``GetXdxrInfoCmd``（std 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.xdxr import GetXdxrInfoCmd
        return await self.execute(GetXdxrInfoCmd(market=market, code=code))

    async def mac_auction(self, market: int, code: str, start: int = 0, count: int = 100) -> Any:
        """``MacAuctionCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacAuctionCmd
        return await self.execute(MacAuctionCmd(market=market, code=code, start=start, count=count))

    async def mac_belong_board(self, market: int, code: str) -> Any:
        """``MacBelongBoardCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacBelongBoardCmd
        return await self.execute(MacBelongBoardCmd(market=market, code=code))

    async def mac_board_list(self, board_type: int = 0, start: int = 0, page_size: int = 150) -> Any:
        """``MacBoardListCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacBoardListCmd
        return await self.execute(MacBoardListCmd(board_type=board_type, start=start, page_size=page_size))

    async def mac_board_members_quotes(self, board_code: int, *, sort_type: int = 0, start: int = 0, page_size: int = 80, bits: list[int] | None = None) -> Any:
        """``MacBoardMembersQuotesCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacBoardMembersQuotesCmd
        return await self.execute(MacBoardMembersQuotesCmd(board_code=board_code, sort_type=sort_type, start=start, page_size=page_size, bits=bits))

    async def mac_capital_flow(self, market: int, code: str) -> Any:
        """``MacCapitalFlowCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacCapitalFlowCmd
        return await self.execute(MacCapitalFlowCmd(market=market, code=code))

    async def mac_chart_sampling(self, market: int, code: str) -> Any:
        """``MacChartSamplingCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacChartSamplingCmd
        return await self.execute(MacChartSamplingCmd(market=market, code=code))

    async def mac_file_download(self, filename: str, index: int, offset: int, size: int) -> Any:
        """``MacFileDownloadCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacFileDownloadCmd
        return await self.execute(MacFileDownloadCmd(filename=filename, index=index, offset=offset, size=size))

    async def mac_file_list(self, filename: str) -> Any:
        """``MacFileListCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacFileListCmd
        return await self.execute(MacFileListCmd(filename=filename))

    async def mac_goods_list(self, market: int, start: int = 0, count: int = 600) -> Any:
        """``MacGoodsListCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacGoodsListCmd
        return await self.execute(MacGoodsListCmd(market=market, start=start, count=count))

    async def mac_kline(self, market: int, code: str, period: KlinePeriod, adjust: Adjust, start: int, count: int = 700, times: int = 1) -> Any:
        """``MacKlineCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac import MacKlineCmd
        return await self.execute(MacKlineCmd(market=market, code=code, period=period, adjust=adjust, start=start, count=count, times=times))

    async def mac_kline_offset(self, offset: int = 0, count: int = 128000) -> Any:
        """``MacKlineOffsetCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacKlineOffsetCmd
        return await self.execute(MacKlineOffsetCmd(offset=offset, count=count))

    async def mac_server_info(self) -> Any:
        """``MacServerInfoCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacServerInfoCmd
        return await self.execute(MacServerInfoCmd())

    async def mac_symbol_info(self, market: int, code: str) -> Any:
        """``MacSymbolInfoCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacSymbolInfoCmd
        return await self.execute(MacSymbolInfoCmd(market=market, code=code))

    async def mac_symbol_quotes(self, stocks: list[tuple[int, str]], bits: list[int] | None = None) -> Any:
        """``MacSymbolQuotesCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacSymbolQuotesCmd
        return await self.execute(MacSymbolQuotesCmd(stocks=stocks, bits=bits))

    async def mac_tick_chart(self, market: int, code: str, date: int = 0) -> Any:
        """``MacTickChartCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_tick import MacTickChartCmd
        return await self.execute(MacTickChartCmd(market=market, code=code, date=date))

    async def mac_transaction(self, market: int, code: str, ymd: int, start: int, count: int = 1000) -> Any:
        """``MacTransactionCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.transaction import MacTransactionCmd
        return await self.execute(MacTransactionCmd(market=market, code=code, ymd=ymd, start=start, count=count))

    async def mac_unusual(self, market: int, start: int = 0, count: int = 600) -> Any:
        """``MacUnusualCmd``（mac 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.mac_ext import MacUnusualCmd
        return await self.execute(MacUnusualCmd(market=market, start=start, count=count))

    async def symbol_tick_chart(self, market: int, code: str, ymd: int = 0) -> Any:
        """``SymbolTickChartCmd``（ex 通道）1:1 直通，无缓存/重试/聚合。"""
        from ..protocol.commands.ex_ext import SymbolTickChartCmd
        return await self.execute(SymbolTickChartCmd(market=market, code=code, ymd=ymd))
