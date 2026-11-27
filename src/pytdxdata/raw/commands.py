"""41 个 Cmd 的注册表：方法名 → (命令类, 通道, 构造签名)。

由 M1 黄金样本 manifest（cmd/channel）+ 命令类 ``__init__`` 生成，是 raw 层
与字段字典、文档的共同真源。新增命令必须同步三处。
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ["COMMANDS", "CommandSpec"]


@dataclass(frozen=True, slots=True)
class CommandSpec:
    method: str
    qualname: str
    module: str
    channel: str
    signature: str


COMMANDS: dict[str, CommandSpec] = {
    "ex_setup": CommandSpec("ex_setup", "ExSetupCmd", "ex_proto", "ex", "()"),
    "get_block_info": CommandSpec("get_block_info", "GetBlockInfoCmd", "std_ext", "std", "(filename: str, start: int = 0, length: int = 0)"),
    "get_block_info_meta": CommandSpec("get_block_info_meta", "GetBlockInfoMetaCmd", "std_ext", "std", "(filename: str)"),
    "get_company_info_category": CommandSpec("get_company_info_category", "GetCompanyInfoCategoryCmd", "std_ext", "std", "(market: Market, code: str)"),
    "get_company_info_content": CommandSpec("get_company_info_content", "GetCompanyInfoContentCmd", "std_ext", "std", "(market: Market, code: str, filename: str, offset: int = 0, length: int = 65535)"),
    "get_ex_history_transaction_data": CommandSpec("get_ex_history_transaction_data", "GetExHistoryTransactionDataCmd", "ex_ext", "ex", "(ymd: int, market: int, code: str, start: int = 0, count: int = 1800)"),
    "get_ex_instrument_bars": CommandSpec("get_ex_instrument_bars", "GetExInstrumentBarsCmd", "ex_proto", "ex", "(market: int, code: str, category: int = 0, start: int = 0, count: int = 700)"),
    "get_ex_instrument_count": CommandSpec("get_ex_instrument_count", "GetExInstrumentCountCmd", "ex_ext", "ex", "()"),
    "get_ex_instrument_info": CommandSpec("get_ex_instrument_info", "GetExInstrumentInfoCmd", "ex_ext", "ex", "(market: int, start: int = 0, count: int = 100)"),
    "get_ex_instrument_quote": CommandSpec("get_ex_instrument_quote", "GetExInstrumentQuoteCmd", "ex_proto", "ex", "(market: int, code: str)"),
    "get_ex_transaction_data": CommandSpec("get_ex_transaction_data", "GetExTransactionDataCmd", "ex_ext", "ex", "(market: int, code: str, start: int = 0, count: int = 1800)"),
    "get_finance_info": CommandSpec("get_finance_info", "GetFinanceInfoCmd", "finance", "std", "(market: int, code: str)"),
    "get_history_minute_time_data": CommandSpec("get_history_minute_time_data", "GetHistoryMinuteTimeDataCmd", "minute", "std", "(market: int, code: str, date: int)"),
    "get_history_transaction_data": CommandSpec("get_history_transaction_data", "GetHistoryTransactionDataCmd", "transaction", "std", "(market: int, code: str, date: int, start: int, count: int = 800)"),
    "get_index_bars": CommandSpec("get_index_bars", "GetIndexBarsCmd", "kline", "std", "()"),
    "get_markets": CommandSpec("get_markets", "GetMarketsCmd", "ex_proto", "ex", "()"),
    "get_report_file": CommandSpec("get_report_file", "GetReportFileCmd", "std_ext", "std", "(filename: str, start: int = 0, length: int = 30000)"),
    "get_security_bars": CommandSpec("get_security_bars", "GetSecurityBarsCmd", "kline", "std", "(market: int, code: str, category: KlinePeriod, start: int, count: int = 800)"),
    "get_security_count": CommandSpec("get_security_count", "GetSecurityCountCmd", "security_list", "std", "(market: int)"),
    "get_security_list": CommandSpec("get_security_list", "GetSecurityListCmd", "security_list", "std", "(market: int, start: int)"),
    "get_security_quotes": CommandSpec("get_security_quotes", "GetSecurityQuotesCmd", "quotes", "std", "(stocks: list[tuple[int, str]])"),
    "get_transaction_data": CommandSpec("get_transaction_data", "GetTransactionDataCmd", "transaction", "std", "(market: int, code: str, start: int, count: int = 800)"),
    "get_xdxr_info": CommandSpec("get_xdxr_info", "GetXdxrInfoCmd", "xdxr", "std", "(market: int, code: str)"),
    "mac_auction": CommandSpec("mac_auction", "MacAuctionCmd", "mac_ext", "mac", "(market: int, code: str, start: int = 0, count: int = 100)"),
    "mac_belong_board": CommandSpec("mac_belong_board", "MacBelongBoardCmd", "mac_ext", "mac", "(market: int, code: str)"),
    "mac_board_list": CommandSpec("mac_board_list", "MacBoardListCmd", "mac_ext", "mac", "(board_type: int = 0, start: int = 0, page_size: int = 150)"),
    "mac_board_members_quotes": CommandSpec("mac_board_members_quotes", "MacBoardMembersQuotesCmd", "mac_ext", "mac", "(board_code: int, *, sort_type: int = 0, start: int = 0, page_size: int = 80, bits: list[int] | None = None)"),
    "mac_capital_flow": CommandSpec("mac_capital_flow", "MacCapitalFlowCmd", "mac_ext", "mac", "(market: int, code: str)"),
    "mac_chart_sampling": CommandSpec("mac_chart_sampling", "MacChartSamplingCmd", "mac_ext", "ex", "(market: int, code: str)"),
    "mac_file_download": CommandSpec("mac_file_download", "MacFileDownloadCmd", "mac_ext", "mac", "(filename: str, index: int, offset: int, size: int)"),
    "mac_file_list": CommandSpec("mac_file_list", "MacFileListCmd", "mac_ext", "mac", "(filename: str)"),
    "mac_goods_list": CommandSpec("mac_goods_list", "MacGoodsListCmd", "mac_ext", "ex", "(market: int, start: int = 0, count: int = 600)"),
    "mac_kline": CommandSpec("mac_kline", "MacKlineCmd", "mac", "mac", "(market: int, code: str, period: KlinePeriod, adjust: Adjust, start: int, count: int = 700, times: int = 1)"),
    "mac_kline_offset": CommandSpec("mac_kline_offset", "MacKlineOffsetCmd", "mac_ext", "mac", "(offset: int = 0, count: int = 128000)"),
    "mac_server_info": CommandSpec("mac_server_info", "MacServerInfoCmd", "mac_ext", "mac", "()"),
    "mac_symbol_info": CommandSpec("mac_symbol_info", "MacSymbolInfoCmd", "mac_ext", "mac", "(market: int, code: str)"),
    "mac_symbol_quotes": CommandSpec("mac_symbol_quotes", "MacSymbolQuotesCmd", "mac_ext", "mac", "(stocks: list[tuple[int, str]], bits: list[int] | None = None)"),
    "mac_tick_chart": CommandSpec("mac_tick_chart", "MacTickChartCmd", "mac_tick", "mac", "(market: int, code: str, date: int = 0)"),
    "mac_transaction": CommandSpec("mac_transaction", "MacTransactionCmd", "transaction", "mac", "(market: int, code: str, ymd: int, start: int, count: int = 1000)"),
    "mac_unusual": CommandSpec("mac_unusual", "MacUnusualCmd", "mac_ext", "mac", "(market: int, start: int = 0, count: int = 600)"),
    "symbol_tick_chart": CommandSpec("symbol_tick_chart", "SymbolTickChartCmd", "ex_ext", "ex", "(market: int, code: str, ymd: int = 0)"),
}
