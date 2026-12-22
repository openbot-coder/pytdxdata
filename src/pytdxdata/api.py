"""统一对外接口 TdxData。

对外只暴露「**一个数据类型 = 一个方法**」：跨市场（A股/港股/美股/期货/期权）与
跨通道（标准 / MAC / EX）由内部自动选路、自动分批、自动分页，标的统一用字符串
写法（``sz000001`` / ``hk00700`` / ``cffex:IFL0``，裸 6 位数字=沪市指数）。

用法::

    async with TdxData() as td:
        # 一次拿到 A股 + 港股 + 美股 的报价（内部按通道分组并发）
        quotes = await td.get_quotes(["sz000001", "hk00700", "usAAPL"])
        # 日K线（自动判指数、自动复权选路、自动并发分页）
        bars = await td.get_bars(["sz000001", "hk00700"], KlinePeriod.DAY, count=240)
        # 逐笔成交 / 分时
        ticks = await td.get_ticks("sz000001", date=20260811)
        minutes = await td.get_minutes("sz000001")

旧的分裂接口（``get_kline`` / ``get_transaction`` 等 51 个）保留为 deprecated
别名，见文件末尾，1.0 移除。
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import warnings
from collections import deque
from collections.abc import Callable
from datetime import date as _date, datetime, timedelta
from pathlib import Path
from typing import Sequence

from . import decimal_sync
from .cache.key import CacheKey
from .codec.payload import pack_payload, unpack_payload
from .config import EX_HANDSHAKES, get_ex_hosts, get_mac_hosts, get_standard_hosts
from .frames import framed, get_backend, to_frame
from .models import (
    Adjust,
    AuctionItem,
    BelongBoard,
    BoardInfo,
    CapitalFlow,
    ExMarket,
    FinanceRecord,
    FinancialFileInfo,
    FinancialRecord,
    IndicatorSet,
    IndexTradeStats,
    IndustryInfo,
    KlinePeriod,
    Market,
    MemberQuote,
    MinuteBar,
    MinuteTradeStat,
    SecurityBar,
    SecurityInfo,
    SecurityQuote,
    ServerInfo,
    SymbolSnapshot,
    TdxBlock,
    TransactionRecord,
    UnusualItem,
    XdxrRecord,
)
from .pool.ex_pool import ExPool
from .pool.health import HealthEngine
from .pool.pool import DynamicPool, PoolTimeoutError
from .protocol.commands import (
    GetFinanceInfoCmd,
    GetIndexBarsCmd,
    GetSecurityBarsCmd,
    GetSecurityCountCmd,
    GetSecurityListCmd,
    GetSecurityQuotesCmd,
    GetXdxrInfoCmd,
    KLINE_PAGE,
    LIST_PAGE,
    MacKlineCmd,
    MacTransactionCmd,
    MAX_QUOTES,
    TdxDecodeError,
)
from .protocol.commands.ex_ext import (
    GetExHistoryTransactionDataCmd,
    GetExInstrumentCountCmd,
    GetExInstrumentInfoCmd,
    GetExTransactionDataCmd,
    SymbolTickChartCmd,
)
from .protocol.commands.ex_proto import (
    GetExInstrumentBarsCmd,
    GetExInstrumentQuoteCmd,
)
from .protocol.commands.mac_ext import (
    MacAuctionCmd,
    MacBelongBoardCmd,
    MacBoardListCmd,
    MacBoardMembersQuotesCmd,
    MacCapitalFlowCmd,
    MacChartSamplingCmd,
    MacFileDownloadCmd,
    MacFileListCmd,
    MacKlineOffsetCmd,
    MacServerInfoCmd,
    MacSymbolInfoCmd,
    MacSymbolQuotesCmd,
    MacUnusualCmd,
)
from .protocol.commands.mac_tick import MacTickChartCmd
from .protocol.commands.std_ext import (
    GetBlockInfoCmd,
    GetBlockInfoMetaCmd,
    GetCompanyInfoCategoryCmd,
    GetCompanyInfoContentCmd,
    GetReportFileCmd,
    MarketStat,
    compute_price_limits,
)
from .router import route_for
from .scheduler.paginator import PageSpec, Paginator
from .symbols import (
    Symbol,
    format_symbol,
    is_cn_index,
    market_name,
    market_targets,
    parse_market,
    parse_symbol,
    parse_symbols,
)

log = logging.getLogger(__name__)

# 按K线周期预估最大条数上界（用于日期二分查找的初始上界）
# 日K：约30年 × 250天；分钟K：约3年 × 250天 × 对应倍数
_KLINE_MAX_BARS: dict[KlinePeriod, int] = {
    KlinePeriod.MIN_1: 200_000,
    KlinePeriod.MIN_5: 60_000,
    KlinePeriod.MIN_15: 25_000,
    KlinePeriod.MIN_30: 15_000,
    KlinePeriod.MIN_60: 10_000,
    KlinePeriod.DAY: 10_000,
    KlinePeriod.WEEK: 2_000,
    KlinePeriod.MONTH: 500,
}

# 每交易日大约多少根（倒推时按时间跨度估要拉多少，估小了会多跑一轮）
_BARS_PER_DAY: dict[KlinePeriod, float] = {
    KlinePeriod.MIN_1: 240,
    KlinePeriod.MIN_5: 48,
    KlinePeriod.MIN_15: 16,
    KlinePeriod.MIN_30: 8,
    KlinePeriod.MIN_60: 4,
    KlinePeriod.DAY: 1,
    KlinePeriod.WEEK: 0.2,
    KlinePeriod.MONTH: 0.05,
}
_BACKTRACK_MIN_BARS = 240      # 倒推起始根数：一天 1 分钟正好 240，一次命中
_BACKTRACK_MAX_BARS = 20_000   # 单次别拉太多；超了回落到二分
_BACKTRACK_ROUNDS = 5          # 最多放大 5 轮（240→7680）
_BACKTRACK_GRACE = timedelta(days=10)   # 右端离最新多远还算「贴着最新」（覆盖长假）

# 一根K线跨多长时间。K线时间戳标的是**该周期的结束时刻**，所以最新一根可能
# 比 datetime.now() 略大（14:29 那根此刻还在走）——判断「右端贴最新」要给这个容差。
_BAR_SPAN: dict[KlinePeriod, timedelta] = {
    KlinePeriod.MIN_1: timedelta(minutes=1),
    KlinePeriod.MIN_5: timedelta(minutes=5),
    KlinePeriod.MIN_15: timedelta(minutes=15),
    KlinePeriod.MIN_30: timedelta(minutes=30),
    KlinePeriod.MIN_60: timedelta(hours=1),
    KlinePeriod.DAY: timedelta(days=1),
    KlinePeriod.WEEK: timedelta(days=7),
    KlinePeriod.MONTH: timedelta(days=31),
}

# ---- K线批量流水线（get_bars 多标的路径）----
# 单只K线是「一请求一标的」，全市场 5,000 只就是 5,000 次往返。实测单连接
# 串行 33ms/只 ≈ 1 个 RTT，**瓶颈是往返不是带宽**；同连接连续下发 pipe 条请求
# （协议帧自描述 + 服务器按序应答）能把往返折叠掉。实测 24 台 × 8 流水：
# 全市场 1 分钟K线取当天 43.6s → 5.1s。
_BULK_MIN_SYMS = 16       # 低于此数量走逐只路径（流水线收益抵不过批量开销）
_BULK_PIPE_MIN = 8        # 自适应深度下限
_BULK_PIPE_MAX = 32       # 自适应深度上限（再深服务器会攒够一批才回，反而慢）
_BULK_MAX_COUNT = 700     # MAC 单请求返回上限；超过只能逐只分页
# 最多用几台服务器：池里 24 台全用反而更慢 —— 慢节点会成为长尾（最长的那台
# 拖住整轮），实测 count=2 全市场 24 台 2.95s / 只取最快 12 台 1.45s。
_BULK_MAX_CONNS = 12
# 流水线失败的一批最多回队几次。回队 = 交给**其它健康连接**立刻接手；
# 上限保证全节点失联时不会无限打转，超限后落到尾部并发兜底。
_BULK_MAX_RETRY = 2
# 交易时段（分钟）：上午 9:30-11:30、下午 13:00-15:00，共 240 分钟
_AM_OPEN, _AM_CLOSE = 9 * 60 + 30, 11 * 60 + 30
_PM_OPEN, _PM_CLOSE = 13 * 60, 15 * 60

# 自定义字段报价（0x122B/0x122C）基础字段位：昨收/开/高/低/现价/量/量比/额
_QUOTE_BITS = [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07]
_QUOTE_PAGE = 80          # 0x122B/0x122C 单次上限 80 只
_QUOTE_PIPE_CHUNK = 3     # 单连接流水线一次取几片（实测 3 片 + 每台 2 连接最稳）
_EX_PAGE = 1000           # EX 商品列表单页
_TICK_PAGE = 1000         # MAC 逐笔单页
_EX_TICK_PAGE = 1800      # 港股逐笔单页
_ALL_PAGES_CAP = 50       # count=None（全量）时的翻页上限
# 集合竞价**委托**记录标记（0x122F 第 5 字段）。不是成交，见 _ticks_one 注释。
_BS_AUCTION_ORDER = 8
# 证券清单（0x053E）拿不到的市场。实测 27 台标准主机对 market=2（北交所）**全部
# 不响应**（26 台 6s 无回包、1 台立刻拒连），而同 market 的 0x053D 数量接口正常
# （返回 389）。故清单直接返回空，避免每次调用白等数秒再抛 ConnectionError。
# 北交所**标的本身没问题**：报价/K线/逐笔用 ``bj920992`` 这类代码都正常。
_LIST_UNSUPPORTED_MARKETS = frozenset({int(Market.BJ)})
_list_unsupported_warned: set[int] = set()   # 同一市场只 WARNING 一次

# 港股系市场：逐笔走 EX 专用 16B 协议（0x23FC/0x2406），其余扩展市场走 MAC 0x122F
_HK_MARKETS = frozenset({27, 31, 48, 49, 71, 98})


def _elapsed_trading_minutes(now: datetime) -> int:
    """今天到现在为止已过去的**交易分钟数**（0~240）。

    只按钟点算，不区分节假日（非交易日时区间裁剪会把这些根全滤掉，不影响正确性）；
    盘中调用是常态，10:00 只需 30 根而不是 240 根 —— 数据量直接差 8 倍。
    """
    m = now.hour * 60 + now.minute
    if m < _AM_OPEN:
        return 0
    if m <= _AM_CLOSE:
        return m - _AM_OPEN
    if m < _PM_OPEN:
        return 120                      # 午休：上午已走完
    if m <= _PM_CLOSE:
        return 120 + (m - _PM_OPEN)
    return 240                          # 收盘后


def _bars_for_range(period: KlinePeriod, start_dt: datetime,
                    now: datetime) -> int:
    """估算「从 ``start_dt`` 到最新」需要拉多少根（倒推初值）。"""
    per_day = _BARS_PER_DAY.get(period, 1)
    if start_dt.date() == now.date():
        # 当天：按已过交易分钟数折算，别把一整天都拉下来（10:00 只需 30 根而非 240）
        frac = _elapsed_trading_minutes(now) / 240
        return max(1, int(per_day * frac) + 5)
    days = max(0.0, (now - start_dt).total_seconds() / 86400.0)
    return max(1, int(days * per_day * 1.6))


def _auto_pipeline(count: int, pipeline: int | None) -> int:
    """流水深度：默认按「在途字节数 ≈60KB」自适应，夹在 8~32。

    轮数 = 请求数 / (连接数 × 深度)，深度越深往返折叠得越彻底；但请求太深时
    服务器会把整批处理完才回，实测 24 台 depth=64 反而比 8 慢一倍（5.79s vs 2.95s）。
    每根的应答固定 32 字节，所以「取 240 根」天然只用得着浅流水，
    「只取最新 2 根」则要用满深流水。
    """
    if pipeline is not None:
        return max(2, int(pipeline))
    per_req = max(1, count * 32 + 33)
    return max(_BULK_PIPE_MIN, min(_BULK_PIPE_MAX, 60_000 // per_req))


def _norm_range(start_date, end_date) -> tuple[datetime | None, datetime | None]:
    """日期参数归一化：``date`` → 当日 00:00 / 23:59:59.999999。"""
    start_dt = None
    if start_date is not None:
        start_dt = (start_date if isinstance(start_date, datetime)
                    else datetime.combine(start_date, datetime.min.time()))
    end_dt = None
    if end_date is not None:
        end_dt = (end_date if isinstance(end_date, datetime)
                  else datetime.combine(end_date, datetime.max.time()))
        if end_dt.time() == datetime.min.time():
            end_dt = end_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    return start_dt, end_dt


def _fields_tag(bits: Sequence[int] | None) -> str:
    """字段位集合 -> 缓存键片段。"""
    if not bits:
        return ""
    return ",".join("%02x" % int(b) for b in sorted(bits))


def _bit(fields: dict[str, float], bit: int) -> float:
    """取字段位值（协议层键形如 ``"0x7"``）。"""
    return float(fields.get(hex(bit), 0.0))


# 可能带盘口的 EX 市场（期货/期权/外汇/贵金属类）——0x23FA 只对这类标的逐个补盘口。
# 股票/指数类（hk/us/hk_index 等）0x23FA 盘口恒为 0（实测），不浪费往返。
_EX_ORDERBOOK_MARKETS: frozenset[int] = frozenset({
    int(m) for m in (
        ExMarket.ZZ_FUTURES_OPTION, ExMarket.DL_FUTURES_OPTION,
        ExMarket.SH_FUTURES_OPTION, ExMarket.CFFEX_OPTION,
        ExMarket.SH_STOCK_OPTION, ExMarket.SZ_STOCK_OPTION,
        ExMarket.BASIC_FX, ExMarket.CROSS_FX,
        ExMarket.COMEX_FUTURES, ExMarket.NYMEX_FUTURES, ExMarket.CBOT_FUTURES,
        ExMarket.HK_FINANCIAL_FUTURES, ExMarket.HK_FINANCIAL_OPTIONS,
        ExMarket.HK_STOCK_FUTURES, ExMarket.HK_STOCK_OPTIONS,
        ExMarket.ZZ_FUTURES, ExMarket.DL_FUTURES, ExMarket.SH_FUTURES,
        ExMarket.SH_GOLD, ExMarket.CFFEX_FUTURES,
        ExMarket.FUTURES_INDEX, ExMarket.MAIN_FUTURES_CONTRACT,
        ExMarket.GZ_ARBITRAGE_FUTURES, ExMarket.GZ_FUTURES, ExMarket.GZ_OPTIONS,
    )
})


async def _fill_ex_orderbook(api: "TdxData", quotes: list[SecurityQuote]) -> None:
    """对期货/期权类 EX 报价逐个发 0x23FA，把盘口合并进 ``bid``/``ask``（就地修改）。

    0x23FA 是单标的命令（无批量形态）；无盘口或命令失败时保持空列表静默跳过，
    不让盘口缺失拖垮整个报价批量。
    """
    targets = [q for q in quotes if int(q.market) in _EX_ORDERBOOK_MARKETS]
    if not targets:
        return
    for q in targets:
        try:
            row = await api._execute_ex(GetExInstrumentQuoteCmd(int(q.market), q.code))
        except Exception:
            continue
        if isinstance(row, dict) and (row.get("bid") or row.get("ask")):
            bid = row.get("bid") or []
            ask = row.get("ask") or []
            q.bid = list(bid)
            q.ask = list(ask)


def _quote_from_member(mq: MemberQuote) -> SecurityQuote:
    """协议层 MemberQuote -> 统一 SecurityQuote（基础字段位进属性，其余留在 fields）。

    A股标准通道没有名称与自定义字段位，港股/美股/期货只有 0x122B —— 本条把
    「有名字+有字段位」的那条路归一成同一个模型。
    """
    f = dict(mq.fields)
    market = int(mq.market)
    return SecurityQuote(
        market=market,
        code=mq.code,
        symbol=format_symbol(market, mq.code),
        name=mq.name,
        price=_bit(f, 0x04),
        pre_close=_bit(f, 0x00),
        open=_bit(f, 0x01),
        high=_bit(f, 0x02),
        low=_bit(f, 0x03),
        vol=_bit(f, 0x05),
        amount=_bit(f, 0x07),
        s_vol=0.0,
        b_vol=0.0,
        fields=f,
    )


def _reject_ex(symbols: Sequence[Symbol], what: str) -> None:
    """只有 A股有数据的接口：遇到扩展市场标的直接报错，避免静默返回空。"""
    bad = [s.text for s in symbols if s.is_ex]
    if bad:
        raise ValueError(
            f"{what} 仅支持 A股（深/沪/北），不支持扩展市场标的: {', '.join(bad)}"
        )


def _deprecated(old: str, new: str) -> None:
    warnings.warn(
        f"{old} 已废弃，请改用 {new}（参数写法见 CHANGELOG 迁移表）",
        DeprecationWarning,
        stacklevel=3,
    )


def _today_ymd() -> int:
    d = _date.today()
    return d.year * 10000 + d.month * 100 + d.day


class TdxData:
    """通达信行情数据统一入口。

    标的一律用字符串（见 :mod:`pytdxdata.symbols`）；方法名与方法数只按数据类型分，
    不再按通道/市场分。旧的按通道分裂的方法保留为 deprecated 别名。
    """

    def __init__(
        self,
        *,
        standard_servers: Sequence[str] | None = None,
        mac_servers: Sequence[str] | None = None,
        ex_servers: Sequence[str] | None = None,
        port: int = 7709,
        timeout: float = 3.0,
        cache_dir: str | Path | None = None,
        default_adjust: Adjust = Adjust.NONE,
        max_inflight: int = 64,
        pool_min: int = 3,
        pool_max: int = 24,
        mac_pool_cap: int = 4,
        std_pool_cap: int = 4,
        ex_pool_cap: int = 2,
        df: str | None = None,
    ) -> None:
        # df=None（默认）保持 0.6.x 的行为：表格型方法一律返回 list[dataclass]。
        # df="polars" / df="pandas" 时这些方法直接返回对应后端的 DataFrame。
        # 这里早失败一次：名字非法抛 ValueError，包没装抛 FrameBackendError（带安装命令）。
        if df is not None:
            get_backend(df)
        self._df_backend = df

        # K线偏移方向是**通道级属性**（不是每只标的的属性），首次探测后实例内复用：
        # 全市场 5,000 只各探 2 次往返 = 上万次请求，纯属浪费。
        self._kline_dir_cache: dict[str, bool] = {}

        self.port = port
        self.timeout = timeout
        self.default_adjust = default_adjust
        self.mac_pool_cap = mac_pool_cap
        self.ex_pool_cap = ex_pool_cap
        self._std_servers = list(standard_servers or get_standard_hosts())
        self._mac_servers = list(mac_servers or get_mac_hosts())
        self._ex_servers = list(ex_servers or get_ex_hosts())
        self._cache_dir = Path(cache_dir) if cache_dir else None

        # 双池 + 缓存
        self._std_pool = DynamicPool(
            self._std_servers, port=port, timeout=timeout,
            min_size=pool_min, max_size=pool_max,
            per_server_cap=std_pool_cap,
            health=HealthEngine(),
        )
        # 单连接约束下：MAC 并发上限 = MAC 服务器数（每服务器1连接），
        # 故池上限取 pool_max 与服务器数的较大者，确保用满所有可用 MAC 节点。
        mac_cap = max(pool_max, len(self._mac_servers))
        self._mac_pool = DynamicPool(
            self._mac_servers, port=port, timeout=timeout,
            min_size=min(pool_min, len(self._mac_servers) or 1),
            max_size=mac_cap,
            per_server_cap=mac_pool_cap,
            health=HealthEngine(),
            probe_factory=lambda: MacKlineCmd(1, "600000", KlinePeriod.DAY, Adjust.NONE, 0, 100),
        )
        # EX扩展市场池（港股/期货/美股，端口7727；MAC EX login + pytdx EX setup 混合）
        # 单服务器场景（测速缓存收缩后仅 1 台）下，有效并发 = 服务器数 × ex_pool_cap，
        # 默认 cap=2 保证至少 2 并发；acquire 有 Condition 背压等待，不再快速失败。
        self._ex_pool = ExPool(self._ex_servers, timeout=timeout,
                                min_size=min(pool_min, 2), max_size=min(pool_max, 6),
                                per_server_cap=ex_pool_cap,
                                handshake_map=EX_HANDSHAKES)
        # 缓存后端：有 Rust _core 扩展 → NativeCache（编排在 Rust），
        # 否则回退纯 Python CacheManager；12 个 get_or_fetch 调用点签名不变。
        from .cache.native_adapter import make_cache
        self._cache = make_cache(self._cache_dir, max_inflight=max_inflight)
        self._paginator_std = Paginator(self._std_pool)
        self._paginator_mac = Paginator(self._mac_pool)
        self._started = False
        self._decimal_task: asyncio.Task | None = None

    async def start(self) -> None:
        await self._std_pool.start()
        await self._mac_pool.start()
        await self._ex_pool.start()
        await self._cache.start()
        self._started = True
        # 权威价格小数位表：当日缓存命中则同步装表（无网络），否则挂后台同步。
        # 不阻塞 start()，失败静默退回静态前缀规则。
        self._decimal_task = decimal_sync.schedule(self)

    async def close(self) -> None:
        await decimal_sync.cancel(self._decimal_task)
        self._decimal_task = None
        await self._std_pool.close()
        await self._mac_pool.close()
        await self._ex_pool.close()
        await self._cache.close()
        self._started = False

    async def to_arrow(self, data: object, *, model: str | None = None) -> object:
        """把任意表格型返回值转成 Arrow Table（需要 ``pyarrow``，零依赖主包不含）。

        字段口径与 :attr:`df` 的 DataFrame 转换完全一致（共用 ``frames`` 列计划），
        字段单位/标度/语义见 :mod:`pytdxdata.fields`。写 parquet 请优先用
        :meth:`to_parquet`：报价走 Rust 类型化路径，不需要 ``pyarrow``。

        :raises FrameBackendError: 未安装 ``pyarrow``。
        """
        try:
            import pyarrow as pa  # type: ignore[import-not-found]
        except ImportError as exc:
            from .frames import FrameBackendError
            raise FrameBackendError("pyarrow") from exc
        frame = to_frame(data, backend="polars", model=model)
        return pa.Table.from_pandas(frame.to_pandas()) if hasattr(frame, "to_pandas") else pa.Table.from_pylist(frame)

    async def to_parquet(self, data: object, path: str | Path, *,
                         model: str | None = None) -> object:
        """把表格型返回值直接写成 parquet 文件，返回写出的路径。

        ``path`` 支持 ``str`` / ``Path``；父目录不存在时自动创建。字段 metadata
        由 :mod:`pytdxdata.fields` 的字典提供（与 Rust ``tdx-format`` 同源）。

        报价列表（``SecurityQuote``）走 Rust 类型化路径，**不需要 pyarrow**；
        其余模型暂走 ``frames`` 列计划 + pyarrow（Rust 通用展开的列名与之不同，
        迁移前必须 bump ``tdx.schema.version``）。
        """
        from . import _native
        from .models import SecurityQuote

        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        rows = data if isinstance(data, list) else [data]
        if _native.HAS_NATIVE and rows and isinstance(rows[0], SecurityQuote):
            _native.to_parquet(rows, dest, cmd="GetSecurityQuotesCmd")
            return dest

        table = await self.to_arrow(data, model=model)
        import pyarrow.parquet as pq  # type: ignore[import-not-found]
        pq.write_table(table, dest)
        return dest

    async def __aenter__(self) -> "TdxData":
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    # ================================================================== #
    # 一、标的清单
    # ================================================================== #

    @framed
    async def get_universe(self, market: str | None = None) -> list[SecurityInfo]:
        """标的清单（A股证券列表 + 扩展市场商品列表），一次覆盖所有市场。

        参数:
            market: 市场选择器 —— ``None``/``"all"``=全部市场；``"sz"/"sh"/"bj"``=A股某市；
                    ``"hk"/"us"/"cffex"/"zz"/"dl"/"shf"/"gz"``=扩展市场（也可用完整枚举名，
                    如 ``"hk_gem"``）。

        返回:
            ``list[SecurityInfo]``，每条带 ``symbol`` 规范化标的串与 ``kind`` 分类描述。
            EX 通道无昨收/单位，对应字段为 0。

        注意:
            **北交所（``"bj"``）清单返回空列表**：清单命令 0x053E 对 market=2
            在所有实测服务器上都不响应（27 台全测），协议层根本拿不到。
            但北交所**标的本身可用** —— 报价/K线/逐笔直接传 ``bj920992`` 这类代码
            都正常，只是无法枚举全量代码。``market="all"`` 时该市场被跳过，不会报错。
        """
        out: list[SecurityInfo] = []
        ex_items: list[SecurityInfo] | None = None
        for mkt, channel in market_targets(market):
            if channel == "ex":
                # EX 全量只取一次：命中缓存也要反序列化 10 万条（~200ms），
                # 十几个 EX 市场各来一次纯属白烧。
                if ex_items is None:
                    ex_items = await self._ex_all()
                out.extend(it for it in ex_items if it.market == mkt)
            else:
                out.extend(await self._universe_cn(mkt))
        return out

    async def sync_decimal_points(self, markets: Sequence[str] = ("sh", "sz")
                                  ) -> dict[str, int]:
        """从证券清单同步**权威价格小数位表**，返回统计。

        报价接口返回的是整数，真实价格 = ``整数 / 10**小数位``。小数位不随报价下发，
        但证券清单接口自带权威值 ``SecurityInfo.decimal_point`` —— 本方法把它灌进
        :func:`~pytdxdata.protocol.commands.quotes.price_decimal_digits` 使用的运行时表，
        从此价格标度不再依赖硬编码前缀规则（新增代码段也不会算错）。

        ``start()`` 已自动处理：当日缓存命中就直接装表，否则挂后台同步，**不用手动调**。
        这个方法用于「立刻要权威表」「排障时强制刷新」。

        参数:
            markets: 拉哪些市场，默认 ``("sh", "sz")``。证券清单走 ``get_universe``，
                其本身已有缓存层，重复调用只花一次网络。

        返回:
            ``{"prefixes", "codes", "mixed_prefixes", "stock"}`` —— 已覆盖的三位前缀数、
            例外代码数、出现混合小数位的前缀数、总条目数。
            ``mixed_prefixes`` > 0 说明某段代码混用了不同小数位（已自动退化为逐代码查表）。

        用法::

            async with TdxData() as td:
                print(await td.sync_decimal_points())   # {'prefixes': 300+, 'codes': 0, ...}
                q = await td.get_quotes("sh019742")     # 110.228（4 位小数）
        """
        return await decimal_sync.refresh(self, tuple(markets))

    async def decimal_point_status(self) -> dict:
        """权威小数位表当前状态（``source`` / ``stock`` / ``syncing`` 等，排障用）。"""
        return decimal_sync.status()

    async def _universe_cn(self, market: int) -> list[SecurityInfo]:
        if market in _LIST_UNSUPPORTED_MARKETS:
            if market not in _list_unsupported_warned:
                _list_unsupported_warned.add(market)
                log.warning(
                    "市场 %s 的证券清单接口协议不支持（0x053E 无响应），返回空列表；"
                    "该市场标的的报价/K线/逐笔不受影响", market)
            return []

        key = CacheKey("list", market)

        async def fetch() -> bytes:
            total = await self._security_count(market)

            def make_cmd(s: int, c: int):
                return GetSecurityListCmd(market, s)

            spec = PageSpec(page_size=LIST_PAGE, total=total, stop_when_short=True)
            items = await self._fetch_paginated_list(
                "standard", make_cmd, spec,
                concurrency=min(self._std_pool.max_size, 8))
            for it in items:
                it.symbol = format_symbol(it.market, it.code)
            return pack_payload(items)

        return unpack_payload(await self._cache.get_or_fetch(key, fetch))

    async def _ex_all(self) -> list[SecurityInfo]:
        """扩展市场全量商品（一次拉全，缓存1天；按市场过滤在内存里做）。"""
        from .protocol.commands.ex_ext import (
            GetExInstrumentCountCmd,
            GetExInstrumentInfoCmd,
        )
        key = CacheKey("list", None, extra="ex")

        async def fetch() -> bytes:
            total = int(await self._execute_ex(GetExInstrumentCountCmd()))
            starts = list(range(0, total, _EX_PAGE))
            sem = asyncio.Semaphore(8)   # 实测 8 页并发 292ms（串行 110 页 ~4s）

            async def one(pos: int) -> list[dict]:
                async with sem:
                    return await self._execute_ex(
                        GetExInstrumentInfoCmd(0, pos, _EX_PAGE))

            items: list[SecurityInfo] = []
            for page in await asyncio.gather(*(one(s) for s in starts)):
                if not page:
                    continue
                for g in page:
                    mkt = int(g["market"])
                    code = str(g["code"]).strip()
                    items.append(SecurityInfo(
                        market=mkt,
                        code=code,
                        name=str(g.get("name", "")).strip(),
                        volunit=0,
                        decimal_point=2,
                        pre_close=0.0,
                        symbol=format_symbol(mkt, code),
                        kind=str(g.get("desc", "")).strip(),
                    ))
            return pack_payload(items)

        return unpack_payload(await self._cache.get_or_fetch(key, fetch))

    async def _universe_ex(self, market: int) -> list[SecurityInfo]:
        return [it for it in await self._ex_all() if it.market == market]

    async def _security_count(self, market: int) -> int:
        key = CacheKey("count", market)

        async def fetch() -> bytes:
            n = await self._execute_standard(GetSecurityCountCmd(market))
            return pack_payload(n)

        return unpack_payload(await self._cache.get_or_fetch(key, fetch))

    # ================================================================== #
    # 二、报价
    # ================================================================== #

    @framed
    async def get_quotes(self, symbols: str | Sequence[str], *,
                         fields: Sequence[int] | None = None,
                         concurrency: int | None = None,
                         pipeline: bool = True
                         ) -> list[SecurityQuote]:
        """报价，一次可跨市场、跨通道混合查询。

        参数:
            symbols: 一个或多个标的字符串（``"sz000001"`` / ``"hk00700"`` / ``"usAAPL"`` /
                     ``"cffex:IFL0"``）。
            fields: 可选自定义字段位（如 ``[0x00, 0x04, 0x38]``）。给了就走 MAC/EX 的
                    0x122B 字段位通道（有 ``name``，无五档）；不给时 A股走标准通道
                    （**有五档 bid/ask、买卖量、涨跌停价，无 name**），扩展市场走 0x122B。
            concurrency: 连接并发数（默认取连接池上限）。协议硬上限 80 只/请求，
                    全市场约 5,200 只 A股需切 66 片；调小可降低对服务器的压力。
            pipeline: 是否启用**单连接流水线**（默认开启）。开启后一条连接可一次发出
                    多个分片、只付一次往返，全市场 5,200 只 A股由 ~4s 降到 **~0.3s**；
                    个股或小批量不受影响。个别服务器不支持流水线时会自动降级为逐片。

        返回:
            ``list[SecurityQuote]``，按入参顺序排列（各记录带 ``symbol``）。
            A股标准通道与扩展市场的可用字段不同：五档只在 A股标准通道有，
            名称只在 ``fields=`` / 扩展市场有，其余字段位统一落在 ``.fields``。
        """
        syms = parse_symbols(symbols)
        bits = [int(b) for b in fields] if fields else None
        tag = "mac:" + _fields_tag(bits) if bits else "std"
        key = CacheKey.quote_key([s.as_pair() for s in syms], tag=tag)
        quotes = await self._cache.get_or_fetch_obj(
            key,
            lambda: self._fetch_quotes(syms, bits, concurrency, pipeline),
            pack=pack_payload, unpack=unpack_payload)
        order = {s.as_pair(): i for i, s in enumerate(syms)}
        quotes.sort(key=lambda q: order.get((int(q.market), q.code), len(order)))
        return quotes

    async def _fetch_quotes(self, syms: list[Symbol], bits: list[int] | None,
                            concurrency: int | None = None,
                            pipeline: bool = True) -> list[SecurityQuote]:
        out: list[SecurityQuote] = []
        cn = [s for s in syms if not s.is_ex]
        ex = [s for s in syms if s.is_ex]
        if bits is None:
            if cn:
                out.extend(await self._quotes_std(
                    cn, concurrency=concurrency, pipeline=pipeline))
            if ex:
                rows = await self._execute_ex(
                    MacSymbolQuotesCmd([s.as_pair() for s in ex], None))
                out.extend(_quote_from_member(m) for m in rows)
                # 期货/期权类补 0x23FA 盘口（bid/ask）——0x122B 无盘口字段
                await _fill_ex_orderbook(self, out)
        else:
            batches = [syms[i:i + _QUOTE_PAGE]
                       for i in range(0, len(syms), _QUOTE_PAGE)]
            sem = asyncio.Semaphore(self._quote_concurrency(concurrency))

            async def one(batch: list[Symbol]) -> list[SecurityQuote]:
                async with sem:
                    pairs = [s.as_pair() for s in batch]
                    cn_pairs = [p for p, s in zip(pairs, batch) if not s.is_ex]
                    ex_pairs = [p for p, s in zip(pairs, batch) if s.is_ex]
                    got: list[SecurityQuote] = []
                    if cn_pairs:
                        rows = await self._execute_mac(
                            MacSymbolQuotesCmd(cn_pairs, bits))
                        got.extend(_quote_from_member(m) for m in rows)
                    if ex_pairs:
                        rows = await self._execute_ex(
                            MacSymbolQuotesCmd(ex_pairs, bits))
                        got.extend(_quote_from_member(m) for m in rows)
                    return got

            if batches:
                for got in await asyncio.gather(*(one(b) for b in batches)):
                    out.extend(got)
        return out

    def _quote_concurrency(self, requested: int | None) -> int:
        """连接并发数：显式指定优先，否则按「每台服务器 2 连接」估算。

        实测（5,227 只 A股 / 66 片，11 台服务器）：

        ==========  =====  ======  ======  ======
        并发         每台连接  流水深度   p50     max
        ==========  =====  ======  ======  ======
        11          1      6       455ms   464ms
        12          1~2    3       457ms   523ms
        **22**      **2**  **3**   **325ms**  **334ms**
        33          3      2       328ms   345ms
        ==========  =====  ======  ======  ======

        结论：每台 2 连接 × 流水 3 片最稳；再多连接只是把同一台的队列搬个位置，
        对整体无益反增抖动。池 ``per_server_cap`` 默认 4，2 连接仍留有余量。
        """
        if requested is not None and requested > 0:
            return max(1, int(requested))
        n = len(self._std_pool.servers)
        return max(1, min(self._std_pool.max_size, (n or 1) * 2))

    async def _quotes_std(self, syms: list[Symbol], *,
                          concurrency: int | None = None,
                          pipeline: bool = True) -> list[SecurityQuote]:
        """A股标准通道五档报价（协议上限 80 只/请求，超出自动切批）。

        切片多于 1 片时把各片**按轮转分给若干条连接**，每条连接内部用流水线
        一次发出（1 次往返拿多片），不再逐片往返。
        """
        if not syms:
            return []

        def stamp(rows: list[SecurityQuote]) -> list[SecurityQuote]:
            for q in rows:
                q.symbol = format_symbol(q.market, q.code)
            return rows

        batches = [syms[i:i + MAX_QUOTES]
                   for i in range(0, len(syms), MAX_QUOTES)]
        if len(batches) == 1:
            cmd = GetSecurityQuotesCmd([s.as_pair() for s in batches[0]])
            return stamp(await self._execute_standard(cmd))

        conc = min(self._quote_concurrency(concurrency), len(batches))

        # 首次大批量：先把连接并发建好，否则 acquire 会在池锁里串行握手
        # （22 路并发首次调用实测多花 5~6s）
        await self._std_pool.warm(conc)

        if not pipeline:
            sem = asyncio.Semaphore(conc)

            async def one(batch: list[Symbol]) -> list[SecurityQuote]:
                async with sem:
                    cmd = GetSecurityQuotesCmd([s.as_pair() for s in batch])
                    return stamp(await self._execute_standard(cmd))

            groups = await asyncio.gather(*(one(b) for b in batches))
            return [q for g in groups for q in g]

        # 工作窃取：连接做完一批就回来再取，快的多干、慢的少干。
        # 平均分配（每台固定几片）会被最慢的一台拖住 —— 实测 11 台平均分
        # 时 p50 在 400~580ms 之间抖，改窃取后波动收窄。
        queue = deque(batches)
        gate = asyncio.Lock()

        async def worker() -> list[SecurityQuote]:
            got: list[SecurityQuote] = []
            while True:
                async with gate:
                    if not queue:
                        return got
                    take = min(_QUOTE_PIPE_CHUNK, len(queue))
                    chunk = [queue.popleft() for _ in range(take)]
                for rows in await self._execute_std_pipeline(chunk):
                    got.extend(stamp(rows))

        out: list[SecurityQuote] = []
        for part in await asyncio.gather(*(worker() for _ in range(conc))):
            out.extend(part)
        return out

    async def _execute_std_pipeline(
        self, batches: list[list[Symbol]]
    ) -> list[list[SecurityQuote]]:
        """一条连接流水线执行多片报价；节点不支持流水线时降级为逐片。"""
        cmds = [GetSecurityQuotesCmd([s.as_pair() for s in b]) for b in batches]
        pc = await self._std_pool.acquire()
        try:
            rows = await pc.execute_pipeline(cmds)
        except Exception:
            # 流水线中断后响应流已错配，连接必须废弃；改用逐片（每条独立借还）
            await self._std_pool.release(pc, broken=True)
            fallback: list[list[SecurityQuote]] = []
            for cmd in cmds:
                fallback.append(await self._execute_standard(cmd))
            return fallback
        await self._std_pool.release(pc)
        return rows

    @framed
    async def get_snapshot(self, symbols: str | Sequence[str]) -> list[SymbolSnapshot]:
        """个股特征快照（当日/换手/活跃度等，仅 A股）。"""
        syms = parse_symbols(symbols)
        _reject_ex(syms, "个股特征快照")
        out: list[SymbolSnapshot] = []
        for sym in syms:
            key = CacheKey("snapshot", sym.market, sym.code)

            async def fetch(s: Symbol = sym) -> bytes:
                rec = await self._execute_mac(MacSymbolInfoCmd(s.market, s.code))
                if rec is not None:
                    rec.symbol = s.text
                return pack_payload(rec)

            rec = unpack_payload(await self._cache.get_or_fetch(key, fetch))
            if rec is not None:
                out.append(rec)
        return out

    @framed
    async def get_auction(self, symbols: str | Sequence[str]) -> list[AuctionItem]:
        """集合竞价（仅 A股）。"""
        syms = parse_symbols(symbols)
        _reject_ex(syms, "集合竞价")

        async def one(sym) -> list[AuctionItem]:
            async def fetch() -> list[AuctionItem]:
                items = await self._execute_mac(
                    MacAuctionCmd(sym.market, sym.code))
                for it in items:
                    it.symbol = sym.text
                return items
            return await self._cache.get_or_fetch_obj(
                CacheKey("auction", market=sym.market, code=sym.code),
                fetch, pack=pack_payload, unpack=unpack_payload)

        # 按 symbol 缓存（60s）：不同调用的标的子集可互相命中；
        # 多标的并发回源（连接池 acquire 自然背压）。
        parts = await asyncio.gather(*(one(s) for s in syms))
        return [it for items in parts for it in items]

    @framed
    async def get_capital_flow(self, symbols: str | Sequence[str]) -> list[CapitalFlow]:
        """个股资金流向（仅 A股）。"""
        syms = parse_symbols(symbols)
        _reject_ex(syms, "资金流向")

        async def one(sym) -> CapitalFlow | None:
            async def fetch():
                flow = await self._execute_mac(
                    MacCapitalFlowCmd(sym.market, sym.code))
                if flow is not None:
                    flow.symbol = sym.text
                return flow
            return await self._cache.get_or_fetch_obj(
                CacheKey("flow", market=sym.market, code=sym.code),
                fetch, pack=pack_payload, unpack=unpack_payload)

        # 按 symbol 缓存（60s）+ 并发回源。
        parts = await asyncio.gather(*(one(s) for s in syms))
        return [f for f in parts if f is not None]

    # ================================================================== #
    # 三、K线
    # ================================================================== #

    @framed
    async def get_bars(
        self,
        symbols: str | Sequence[str],
        period: KlinePeriod = KlinePeriod.DAY,
        *,
        start: int = 0,
        count: int = 800,
        adjust: Adjust | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        concurrency: int = 6,
        pipeline: int | None = None,
    ) -> list[SecurityBar]:
        """K线（多标的并发，自动判指数、自动复权选路、自动跨市场）。

        参数:
            symbols: 一个或多个标的字符串；混合市场会按通道并发拉取后按入参顺序拼接。
            period: K线周期（``KlinePeriod.DAY`` 等）。
            start: 起始偏移量（从最早K线开始的索引，默认0）。
            count: 获取条数（默认800；超过单页会自动多连接并发分页）。
            adjust: 复权方式（默认用实例 ``default_adjust``）；``QFQ``/``HFQ`` 自动走 MAC 通道。
            start_date / end_date: 按日期区间取（与 start/count 互斥，优先日期过滤）。
                只给 ``start_date`` 即增量更新语义（取该日期之后的全部K线）。
            concurrency: 逐只路径的并发数（仅在对小批量/标准通道生效时使用）。
            pipeline: **批量路径**每条连接同时在途的请求数。``None``（默认）按单请求
                字节数自适应（约 60KB 在途，夹在 8~32）；传 ``1`` 关闭流水线走逐只。
                批量路径把 N 次往返折叠成 ``N/pipeline`` 次 —— 全市场 5,000 只取当天
                1 分钟K线从 43.6s 降到 5s 级。

        返回:
            ``list[SecurityBar]``，按入参标的顺序拼接，每根带 ``symbol``；组内按时间正序。

        说明:
            批量路径只在 A股/指数（非扩展市场）且区间贴着最新时启用；历史中段
            仍需逐只二分定位，会回落到逐只路径（结果一致，只是慢一些）。
        """
        period = KlinePeriod(int(period))
        syms = parse_symbols(symbols)

        # 批量路径：一次请求一标的，逐只走就是 N 次往返；多连接流水线能把往返压掉
        if len(syms) >= _BULK_MIN_SYMS and pipeline != 1:
            bulk = await self._bars_bulk(
                syms, period, start=start, count=count, adjust=adjust,
                start_date=start_date, end_date=end_date, pipeline=pipeline)
            if bulk is not None:
                return bulk

        sem = asyncio.Semaphore(max(1, concurrency))

        async def one(sym: Symbol) -> list[SecurityBar]:
            async with sem:
                return await self._bars_one(
                    sym, period, start=start, count=count, adjust=adjust,
                    start_date=start_date, end_date=end_date)

        groups = await asyncio.gather(*(one(s) for s in syms))
        return [b for g in groups for b in g]

    async def _bars_bulk(
        self, syms: Sequence[Symbol], period: KlinePeriod, *,
        start: int, count: int, adjust: Adjust | None,
        start_date: datetime | None, end_date: datetime | None,
        pipeline: int | None,
    ) -> list[SecurityBar] | None:
        """多标的批量取K线（多连接流水线）。返回 ``None`` = 不适用，调用方回退逐只。

        不适用只有两种情况：含扩展市场标的、需要历史中段二分定位。
        """
        if any(s.is_ex for s in syms):
            return None
        adj = self.default_adjust if adjust is None else adjust
        pool, page = self._bulk_channel(period, adj)

        def make_cmd(s: Symbol, o: int, c: int):
            if pool is self._mac_pool:
                return MacKlineCmd(s.market, s.code, period, adj, o, c)
            if is_cn_index(s.market, s.code):
                return GetIndexBarsCmd(s.market, s.code, period, o, c)
            return GetSecurityBarsCmd(s.market, s.code, period, o, c)

        if start_date is None and end_date is None:
            pipe = _auto_pipeline(min(count, page), pipeline)
            got = await self._bulk_bars(pool, make_cmd, syms, start, count, page, pipe,
                                        period=period, adj=adj)
            return [b for s in syms for b in (got.get(s.text) or [])]

        start_dt, end_dt = _norm_range(start_date, end_date)
        now = datetime.now()
        if end_dt is not None and end_dt + _BACKTRACK_GRACE < now:
            return None             # 历史中段：得先探总根数再二分，批量帮不上
        if start_dt is None:
            need = _BACKTRACK_MIN_BARS
        else:
            if start_dt > now + _BAR_SPAN.get(period, timedelta(days=1)):
                return []           # 整段区间在未来
            need = _bars_for_range(period, start_dt, now)
        # 偏移方向是通道级属性：探一次（结果按通道缓存，全市场只付一次代价）
        if not await self._kline_newest_at_zero(syms[0], period, adj):
            return None

        pipe = _auto_pipeline(min(need, page), pipeline)
        got = await self._bulk_bars(pool, make_cmd, syms, 0, need, page, pipe,
                                    period=period, adj=adj)
        out: list[SecurityBar] = []
        for s in syms:
            bars = got.get(s.text) or []
            if start_dt is not None:
                bars = [b for b in bars if b.datetime >= start_dt]
            if end_dt is not None:
                bars = [b for b in bars if b.datetime <= end_dt]
            out.extend(bars)
        return out

    def _bulk_channel(self, period: KlinePeriod, adj: Adjust):
        """批量路径用哪个池 / 单请求最多几根。"""
        if route_for("kline", adjust=adj, period=period) == "mac":
            return self._mac_pool, _BULK_MAX_COUNT
        return self._std_pool, KLINE_PAGE

    async def _bulk_bars(
        self, pool, make_cmd, syms: Sequence[Symbol],
        start: int, count: int, page: int, pipeline: int, *,
        period: KlinePeriod, adj: Adjust,
    ) -> dict[str, list[SecurityBar]]:
        """多连接 + 单连接流水线抓K线，按 ``symbol.text`` 归集。

        为什么快：单只一请求，串行时候每只固定付一个 RTT（实测 33ms）；同一连接
        连续发 ``pipeline`` 条请求，服务器按序应答，于是 ``pipeline`` 只只共付
        一个 RTT。再叠加多台服务器并行（每台 1 连接，尊重 per_server_cap），
        实测全市场 1 分钟K线取当天：43.6s → 5s 级。

        单请求装不下 ``start+count`` 时按 ``page`` 切页，多页与其他标的的请求
        混在同一批里流水线发出去（不是逐只串行翻页）。
        """
        plan: list[tuple[int, int]] = []
        off, remain = start, start + count
        while remain > 0:
            take = min(page, remain)
            plan.append((off, take))
            off += take
            remain -= take

        tasks: deque[tuple[Symbol, int, int]] = deque(
            (s, o, c) for s in syms for o, c in plan)
        n_conn = min(len(tasks), pool.max_size, _BULK_MAX_CONNS,
                     max(2, -(-len(tasks) // max(1, pipeline * 4))))
        await pool.warm(n_conn)      # 并发建连；acquire 建连是串行的，先热好
        held = await pool.acquire_many(n_conn)
        if not held:
            return {}

        by_text = {s.text: s for s in syms}
        acc: dict[str, list[SecurityBar]] = {}
        retry: dict[str, Symbol] = {}
        attempts: dict[str, int] = {}

        async def worker(pc) -> None:
            broken = False
            try:
                while tasks:
                    batch: list[tuple[Symbol, int, int]] = []
                    while tasks and len(batch) < pipeline:
                        batch.append(tasks.popleft())
                    cmds = [make_cmd(s, o, c) for s, o, c in batch]
                    try:
                        res = await pc.execute_pipeline(cmds)
                    except Exception:
                        # 流水线中途失败 = 响应流已错配，连接作废。
                        # 这一批**立刻放回队首**：其它健康连接会马上接手，
                        # 不必等 gather 结束再串行补（老实现每条重试都要重新
                        # 付一次 RTT，几百只就是十几秒的长尾）。
                        broken = True
                        again: list[tuple[Symbol, int, int]] = []
                        for item in batch:
                            s = item[0]
                            n = attempts.get(s.text, 0)
                            if n < _BULK_MAX_RETRY:
                                attempts[s.text] = n + 1
                                again.append(item)
                            else:
                                retry[s.text] = s
                        if again:
                            tasks.extendleft(reversed(again))
                        return
                    for (s, _, _), bars in zip(batch, res):
                        acc.setdefault(s.text, []).extend(bars)
            finally:
                await pool.release(pc, broken=broken)

        await asyncio.gather(*(worker(pc) for pc in held))
        # 连接全挂时 worker 会提前 return，队列里剩下的标的没人取 —— 一并交回重试，
        # 否则会**静默少数据**（实测 20 只只回 16 只）。
        while tasks:
            s, _, _ = tasks.popleft()
            retry.setdefault(s.text, s)
        out = {k: self._finish_bars(v, by_text[k]) for k, v in acc.items()}
        if retry:
            # 尾部兜底也并发做：坏节点把批次吐回来时可能有几十上百只，
            # 串行重试等于把「一台机器卡住」放大成「整批卡住」。
            sem = asyncio.Semaphore(max(2, min(len(retry), pool.max_size)))

            async def rescue(text: str, s: Symbol) -> None:
                async with sem:
                    try:
                        out[text] = await self._bars_one(
                            s, period, start=start, count=count, adjust=adj,
                            start_date=None, end_date=None)
                    except Exception:
                        out.setdefault(text, [])

            await asyncio.gather(*(rescue(t, s) for t, s in retry.items()))
        return out

    async def _bars_one(
        self, sym: Symbol, period: KlinePeriod, *,
        start: int, count: int, adjust: Adjust | None,
        start_date: datetime | None, end_date: datetime | None,
    ) -> list[SecurityBar]:
        if start_date is not None or end_date is not None:
            return await self._bars_by_date(sym, period, start_date, end_date, adjust)
        adj = self.default_adjust if adjust is None else adjust
        if sym.is_ex:
            return await self._bars_ex(sym, period, adj, start, count)

        route = route_for("kline", adjust=adj, period=period)
        key = CacheKey("kline", sym.market, sym.code, period.name, start, count, adj.name)
        mk = sym.market
        index = is_cn_index(mk, sym.code)

        def make_cmd(s: int, c: int):
            if route == "mac":
                return MacKlineCmd(mk, sym.code, period, adj, s, c)
            if index:
                return GetIndexBarsCmd(mk, sym.code, period, s, c)
            return GetSecurityBarsCmd(mk, sym.code, period, s, c)

        if route == "mac":
            payload = await self._cache.get_or_fetch(
                key, lambda: self._fetch_mac_bars_serial(
                    make_cmd, start + count, start=start, page_size=700,
                )
            )
        else:
            payload = await self._cache.get_or_fetch(
                key, lambda: self._fetch_paginated("std", make_cmd, PageSpec(
                    page_size=KLINE_PAGE, total=start + count, min_page=100,
                    start_offset=start,
                ))
            )
        bars = unpack_payload(payload)
        return self._finish_bars(bars, sym)

    async def _bars_ex(self, sym: Symbol, period: KlinePeriod, adj: Adjust,
                       start: int, count: int) -> list[SecurityBar]:
        """扩展市场K线（EX 0x23FF；category=周期编码，与 TDXParams 一致）。"""
        from .protocol.commands.ex_proto import GetExInstrumentBarsCmd, _EX_AMOUNT_MARKETS
        cat = int(period)
        fetch_count = max(700, start + count)
        # extra 带的 @v3 是缓存 schema 标记：v3 起期货/期权回填估算 amount + position；
        # 旧版本写下的缓存里 amount 恒 0.0、position 丢失，必须让它们自然失效。
        key = CacheKey("kline", sym.market, sym.code, period.name, start,
                       fetch_count, f"{adj.name}@{cat}@v3")
        # 期货/期权乘数（估算成交额用）；未知品种乘数为 None → amount 保持 0.0
        from .ex_multiplier import find_multiplier
        from .symbols import _EX_PREFIX
        mult = None
        if sym.market not in _EX_AMOUNT_MARKETS:
            mult = find_multiplier(_EX_PREFIX.get(sym.market, ""), sym.code, sym.market)

        async def fetch() -> bytes:
            rows = await self._fetch_paginated_ex(
                lambda s2, c2: GetExInstrumentBarsCmd(sym.market, sym.code, cat, s2, c2),
                PageSpec(page_size=700, total=fetch_count, min_page=100))
            bars = []
            for d in rows:
                vol = float(d.get("trade", 0) or 0)
                amount = float(d.get("amount", 0.0) or 0.0)
                if amount == 0.0 and mult and vol:
                    # 期货/期权：帧内无成交额，按收盘价估算（见 ex_multiplier 模块 docstring）
                    amount = vol * float(d["close"]) * mult
                pos = d.get("position", 0) or 0
                bars.append(SecurityBar(
                    market=sym.market, code=sym.code,
                    year=d["year"], month=d["month"], day=d["day"],
                    hour=d.get("hour", 0), minute=d.get("minute", 0),
                    open=d["open"], high=d["high"], low=d["low"], close=d["close"],
                    vol=vol,
                    amount=amount,
                    settle=d.get("settle"),
                    # 权益类市场 position 恒 0 → None；期货/期权给真实持仓量
                    position=float(pos) if pos else None,
                ))
            return pack_payload(bars)

        bars = self._finish_bars(unpack_payload(await self._cache.get_or_fetch(key, fetch)), sym)
        # EX 0x23FF 按时间升序返回(老→新)：start=0 取最新 count 根
        if count < len(bars):
            return bars[-count:] if start == 0 else bars[start:start + count]
        return bars

    @staticmethod
    def _finish_bars(bars: list[SecurityBar], sym: Symbol) -> list[SecurityBar]:
        """统一补 symbol + 按时间正序（不依赖协议层顺序保证）。"""
        for b in bars:
            b.symbol = sym.text
        bars.sort(key=lambda b: (b.year, b.month, b.day, b.hour, b.minute))
        return bars

    async def _bars_by_date(
        self, sym: Symbol, period: KlinePeriod,
        start_date: datetime | None, end_date: datetime | None,
        adjust: Adjust | None,
    ) -> list[SecurityBar]:
        """按日期区间取K线：贴最新走倒推，历史中段才二分定位。

        关键坑：**偏移方向各通道不一致**（实测标准通道 offset 0 是最新一根、
        越大越老；MAC/EX 反过来），所以先探一次方向再二分，不做静态假设。

        快慢两条路径（:meth:`_bars_backtrack` 优先）：
        倒推 = 直接 ``count=N`` 拿最新 N 根再裁剪，1~3 次往返；
        二分 = 先探总根数再 log2 次跳转，长周期上是 36+ 次串行往返。
        「取今天」「增量到最新」都贴着右端，占了实际使用的绝大多数。
        """
        # 归一化日期边界
        start_dt, end_dt = _norm_range(start_date, end_date)

        # 快路径：区间右端贴着最新 → 从最新倒推，1~3 次往返
        fast = await self._bars_backtrack(sym, period, adjust, start_dt, end_dt)
        if fast is not None:
            return fast

        est = _KLINE_MAX_BARS.get(period, 10_000)
        total = await self._bar_total(sym, period, adjust, est)
        if total <= 0:
            return []
        desc = await self._offset_descending(sym, period, adjust, total)

        if desc:
            # offset 越大越老：[0,k) 全都 >= start_date，[j,∞) 全都 <= end_date
            # 不做并行二分：两个协程同时抢连接会触发服务器侧限速，实测比串行更慢
            k = total
            if start_dt is not None:
                k = await self._bisect_offset(
                    sym, period, adjust, total, lambda b: b.datetime < start_dt)
            j = 0
            if end_dt is not None:
                j = await self._bisect_offset(
                    sym, period, adjust, total, lambda b: b.datetime <= end_dt)
            lo, hi = j, k
        else:
            # offset 越大越新：[lo,hi) 即目标区间
            lo = 0
            if start_dt is not None:
                lo = await self._bisect_offset(
                    sym, period, adjust, total, lambda b: b.datetime >= start_dt)
            hi = total
            if end_dt is not None:
                hi = await self._bisect_offset(
                    sym, period, adjust, total, lambda b: b.datetime > end_dt)

        if lo >= hi:
            return []
        bars = await self.get_bars(sym.text, period, start=lo, count=hi - lo,
                                   adjust=adjust)
        # 边界可能多拉（页对齐），做精确日期裁剪
        if start_dt is not None:
            bars = [b for b in bars if b.datetime >= start_dt]
        if end_dt is not None:
            bars = [b for b in bars if b.datetime <= end_dt]
        return bars

    async def _bars_backtrack(
        self, sym: Symbol, period: KlinePeriod, adjust: Adjust | None,
        start_dt: datetime | None, end_dt: datetime | None,
    ) -> list[SecurityBar] | None:
        """从最新一根往前倒推目标区间（区间右端贴着最新时适用）。

        返回 ``None`` 表示**不适用**（偏移方向相反 / 要的是历史中间段 /
        区间太长放大不划算），调用方应回落到二分路径；返回列表表示已算完
        （**空列表**也是有效结果，代表区间内无数据）。

        为什么快：二分要先 ``_bar_total`` 翻倍探总根数（长周期 6 次）再跳
        ``log2(总根数)`` 次，1 分钟 K 线约 36 次串行往返 = 4 秒级；
        倒推只是「拿最新 N 根」，一次就能覆盖一天。

        **标准通道不探测方向**：``_bars_one`` 的 ``count`` 路径本来就靠
        「start=0 即最新端」这个协议事实，这里沿用同一假定，省掉 2 次往返
        ——全市场 5,000 只时每只省 2 次，是几十秒的量级。
        只有 MAC/EX 才真去探（它们 offset 方向相反）。
        """
        adj = self.default_adjust if adjust is None else adjust
        span = _BAR_SPAN.get(period, timedelta(days=1))
        now = datetime.now()

        if not await self._kline_newest_at_zero(sym, period, adj):
            return None         # offset 0 是最老端 → 倒推不成立，交给二分

        if start_dt is not None and start_dt > now + span:
            return []           # 整段区间都在未来
        # 右端够不着最新（留 _BACKTRACK_GRACE 余量覆盖周末/长假）→ 走二分
        if end_dt is not None and end_dt + _BACKTRACK_GRACE < now:
            return None
        ref = now

        # 初值按时间跨度估根数：一天内 1 次就够，长区间也基本 1 次到位
        count = _BACKTRACK_MIN_BARS
        if start_dt is not None:
            need = _bars_for_range(period, start_dt, ref)
            # 当天（盘中）实际只要已走完的那几十根，别沿用一整天 240 根
            count = max(need, 8) if start_dt.date() == ref.date() else max(count, need)
        count = min(count, _BACKTRACK_MAX_BARS)

        bars: list[SecurityBar] = []
        for _ in range(_BACKTRACK_ROUNDS):
            bars = await self.get_bars(sym.text, period, start=0, count=count,
                                       adjust=adjust)
            if not bars:
                return []
            first = bars[0].datetime
            # 覆盖到 start 即止；跨到自己之前的那一天也算够（K线连续，中间不会缺）
            if start_dt is None or first <= start_dt or first.date() < start_dt.date():
                break
            if count >= _BACKTRACK_MAX_BARS:
                return None
            count = min(count * 2, _BACKTRACK_MAX_BARS)
        else:
            return None         # 放大到上限仍不够 → 交给二分

        if start_dt is not None:
            bars = [b for b in bars if b.datetime >= start_dt]
        if end_dt is not None:
            bars = [b for b in bars if b.datetime <= end_dt]
        return bars

    async def _kline_newest_at_zero(self, sym: Symbol, period: KlinePeriod,
                                    adjust: Adjust) -> bool:
        """K 线的 ``offset=0`` 是否就是**最新**一根（True 才能倒推）。

        偏移方向是通道级属性，与具体标的无关，首次探测后按通道名缓存在实例上。
        """
        key = "ex" if sym.is_ex else route_for("kline", adjust=adjust, period=period)
        cached = self._kline_dir_cache.get(key)
        if cached is not None:
            return cached
        newest = await self._probe_bar(sym, period, adjust, 0)
        if newest is None:
            return False            # 探不到就别猜，交给二分去处理空数据
        nxt = await self._probe_bar(sym, period, adjust, 1)
        desc = nxt is None or nxt.datetime < newest.datetime
        self._kline_dir_cache[key] = desc
        return desc

    async def _bar_total(self, sym: Symbol, period: KlinePeriod,
                         adjust: Adjust | None, est: int) -> int:
        """指数扩张找K线总根数上界（探测到越界为止）。"""
        n = est
        for _ in range(6):      # 最多放大 64 倍
            if await self._probe_bar(sym, period, adjust, n) is None:
                return n        # 偏移 n 越界 → 总根数 <= n
            n *= 2
        return n

    async def _offset_descending(self, sym: Symbol, period: KlinePeriod,
                                 adjust: Adjust | None, total: int) -> bool:
        """探测偏移方向：True=offset 0 是最新一根（标准通道），False=最老一根。

        比 0 号偏移和随便一个**在范围内**的偏移即可；``total`` 只是上界，
        所以从近到远试几个候选，全都越界时按标准通道口径兜底。
        """
        if total < 2:
            return True
        newest = await self._probe_bar(sym, period, adjust, 0)
        if newest is None:
            return True
        for off in (1, 10, 100, total - 1):
            if off <= 0 or off >= total:
                continue
            bar = await self._probe_bar(sym, period, adjust, off)
            if bar is not None:
                return bar.datetime < newest.datetime
        return True

    async def _bisect_offset(self, sym: Symbol, period: KlinePeriod,
                             adjust: Adjust | None, total: int, pred) -> int:
        """二分找第一个满足 ``pred(bar)`` 的偏移量。

        越界（无数据）视为「边界在左侧」→ 收缩 hi；两个方向都靠 pred 表达，
        所以递增/递减通道共用同一份代码。
        """
        lo, hi = 0, total
        while lo < hi:
            mid = (lo + hi) // 2
            bar = await self._probe_bar(sym, period, adjust, mid)
            if bar is None or pred(bar):
                hi = mid
            else:
                lo = mid + 1
        return lo

    async def _probe_bar(self, sym: Symbol, period: KlinePeriod,
                         adjust: Adjust | None, offset: int) -> SecurityBar | None:
        """探测指定偏移量处的单条K线（越界返回 None）。"""
        adj = self.default_adjust if adjust is None else adjust
        route = route_for("kline", adjust=adj, period=period)
        mk = sym.market
        if route == "mac" or sym.is_ex:
            cmd = MacKlineCmd(mk, sym.code, period, adj, offset, 1)
            run = self._execute_ex if sym.is_ex else self._execute_mac
        else:
            cmd = (GetIndexBarsCmd(mk, sym.code, period, offset, 1)
                   if is_cn_index(mk, sym.code)
                   else GetSecurityBarsCmd(mk, sym.code, period, offset, 1))
            run = self._execute_standard
        try:
            bars = await run(cmd)
        except (ConnectionError, OSError, asyncio.TimeoutError):
            return None
        return bars[0] if bars else None

    @framed
    async def get_indicators(
        self, symbols: str | Sequence[str], indicators: Sequence[str], *,
        period: KlinePeriod = KlinePeriod.DAY, count: int = 30,
        adjust: Adjust | None = None, params: dict | None = None,
    ) -> list[IndicatorSet]:
        """K线 + 技术指标（MACD/KDJ/RSI/BOLL/MA/EMA）。

        返回 ``list[IndicatorSet]``（每个标的一组：``bars`` + ``indicators``），
        指标序列与 ``bars`` 等长（尾部对齐）。
        """
        from .indicator import compute_indicators
        syms = parse_symbols(symbols)
        bars = await self.get_bars(syms, period, count=max(120 + count, 200),
                                   adjust=adjust)
        grouped: dict[str, list[SecurityBar]] = {}
        for b in bars:
            grouped.setdefault(b.symbol, []).append(b)
        out: list[IndicatorSet] = []
        for sym in syms:
            rows = grouped.get(sym.text, [])
            if not rows:
                out.append(IndicatorSet(symbol=sym.text, bars=[], indicators={}))
                continue
            ind = compute_indicators(
                [r.high for r in rows], [r.low for r in rows],
                [r.close for r in rows], indicators, params, tail=count)
            out.append(IndicatorSet(
                symbol=sym.text,
                bars=rows[-count:],
                indicators={k: (v[-count:] if len(v) >= count else v)
                            for k, v in ind.items()},
            ))
        return out

    # ================================================================== #
    # 四、逐笔成交 / 分时
    # ================================================================== #

    @framed
    async def get_ticks(
        self, symbols: str | Sequence[str], *,
        date: int | None = None, start: int = 0, count: int | None = None,
        concurrency: int = 6,
    ) -> list[TransactionRecord]:
        """逐笔成交（A股 MAC 0x122F / 港股 EX 0x23FC·0x2406 / 其他扩展市场 MAC）。

        参数:
            date: ``None``=当日，``YYYYMMDD``=历史某日。
            start: 起始偏移，**从最新一笔往回数**（``0``=当天最后一条）。
                ``start=1000`` 表示跳过最近 1000 条、从更早的位置开始。
            count: ``None``=尽量取全量（自动翻页，上限 50 页）；给了就取这么多条。

        返回:
            ``list[TransactionRecord]``，按入参标的顺序拼接，**每条标的内部按时间升序**。
            注意服务端是按约 3 秒聚合的切片，``vol``/``trade_count`` 是切片增量
            而非当日累计。
            A股含 ``trade_count``，港股为 HH:MM 时间 + ``fields["zengcang"]`` 增仓。

        **集合竞价委托（``bs_flag=8``）不会出现在结果里**：它们不是成交，``vol``
        是累计撮合量（会被后续记录覆盖），计入会让 Σvol 比真值虚高 20%~160%，
        且不同主机收录的条数不同 → 同一查询两次调用结果不一致。

        **指数（``sh000016`` 等）的两个字段语义与个股不同**：

        - ``vol`` 单位是**百元**（成交额/100），不是手。
        - ``trade_count`` 是**当时均价 × 1000**，不是笔数。

        **ETF / LOF 同样没有笔数**：``trade_count`` 是「价格 × 1000」（货币 ETF 恒为 0），
        这类记录的 ``trade_count_available`` 为 ``False`` 且 ``trade_count`` 已置 0。
        判定规则见 :func:`~pytdxdata.symbols.has_order_count`。

        详见 :class:`~pytdxdata.models.TransactionRecord` 的类注释。
        """
        syms = parse_symbols(symbols)
        sem = asyncio.Semaphore(max(1, concurrency))

        async def one(sym: Symbol) -> list[TransactionRecord]:
            async with sem:
                return await self._ticks_one(sym, date=date, start=start, count=count)

        groups = await asyncio.gather(*(one(s) for s in syms))
        return [t for g in groups for t in g]

    async def _ticks_one(self, sym: Symbol, *, date: int | None, start: int,
                         count: int | None) -> list[TransactionRecord]:
        key = CacheKey("transaction", sym.market, sym.code, "", start, count,
                       "" if date is None else str(date))

        async def fetch() -> bytes:
            if sym.is_ex:
                rows = await self._ticks_ex(sym, date=date, start=start, count=count)
            else:
                rows = await self._ticks_cn_serial(sym, date=date, start=start,
                                                   count=count)
            # ★ 过滤集合竞价**委托**记录（bs_flag=8）。必须在逐页拉取**全部结束之后**做：
            # 分页靠 `len(rows) < page_size` 判终止，若在 parse_response 里过滤，
            # 满页会被剥短成"短页" → 提前终止 → 丢数据。
            # 实测（2026-10-21 sh600000）：b8 是 09:15~09:25 / 14:57~15:00 竞价段的
            # 撮合快照，vol 是**累计值**（可被后续记录覆盖），不是成交增量；
            # 计入后 Σvol 比真值虚高 20%~160%，且**不同主机的 b8 集合不同**
            # （干净主机 0 条、脏主机 135 条）→ 同一查询两次调用结果不一致。
            # 剔除后：Σvol 与快照 vol 精确相等（比值 1.0000），且跨主机逐条一致。
            rows = [r for r in rows if r.bs_flag != _BS_AUCTION_ORDER]
            # 排序放在 pack 之前，让缓存直接存入正确顺序，避免每次命中都重排。
            rows.sort(key=lambda r: r.time)
            return pack_payload(rows)

        records = unpack_payload(await self._cache.get_or_fetch(key, fetch))
        for r in records:
            r.symbol = sym.text
        return records

    async def _ticks_cn_serial(self, sym: Symbol, *, date: int | None, start: int,
                               count: int | None) -> list[TransactionRecord]:
        """A股逐笔（0x122F）**单连接串行游标**翻页。

        为什么不用并发分页器：``0x122F`` 的 ``start`` 是「从**最新一笔**往回数的偏移」，
        是个**相对锚点**，不是稳定的绝对序号。而池里各主机对集合竞价委托（``bs_flag=8``）
        的收录**不一致**（实测干净主机 0 条、脏主机 135 条），同一 ``start`` 在不同主机上
        落到**不同的真实成交**上。并发分页 = 各页来自不同主机 → 页边界既**重叠**
        （sh600000 冗余 116 条）又**漏条**（13:03 附近丢 59 条），Σvol 偏移 −1.2%。

        逐笔单日仅 5~6 页（1000 条/页），串行开销可忽略、换来精确一致，
        故这里固定**单连接**、按 ``start`` 递增（= 向更早方向）推进。

        返回：按页序累加后再**整体翻转**，得到时间升序的完整列表。
        """
        chunks: list[list[TransactionRecord]] = []
        pos = start
        remaining = count
        pc = await self._mac_pool.acquire()
        try:
            for _ in range(_ALL_PAGES_CAP):
                n = _TICK_PAGE if remaining is None else min(_TICK_PAGE, remaining)
                if n <= 0:
                    break
                rows = await pc.execute(
                    MacTransactionCmd(sym.market, sym.code, date or 0, pos, n))
                if not rows:
                    break
                chunks.append(list(rows))
                pos += len(rows)
                if remaining is not None:
                    remaining -= len(rows)
                    if remaining <= 0:
                        break
                # 短页 = 已到最早一笔
                if len(rows) < n:
                    break
        except Exception:
            await self._mac_pool.release(pc, broken=True)
            raise
        await self._mac_pool.release(pc)
        out: list[TransactionRecord] = []
        for chunk in reversed(chunks):
            out.extend(chunk)
        for r in out:
            r.symbol = sym.text
        return out

    async def _ticks_ex(self, sym: Symbol, *, date: int | None, start: int,
                        count: int | None) -> list[TransactionRecord]:
        from .protocol.commands.ex_ext import (
            GetExHistoryTransactionDataCmd,
            GetExTransactionDataCmd,
        )
        hk = sym.market in _HK_MARKETS
        page = _EX_TICK_PAGE if hk else _TICK_PAGE
        chunks: list[list[TransactionRecord]] = []
        pos = start
        remaining = count
        for _ in range(_ALL_PAGES_CAP):
            n = page if remaining is None else min(page, remaining)
            if n <= 0:
                break
            if hk:
                cmd = (GetExHistoryTransactionDataCmd(date, sym.market, sym.code, pos, n)
                       if date else
                       GetExTransactionDataCmd(sym.market, sym.code, pos, n))
                rows = await self._execute_ex(cmd)
                chunk = [self._ex_tick(sym, r) for r in rows]
            else:
                cmd = MacTransactionCmd(sym.market, sym.code, date or 0, pos, n)
                rows = await self._execute_ex(cmd)
                for r in rows:
                    r.symbol = sym.text
                chunk = list(rows)
            if not chunk:
                break
            # EX 通道的 pos 同样是"从最新往回数"，逐页倒序累加 → 最后整体翻转。
            chunks.append(chunk)
            pos += len(chunk)
            if remaining is not None:
                remaining -= len(chunk)
                if remaining <= 0:
                    break
            if len(chunk) < n:
                break
        out: list[TransactionRecord] = []
        for chunk in reversed(chunks):
            out.extend(chunk)
        return out

    @staticmethod
    def _ex_tick(sym: Symbol, row: dict) -> TransactionRecord:
        """扩展市场逐笔原始 dict -> 统一 TransactionRecord。"""
        minutes = int(row.get("minutes", 0) or 0)
        fields = {k: float(v) for k, v in row.items()
                  if k in ("zengcang", "momentum") and v is not None}
        return TransactionRecord(
            market=sym.market, code=sym.code, symbol=sym.text,
            time="%02d:%02d" % (minutes // 60, minutes % 60),
            price=float(row.get("price", 0.0) or 0.0),
            vol=float(row.get("vol", 0.0) or 0.0),
            trade_count=0,
            bs_flag=int(row.get("direction", 0) or 0),
            fields=fields,
            trade_count_available=False,   # 扩展市场逐笔不带笔数字段
        )

    @framed
    async def get_minutes(
        self, symbols: str | Sequence[str], *,
        date: int | None = None, sampling: bool = False, concurrency: int = 6,
    ) -> list[MinuteBar]:
        """分时（A股 MAC 0x122D / 扩展市场 0x122D 同构）。

        参数:
            date: ``None``=今天；``YYYYMMDD``=历史某日（A股支持历史分时）。
            sampling: ``True`` 取缩略采样（约 240 个价格点，无时间），``vol``/
                ``avg_price`` 为 0，点位序号在 ``fields["i"]``。A股由分时数据派生，
                扩展市场走 0x254D。

        返回:
            ``list[MinuteBar]``，按入参标的顺序拼接，每条带 ``symbol``/``market``/
            ``code``/``date``（扩展市场的动量落在 ``fields["momentum"]``）。
        """
        syms = parse_symbols(symbols)
        sem = asyncio.Semaphore(max(1, concurrency))

        async def one(sym: Symbol) -> list[MinuteBar]:
            async with sem:
                return await self._minutes_one(sym, date=date, sampling=sampling)

        groups = await asyncio.gather(*(one(s) for s in syms))
        return [m for g in groups for m in g]

    async def _minutes_one(self, sym: Symbol, *, date: int | None,
                           sampling: bool) -> list[MinuteBar]:
        ymd = _today_ymd() if date is None else int(date)
        key = CacheKey("minute", sym.market, sym.code,
                       "SAMPLE" if sampling else "", 0, 0, str(ymd))

        async def fetch() -> bytes:
            if sampling:
                if sym.is_ex:
                    prices = await self._execute_ex(
                        MacChartSamplingCmd(sym.market, sym.code))
                else:
                    # ⚠️ 不能用 MacChartSamplingCmd(0x254D)：那是 **EX 协议**命令，
                    # A股/标准通道的 7709 主机对它一律不响应（实测 3 台全 8s 超时，
                    # 叠加连接池 3 次重试 ≈24s 才报错）。改由分时（0x122D）派生价格点：
                    # 分时本身就是 240 点，语义与「缩略采样」一致且天然可用。
                    ticks = await self._execute_mac(
                        MacTickChartCmd(sym.market, sym.code, ymd))
                    prices = [b.price for b in ticks]
                bars = [MinuteBar(price=float(p), vol=0.0, symbol=sym.text,
                                  market=sym.market, code=sym.code, date=ymd,
                                  fields={"i": float(i)})
                        for i, p in enumerate(prices)]
                return pack_payload(bars)
            if sym.is_ex:
                rows = await self._execute_ex(SymbolTickChartCmd(
                    sym.market, sym.code, 0 if date is None else ymd))
                bars = []
                for row in rows:
                    minutes = int(row.get("minutes", 0) or 0)
                    bars.append(MinuteBar(
                        price=float(row.get("price", 0.0) or 0.0),
                        vol=float(row.get("vol", 0.0) or 0.0),
                        avg_price=float(row.get("avg", 0.0) or 0.0),
                        hour=minutes // 60, minute=minutes % 60,
                        symbol=sym.text, market=sym.market, code=sym.code, date=ymd,
                        fields={"momentum": float(row.get("momentum", 0.0) or 0.0)},
                    ))
                return pack_payload(bars)
            bars = await self._execute_mac(MacTickChartCmd(sym.market, sym.code, ymd))
            return pack_payload(bars)

        bars = unpack_payload(await self._cache.get_or_fetch(key, fetch))
        for b in bars:
            b.symbol = sym.text
            b.market = sym.market
            b.code = sym.code
            b.date = ymd
        return bars

    # ================================================================== #
    # 五、公司信息
    # ================================================================== #

    @framed
    async def get_xdxr(self, symbols: str | Sequence[str]) -> list[XdxrRecord]:
        """除权除息历史，仅 A股。标的用字符串（``"sz000001"``）。"""
        syms = parse_symbols(symbols)
        _reject_ex(syms, "除权除息")
        out: list[XdxrRecord] = []
        for sym in syms:
            key = CacheKey("xdxr", sym.market, sym.code)

            async def fetch(s: Symbol = sym) -> bytes:
                recs = await self._execute_standard(GetXdxrInfoCmd(s.market, s.code))
                return pack_payload(recs)

            recs = unpack_payload(await self._cache.get_or_fetch(key, fetch))
            for r in recs:
                r.symbol = sym.text
            out.extend(recs)
        return out

    @framed
    async def get_finance(self, symbols: str | Sequence[str]) -> list[FinanceRecord]:
        """财务快照（仅 A股）。无数据的标的会被跳过（原单标的接口返回 None）。"""
        syms = parse_symbols(symbols)
        _reject_ex(syms, "财务快照")
        out: list[FinanceRecord] = []
        for sym in syms:
            key = CacheKey("finance", sym.market, sym.code)

            async def fetch(s: Symbol = sym) -> bytes:
                rec = await self._execute_standard(GetFinanceInfoCmd(s.market, s.code))
                return pack_payload(rec)

            rec = unpack_payload(await self._cache.get_or_fetch(key, fetch))
            if rec is not None:
                rec.symbol = sym.text
                out.append(rec)
        return out

    async def get_price_limits(self, symbol: str, name: str | None = None,
                               pre_close: float | None = None,
                               listed_days: int = 9999
                               ) -> tuple[float | None, float | None]:
        """涨跌停价（本地计算，无网络；仅 A股，指数/基金返回 (None, None)）。"""
        sym = parse_symbol(symbol)
        _reject_ex([sym], "涨跌停价")
        return compute_price_limits(Market(sym.market), sym.code, name, pre_close,
                                    listed_days)

    async def get_f10(self, symbol: str, section: str | None = None, *,
                      offset: int = 0, length: int = 65535) -> list | str:
        """F10 公司资料（仅 A股）。

        ``section=None`` 返回目录（``list[CompanyInfoCategory]``，含 ``name``/
        ``filename``/``length``）；给了 ``section`` 则返回该条目正文
        （``str``，用 ``offset``/``length`` 分块读取长文）。
        """
        sym = parse_symbol(symbol)
        _reject_ex([sym], "F10")
        # 静态资料缓存 1 天；offset/length 进键（分块读取互不串）。
        key = CacheKey("f10", market=sym.market, code=sym.code,
                       start=offset, count=length, extra=section or "")
        if section is None:
            return await self._cache.get_or_fetch_obj(
                key,
                lambda: self._execute_standard(
                    GetCompanyInfoCategoryCmd(sym.market, sym.code)),
                pack=pack_payload, unpack=unpack_payload)
        return await self._cache.get_or_fetch_obj(
            key,
            lambda: self._execute_standard(
                GetCompanyInfoContentCmd(sym.market, sym.code,
                                         section, offset, length)),
            pack=pack_payload, unpack=unpack_payload)

    # ================================================================== #
    # 六、市场
    # ================================================================== #

    async def get_market_stat(self) -> MarketStat:
        """全市场统计（涨跌家数/总成交额/总市值/涨跌停家数，A股）。"""
        q = await self.get_quotes(["sh880005", "sh880001", "sh880006"])
        stat = MarketStat()
        qmap = {x.code: x for x in q}
        q5 = qmap.get("880005")
        if not q5:
            # 不再静默返回全 0：报价缺失往往是握手/通道退化（issue #22），
            # 静默全 0 会把故障伪装成「今日零涨跌」。
            log.warning(
                "get_market_stat: 880005 报价缺失（共取回 %d 条），"
                "涨跌家数/总成交额将为 0，请检查 standard 通道握手与 0x05053E",
                len(q),
            )
        if q5:
            # 880005「涨跌家数」的四个报价字段本身就是家数，不是价格：
            #   price=上涨 / open=下跌 / low=平盘 / high=总数（不含当日无成交）。
            # 协议原值直接取整，不能再乘 10；历史上多乘 10 是标度误判。
            stat.up_count = int(q5.price)
            stat.down_count = int(q5.open)
            stat.flat_count = int(q5.low)
            stat.total_count = int(q5.high)
            stat.total_amount = q5.amount
            stat.total_vol = q5.vol
        q1 = qmap.get("880001")
        if q1:
            # 880001「总市值」单位百亿（1e10 元）。
            stat.total_market_cap = q1.price * 1e10
        q6 = qmap.get("880006")
        if q6:
            # 880006「停板家数」：price=涨停 / open=跌停，同样是家数。
            stat.limit_up_count = int(q6.price)
            stat.limit_down_count = int(q6.open)
        return stat

    @framed
    async def get_unusual(self, market: str = "all", *, start: int = 0,
                          count: int = 600) -> list[UnusualItem]:
        """市场异动（仅 A股；``market="all"`` = 深市 + 沪市）。"""
        markets = [mkt for mkt, ch in market_targets(market) if ch == "cn"]

        async def fetch() -> list[UnusualItem]:
            out: list[UnusualItem] = []
            for mkt in markets:
                items = await self._execute_mac(MacUnusualCmd(mkt, start, count))
                for it in items:
                    it.symbol = format_symbol(it.market, it.code)
                out.extend(items)
            return out

        return await self._cache.get_or_fetch_obj(
            CacheKey("unusual", start=start, count=count, extra=market),
            fetch, pack=pack_payload, unpack=unpack_payload)

    async def get_server_info(self) -> ServerInfo:
        """服务器交易时段信息（当日/上一交易日/交易时段）。

        缓存 60s —— 含「当日/上一交易日」，跨日必须失效，不能进 1 天组。
        """
        return await self._cache.get_or_fetch_obj(
            CacheKey("server_info"),
            lambda: self._execute_mac(MacServerInfoCmd()),
            pack=pack_payload, unpack=unpack_payload)

    async def get_kline_offset(self, offset: int = 0, count: int = 1) -> tuple[int, int]:
        """K线偏移信息（MAC 0x124A，返回 (总根数, 本次返回数)）。"""
        return await self._execute_mac(MacKlineOffsetCmd(offset, count))

    # ================================================================== #
    # 七、板块
    # ================================================================== #

    @staticmethod
    def _board_type(kind: str | int) -> int:
        if isinstance(kind, int):
            return kind
        key = str(kind).strip().lower()
        table = {"all": 0, "industry": 1, "concept": 2, "style": 3}
        if key not in table:
            raise ValueError(
                f"未知板块类别: {kind}（可选: {'/'.join(table)} 或数字）")
        return table[key]

    @framed
    async def get_boards(self, kind: str = "all", *, count: int = 10000) -> list[BoardInfo]:
        """板块列表（``kind``: ``all``/``industry``/``concept``/``style``，也接受数字）。

        每条除板块本身外还带领涨股信息（``symbol_*`` 字段）。
        """
        board_type = self._board_type(kind)

        async def fetch() -> list[BoardInfo]:
            items: list[BoardInfo] = []
            start = 0
            while start < count:
                # 沿用既有分页步进（实盘未校验，改动风险大于收益）
                batch = await self._execute_mac(
                    MacBoardListCmd(board_type, start, 150))
                if not batch:
                    break
                items.extend(batch)
                start += len(batch) // 2
                if len(batch) < 150:
                    break
            for b in items:
                b.symbol = format_symbol(b.market, b.code)
            return items

        # count 进键：分页深度不同结果不同（排行用 200，全量用 10000）。
        return await self._cache.get_or_fetch_obj(
            CacheKey("boards", count=count, extra=str(board_type)),
            fetch, pack=pack_payload, unpack=unpack_payload)

    @framed
    async def get_board_members(self, board: str, count: int = 100000,
                                sort_type: int = 0, *,
                                fields: Sequence[int] | None = None
                                ) -> list[SecurityQuote]:
        """板块成分股报价（``board`` 如 ``"881001"``；返回归一报价模型）。

        ``fields`` 可加取自定义字段位（如 ``[0x38]`` 主力净流入），默认取基础字段位
        （昨收/开/高/低/现价/量/量比/额），全部字段位同时保留在 ``.fields``。
        """
        board_code = self._convert_board_code(parse_symbol(board).code)
        bits = [int(b) for b in fields] if fields else list(_QUOTE_BITS)

        async def fetch() -> list[SecurityQuote]:
            items: list[SecurityQuote] = []
            start = 0
            while start < count:
                batch = await self._execute_mac(MacBoardMembersQuotesCmd(
                    board_code, sort_type=sort_type, start=start,
                    page_size=_QUOTE_PAGE, bits=bits))
                if not batch:
                    break
                items.extend(_quote_from_member(m) for m in batch)
                start += len(batch)
                if len(batch) < _QUOTE_PAGE:
                    break
            return items

        # 成员列表=分页报价，TTL 5s；sort_type/fields/count 全进键。
        return await self._cache.get_or_fetch_obj(
            CacheKey("board_members", code=str(board_code), count=count,
                     extra=f"{sort_type}:{','.join(map(str, bits))}"),
            fetch, pack=pack_payload, unpack=unpack_payload)

    @framed
    async def get_board_of(self, symbols: str | Sequence[str]) -> list[BelongBoard]:
        """个股所属板块（仅 A股；``symbol`` 记录被查询的个股）。"""
        syms = parse_symbols(symbols)
        _reject_ex(syms, "个股所属板块")

        async def one(sym) -> list[BelongBoard]:
            async def fetch() -> list[BelongBoard]:
                items = await self._execute_mac(
                    MacBelongBoardCmd(sym.market, sym.code))
                for it in items:
                    it.symbol = sym.text
                return items
            return await self._cache.get_or_fetch_obj(
                CacheKey("board_of", market=sym.market, code=sym.code),
                fetch, pack=pack_payload, unpack=unpack_payload)

        # 按 symbol 缓存（60s）+ 并发回源。
        parts = await asyncio.gather(*(one(s) for s in syms))
        return [it for items in parts for it in items]

    async def get_board_summary(self, board: str) -> dict:
        """板块汇总：成分数/总成交额/主力净流入/涨跌家数。"""
        # 0x38 = 主力净流入（基础字段位之外额外取）
        members = await self.get_board_members(board, fields=_QUOTE_BITS + [0x38])
        amount = sum(q.amount for q in members)
        main_net = sum(float(q.fields.get("0x38", 0.0)) for q in members)
        up = sum(1 for q in members if q.pre_close and q.price > q.pre_close)
        down = sum(1 for q in members if q.pre_close and q.price < q.pre_close)
        return {
            "member_count": len(members),
            "amount": amount,
            "main_net_amount": main_net,
            "up_count": up,
            "down_count": down,
        }

    @framed
    async def get_board_ranking(self, kind: str = "industry", *,
                                top_n: int = 20) -> list[dict]:
        """板块当日涨跌幅排行（基于板块报价的现价/昨收）。"""
        return self._rank_boards(await self.get_boards(kind, count=200), top_n)

    @framed
    async def get_board_change_ranking(self, kind: str = "industry", *,
                                       days: int = 20, top_n: int = 20) -> list[dict]:
        """板块 N 日涨跌幅排行（基于板块指数K线）。"""
        boards = self._board_codes(await self.get_boards(kind, count=200))
        result: list[dict] = []
        for code, b in list(boards.items())[:top_n * 3]:
            try:
                bars = await self.get_bars(format_symbol(b.market, code),
                                           KlinePeriod.DAY, count=days + 5,
                                           adjust=Adjust.NONE)
            except Exception:
                continue
            if len(bars) < 2:
                continue
            first, last = bars[0].close, bars[-1].close
            if first <= 1.0:   # 过滤异常基数(板块指数首根过小)
                continue
            result.append({"code": code, "name": b.name, "close_end": last,
                           "close_start": first,
                           "change_pct": round((last / first - 1) * 100, 2)})
        result.sort(key=lambda x: x["change_pct"], reverse=True)
        return result[:top_n]

    @staticmethod
    def _board_codes(boards: list[BoardInfo]) -> dict[str, BoardInfo]:
        """去重取板块段（board_list 返回板块+领涨股混合，只保留 881xxx）。"""
        out: dict[str, BoardInfo] = {}
        for b in boards:
            if not b.code.startswith("88"):
                continue
            if b.code not in out or len(b.name) < len(out[b.code].name):
                out[b.code] = b
        return out

    @classmethod
    def _rank_boards(cls, boards: list[BoardInfo], top_n: int) -> list[dict]:
        result: list[dict] = []
        for code, b in list(cls._board_codes(boards).items())[:top_n * 3]:
            if b.pre_close <= 0:
                continue
            result.append({"code": code, "name": b.name, "price": b.price,
                           "change_pct": round((b.price / b.pre_close - 1) * 100, 2)})
        result.sort(key=lambda x: x["change_pct"], reverse=True)
        return result[:top_n]

    # ================================================================== #
    # 七之二、指数成分成交汇总（成分股逐笔 → 每分钟成交量 / 笔数）
    # ================================================================== #

    @staticmethod
    def _index_pair(index: str) -> tuple[int, str]:
        """解析指数标的 → ``(市场号, 6 位代码)``。

        与 :func:`~pytdxdata.symbols.parse_symbol` 的关键区别：**裸 6 位数字
        一律按指数语义解析**，不做「``000xxx`` → 深市股票」的推断 ——
        在指数接口里 ``000001`` 是**上证指数**，不是平安银行 ``sz000001``。

        判定规则（与通达信板块码一致）::

            000xxx / 999xxx / 880xxx  -> 沪市（上证指数 / A股指数 / 板块指数）
            399xxx                    -> 深市（深证成指 / 创业板指）
            899xxx                    -> 北交所（北证50）

        显式前缀 ``sh``/``sz``/``bj`` 优先，例如 ``sz399001``、``sh000300``。
        """
        s = str(index).strip().lower().replace(".", "").replace(":", "")
        if not s:
            raise ValueError("指数标的不能为空")
        prefix_table = {"sh": 1, "sz": 0, "bj": 2}
        if s[:2] in prefix_table:
            code = s[2:]
            if not (code.isdigit() and len(code) == 6):
                raise ValueError(f"非法指数标的: {index!r}（前缀后需 6 位数字）")
            return prefix_table[s[:2]], code
        if not (s.isdigit() and len(s) == 6):
            raise ValueError(f"非法指数标的: {index!r}（需 6 位代码或 sh/sz/bj 前缀）")
        if s.startswith(("000", "999", "880")):
            return 1, s
        if s.startswith("399"):
            return 0, s
        if s.startswith("899"):
            return 2, s
        raise ValueError(f"无法判定指数市场: {index!r}（不是 A股指数代码段）")

    @framed
    async def get_index_members(self, index: str, *, count: int = 100000,
                                fields: Sequence[int] | None = None
                                ) -> list[SecurityQuote]:
        """指数**成分股**（含实时报价）。

        走 MAC ``0x122C`` 板块成分命令，指数代码映射为服务端板块码：``000300`` →
        31300、``399001`` → 30001、``899050`` → 32050（见 :meth:`_convert_board_code`）。
        实测（2026-10-22）：``sh000001`` 2230 只（沪市全部）、``sh000300`` 300 只、
        ``sh000016`` 50 只、``sh000905`` 500 只、``sh000852`` 1000 只、
        ``sz399006`` 100 只、``bj899050`` 50 只。

        参数:
            index: 指数代码，可裸写或带前缀（``"000300"`` / ``"sh000300"``）。
            count: 最多取的成分数（分页上限，默认足够覆盖全部）。
            fields: 附加报价字段位（同 :meth:`get_board_members`）。

        注意：返回的是**当前**成分，指数调仓后历史日期不适用。

        ⚠️ **综合指数的成员名单不完整**（实测 2026-10-22）：``sh000001`` 只返回
        2230 只（2190 A + 40 B），而当日沪市 A 股实有 2318 只；缺的 128 只
        （多为近期科创板/主板新股）当日成交 282 亿，正好对上「指数日线 amount −
        成员日线 amount」的 297 亿（残差 4.9%）。因此
        :meth:`get_index_trade_stats` 对**综合指数**会系统性低估约 4.6%；
        样本指数 ``sh000016``（50 只）/ ``sh000300``（300 只）实测比值
        **1.000000**，不受影响。要精确汇总综指成交，请自行用全市场股票列表。

        用法::

            members = await td.get_index_members("000300")
            syms = [m.symbol for m in members]      # ['sz000001', ...]
        """
        _market, code = self._index_pair(index)
        board_code = self._convert_board_code(code)
        bits = [int(b) for b in fields] if fields else list(_QUOTE_BITS)

        async def fetch() -> list[SecurityQuote]:
            items: list[SecurityQuote] = []
            start = 0
            while start < count:
                batch = await self._execute_mac(MacBoardMembersQuotesCmd(
                    board_code, sort_type=0, start=start,
                    page_size=_QUOTE_PAGE, bits=bits))
                if not batch:
                    break
                items.extend(_quote_from_member(m) for m in batch)
                start += len(batch)
                if len(batch) < _QUOTE_PAGE:
                    break
            return items[:count]

        # 成员列表=分页报价，TTL 5s；fields/count 进键。
        return await self._cache.get_or_fetch_obj(
            CacheKey("index_members", market=_market, code=code, count=count,
                     extra=",".join(map(str, bits))),
            fetch, pack=pack_payload, unpack=unpack_payload)

    @framed
    async def get_index_trade_stats(
        self,
        index: str,
        date: int | None = None,
        *,
        concurrency: int = 24,
        batch_size: int = 50,
        members: Sequence[str] | None = None,
        skip_errors: bool = True,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> IndexTradeStats:
        """按指数**全部成分股**的逐笔汇总出每分钟成交量与成交笔数。

        为什么必须绕这一圈：**通达信协议里指数本身没有成交笔数** —— 指数逐笔的
        ``trade_count`` 是「当时均价 × 1000」，不是笔数（见
        :class:`TransactionRecord` 类注释）。所以「指数笔数」只能用成分股逐笔累加。

        口径校验：``total_amount`` 是**成分股**合计。对「成分 = 指数覆盖面」的指数
        它与指数快照 ``amount`` 完全相等（``sh000016`` 661.34 亿、``sh000300``
        2373.98 亿，比值 1.0000）；但深市 ``399xxx`` 的指数 ``amount`` 是**全板块**
        口径（``sz399001`` = 深市全部股票 5081 亿、``sz399006`` = 创业板全部），
        两者不可直接比。详见 :class:`IndexTradeStats`。

        参数:
            index: 指数代码（``"000300"`` / ``"sh000300"``，规则见 :meth:`_index_pair`）。
            date: ``None`` = 当日；``YYYYMMDD`` = 历史某日（通达信逐笔仅保留最近
                若干交易日，实测 2026-10-22 可回溯到 10-14，更早返回空）。
            concurrency: 逐笔并发数（受 MAC 连接池上限约束，池满自动排队）。
            batch_size: 每批处理的成分数 —— 批内并发拉取、批间串行聚合，
                用于压住内存峰值（全量 tick 不驻留）。
            members: 直接给成分股列表（跳过 :meth:`get_index_members`，
                多日循环时可复用一次成分请求）。
            skip_errors: 单只成分失败是否忽略（默认忽略并计入 ``failed_members``）。
            on_progress: 进度回调 ``(已处理, 总数)``，每批结束调用一次。

        返回:
            :class:`IndexTradeStats`；``minutes`` 是**每分钟增量**，
            「当日截止该分钟累计」用 ``.cumulative()`` / ``.cum_trade_count()``。

        性能（实测 2026-10-22，盘中）:

        ======================  ==========  ============
        指数                    成分数      耗时
        ======================  ==========  ============
        ``sh000016`` 上证50     50          ~5 s
        ``sh000300`` 沪深300    300         ~10 s
        ``sh000001`` 上证指数   2230        ~60-90 s
        ======================  ==========  ============

        **北交所成分没有笔数**（实测 ``trade_count`` 恒 0），此时
        ``trade_count_available`` 为 ``False``，只有成交量可用。

        用法::

            st = await td.get_index_trade_stats("000300")
            for hhmm, cum in st.cum_trade_count():
                print(hhmm, cum)
        """
        started = time.perf_counter()
        market, code = self._index_pair(index)
        idx_text = format_symbol(market, code)

        if members is None:
            members = [m.symbol for m in await self.get_index_members(code)]
        syms = [s for s in members if s]
        total = len(syms)
        if total == 0:
            raise ValueError(f"指数 {index!r} 没有取到成分股")

        vol_by_min: dict[str, float] = {}
        tc_by_min: dict[str, int] = {}
        amt_by_min: dict[str, float] = {}
        active: set[str] = set()
        with_tc: set[str] = set()
        failed = 0
        step = max(1, int(batch_size))
        done = 0
        for i in range(0, total, step):
            batch = syms[i:i + step]
            try:
                ticks = await self.get_ticks(batch, date=date, concurrency=concurrency)
            except Exception:
                if not skip_errors:
                    raise
                # 整批失败 → 退化为逐只重试，避免一只坏股拖垮一批
                ticks = []
                for one in batch:
                    try:
                        ticks.extend(await self.get_ticks(one, date=date))
                    except Exception:
                        failed += 1
            for t in ticks:
                hhmm = t.time[:5]
                vol_by_min[hhmm] = vol_by_min.get(hhmm, 0.0) + t.vol
                # 成分里若混入 ETF/LOF（协议无笔数），不能把占位值累加进笔数
                if getattr(t, "trade_count_available", True):
                    tc_by_min[hhmm] = tc_by_min.get(hhmm, 0) + t.trade_count
                amt_by_min[hhmm] = amt_by_min.get(hhmm, 0.0) + t.price * t.vol * 100.0
                active.add(t.symbol)
                if getattr(t, "trade_count_available", True) and t.trade_count:
                    with_tc.add(t.symbol)
            done += len(batch)
            if on_progress is not None:
                on_progress(min(done, total), total)

        minutes = [
            MinuteTradeStat(time=k, volume=vol_by_min[k],
                            trade_count=tc_by_min[k], amount=amt_by_min[k])
            for k in sorted(vol_by_min)
        ]
        return IndexTradeStats(
            index=idx_text,
            date=date,
            member_count=total,
            active_members=len(active),
            trade_count_members=len(with_tc),
            minutes=minutes,
            total_volume=sum(vol_by_min.values()),
            total_trade_count=sum(tc_by_min.values()),
            total_amount=sum(amt_by_min.values()),
            failed_members=failed,
            elapsed=time.perf_counter() - started,
        )

    @framed
    async def get_index_trade_stats_multi(
        self,
        index: str,
        dates: Sequence[int | None],
        *,
        concurrency: int = 24,
        batch_size: int = 50,
        skip_errors: bool = True,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> list[IndexTradeStats]:
        """多日批量版 :meth:`get_index_trade_stats`（成分只取一次）。

        用于「近 N 日同时点累计平均笔数」这类基准曲线：一次拿到 N 天数据，
        避免每天重复请求成分表。

        用法::

            # 最近 5 个交易日的笔数曲线（日期自己给，节假日请自行跳过）
            stats = await td.get_index_trade_stats_multi(
                "000300", [20261016, 20261019, 20261020, 20261021, 20261022])
        """
        market, code = self._index_pair(index)
        members = [m.symbol for m in await self.get_index_members(code)]
        out: list[IndexTradeStats] = []
        for d in dates:
            out.append(await self.get_index_trade_stats(
                code, d, concurrency=concurrency, batch_size=batch_size,
                members=members, skip_errors=skip_errors,
                on_progress=on_progress))
        return out

    # ================================================================== #
    # 八、服务器文件（原始字节 + 解析）
    # ================================================================== #

    async def get_file(self, name: str) -> bytes:
        """下载服务器文件原始字节（按文件名自动选通道）。

        - ``block_*.dat`` —— 板块文件（标准 0x1869/0x186A，先查元数据再分块）
        - ``tdxhy.cfg`` / ``tdxfin/*`` —— 报告财务文件（标准 0x06B9，分块）
        - 其他 —— MAC 远程文件（0x1215 查元数据 + 0x1217 分块）

        通常不用直接调它：板块/行业/财报都有解析好的 ``get_*_parsed``。
        文件内容缓存 1 天（block/tdxhy/财报文件基本静态）。
        """
        base = str(name).strip()
        return await self._cache.get_or_fetch(
            CacheKey("file", extra=base),
            lambda: self._fetch_file(base))

    async def _fetch_file(self, base: str) -> bytes:
        """get_file 的回源实现（按文件名选通道分块下载）。"""
        low = base.lower()
        if low.startswith("block_"):
            meta = await self._execute_standard(GetBlockInfoMetaCmd(base))
            if meta is None:
                return b""
            return await self._download(
                self._execute_standard,
                lambda pos, idx, n: GetBlockInfoCmd(base, pos, n), meta.size)
        if low.startswith("tdx"):
            return await self._download(
                self._execute_standard,
                lambda pos, idx, n: GetReportFileCmd(base, pos, n), 0)
        meta = await self._execute_mac(MacFileListCmd(base))
        size = meta.size if meta else 0
        return await self._download(
            self._execute_mac,
            lambda pos, idx, n: MacFileDownloadCmd(base, idx, pos, n), size)

    async def _download(self, run, make_cmd, size: int, *,
                        chunk: int = 30000) -> bytes:
        """分块下载（``size<=0`` 时翻到空块为止）。"""
        data = bytearray()
        pos = 0
        idx = 1
        while size <= 0 or pos < size:
            part = await run(make_cmd(pos, idx, chunk))
            if not part:
                break
            data.extend(part)
            pos += len(part)
            idx += 1
            if len(part) < chunk:
                break
        return bytes(data)

    @framed
    async def get_block_parsed(self, filename: str) -> list[TdxBlock]:
        """板块文件 -> ``list[TdxBlock]``（板块名/类别/成分股）。

        常用文件名：``block_zs.dat``（行业）/ ``block_gn.dat``（概念）/ ``block_fg.dat``（风格）。
        category 由文件名推断（0=行业 1=地域 2=概念 3=风格）。
        """
        from .codec.block import parse_block_dat
        return parse_block_dat(await self.get_file(filename), filename)

    async def get_industry_map(self) -> dict[str, IndustryInfo]:
        """tdxhy.cfg -> ``{6位代码: IndustryInfo}``（通达信 + 申万行业）。"""
        from .codec.industry import parse_tdxhy_cfg
        return parse_tdxhy_cfg(await self.get_file("tdxhy.cfg"))

    @framed
    async def get_financial_file_infos(self) -> list[FinancialFileInfo]:
        """tdxfin/gpcw.txt -> ``list[FinancialFileInfo]``（文件名/MD5/大小）。"""
        from .codec.financial import parse_financial_file_list
        return parse_financial_file_list(await self.get_file("tdxfin/gpcw.txt"))

    @framed
    async def get_financial_records_parsed(self, filename: str) -> list[FinancialRecord]:
        """财报数据解析 -> ``list[FinancialRecord]``。

        可直接把 :meth:`get_financial_file_infos` 条目里的 ``filename`` 原样传进来：
        内部会自动纠正「索引名与服务器实际文件名不一致」的问题（索引写
        ``gpcwYYYYMMDD.zip`` 且不带 ``tdxfin/`` 前缀，服务器实际只提供未压缩的
        ``tdxfin/gpcwYYYYMMDD.dat``），并兼容 zip 包与未压缩 dat 两种形态。

        报告期优先取文件名中的 8 位日期，缺失时回退到 .dat 头部内嵌值。
        """
        from .codec.financial import parse_financial_dat

        dat_data = await self._fetch_financial_dat(filename)
        if not dat_data:
            return []
        match = re.search(r"(\d{8})", str(filename))
        report_date = int(match.group(1)) if match else 0
        return parse_financial_dat(dat_data, report_date)

    async def _fetch_financial_dat(self, filename: str) -> bytes:
        """[内部] 取回 gpcw 财报 ``.dat`` 原始字节，自动纠正服务器文件名差异。

        ``tdxfin/gpcw.txt`` 索引声明的名字（``gpcwYYYYMMDD.zip``、无目录前缀）与服务器
        实际提供的文件（``tdxfin/gpcwYYYYMMDD.dat``、未压缩）不一致，且对不存在的名字
        服务器**不报错、只回 0~1 字节空壳**。这里按候选名逐个尝试，并校验取回的字节
        是否真的是 ``.dat``，返回第一个有效结果；全部失败返回 ``b""``。

        候选顺序：索引声明的 ``.zip`` → 服务器实际的 ``.dat`` → 调用方原样名字（兜底）。
        """
        from .codec.financial import extract_gpcw_dat

        raw = str(filename).strip().replace("\\", "/")
        base = raw.rsplit("/", 1)[-1]
        stem = re.sub(r"\.(?:zip|dat)$", "", base, flags=re.IGNORECASE)
        candidates = list(dict.fromkeys([
            f"tdxfin/{stem}.zip",
            f"tdxfin/{stem}.dat",
            base,
        ]))
        for name in candidates:
            try:
                blob = await self.get_file(name)
            except (ConnectionError, OSError, TimeoutError,
                    TdxDecodeError, ValueError, PoolTimeoutError) as exc:
                # 单个候选取回失败就换下一个（服务器对不存在的名字不一定报错）
                log.debug("财报候选 %s 取回失败: %s", name, str(exc)[:80])
                continue
            dat = extract_gpcw_dat(blob)
            if dat:
                log.debug("财报文件命中: %s（%d 字节）", name, len(dat))
                return dat
            log.debug("财报候选 %s 非有效 gpcw 数据（%d 字节），继续尝试",
                      name, len(blob))
        return b""

    # ================================================================== #
    # 内部执行（连接池 + 失败换连接 + 分页）
    # ================================================================== #

    async def _execute_standard(self, cmd) -> object:
        """标准通道单命令执行（带连接池+失败换连接）。"""
        pc = await self._std_pool.acquire()
        try:
            for attempt in range(3):
                try:
                    return await pc.execute(cmd)
                except Exception:
                    if attempt >= 2:
                        raise
                    await self._std_pool.release(pc, broken=True)
                    pc = await self._std_pool.acquire()
        finally:
            await self._std_pool.release(pc)

    async def _execute_mac(self, cmd) -> object:
        """MAC通道单命令执行（带连接池+失败换连接）。"""
        pc = await self._mac_pool.acquire()
        try:
            for attempt in range(3):
                try:
                    return await pc.execute(cmd)
                except Exception:
                    if attempt >= 2:
                        raise
                    await self._mac_pool.release(pc, broken=True)
                    pc = await self._mac_pool.acquire()
        finally:
            await self._mac_pool.release(pc)

    async def _execute_ex(self, cmd) -> object:
        """EX扩展市场单命令执行（连接池+失败/空结果重建）。"""
        conn = await self._ex_pool.acquire()
        try:
            for attempt in range(3):
                try:
                    result = await conn.execute(cmd)
                    # 空结果可能是login会话失效（服务器静默返回0条）→ 新连接重试
                    if result in (None, []) and attempt < 2:
                        await self._ex_pool.release(conn, broken=True)
                        conn = await self._ex_pool.acquire()
                        continue
                    return result
                except Exception:
                    if attempt >= 2:
                        raise
                    await self._ex_pool.release(conn, broken=True)
                    conn = await self._ex_pool.acquire()
        finally:
            await self._ex_pool.release(conn)

    async def _fetch_paginated(self, route: str, make_cmd, spec: PageSpec,
                               *, concurrency: int | None = None) -> bytes:
        pag = self._paginator_mac if route == "mac" else self._paginator_std
        result = await pag.fetch_all(make_cmd, spec, concurrency=concurrency)
        return pack_payload(result)

    async def _fetch_paginated_list(self, route: str, make_cmd, spec: PageSpec,
                                    *, concurrency: int | None = None) -> list:
        """分页拉取，直接返回列表（避免 pack/unpack 序列化开销）。"""
        pag = self._paginator_mac if route == "mac" else self._paginator_std
        return await pag.fetch_all(make_cmd, spec, concurrency=concurrency)

    async def _fetch_mac_bars_serial(self, make_cmd, total: int, *,
                                     start: int = 0, page_size: int = 700) -> bytes:
        """MAC K线串行分页（单连接），避免多服务器数据深度不一致导致空洞。"""
        pc = await self._mac_pool.acquire()
        try:
            result: list = []
            while start < total:
                cnt = min(page_size, total - start)
                cmd = make_cmd(start, cnt)
                for attempt in range(3):
                    try:
                        bars = await pc.execute(cmd)
                        break
                    except Exception:
                        if attempt >= 2:
                            raise
                        await self._mac_pool.release(pc, broken=True)
                        pc = await self._mac_pool.acquire()
                        bars = []
                if not bars:
                    break
                result.extend(bars)
                start += len(bars)
                if len(bars) < cnt:
                    break
            return pack_payload(result)
        finally:
            await self._mac_pool.release(pc)

    async def _fetch_paginated_ex(self, make_cmd, spec: PageSpec) -> list:
        """EX通道分页拉取（串行逐页，扩展市场页数少）。"""
        result = []
        start = 0
        for _ in range(spec.max_pages if spec.max_pages else 64):
            if spec.total is not None and start >= spec.total:
                break
            cnt = spec.page_size
            if spec.total is not None:
                cnt = min(cnt, spec.total - start)
            items = await self._execute_ex(make_cmd(start, cnt))
            if items is None:
                break
            result.extend(items)
            start += len(items)
            if not items or (spec.stop_when_short and len(items) < cnt):
                break
        return result

    @staticmethod
    def _convert_board_code(board_symbol: str) -> int:
        """板块代码转换（881001→20686 等，参照 easy-tdx）。"""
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

    # ================================================================== #
    # 九、旧接口（deprecated 别名；入参沿用旧口径，1.0 移除）
    # ================================================================== #

    @framed
    async def get_kline(self, market, code, period, *, start: int = 0,
                        count: int = 800, adjust: Adjust | None = None,
                        start_date: datetime | None = None,
                        end_date: datetime | None = None) -> list[SecurityBar]:
        """已废弃 -> :meth:`get_bars`。"""
        _deprecated("get_kline", "get_bars")
        return await self.get_bars(format_symbol(int(market), code), period,
                                   start=start, count=count, adjust=adjust,
                                   start_date=start_date, end_date=end_date)

    @framed
    async def get_kline_since(self, market, code, period, since: datetime,
                              adjust: Adjust | None = None) -> list[SecurityBar]:
        """已废弃 -> :meth:`get_bars`（``start_date=since``）。"""
        _deprecated("get_kline_since", "get_bars(start_date=...)")
        return await self.get_bars(format_symbol(int(market), code), period,
                                   start_date=since, adjust=adjust)

    @framed
    async def get_kline_batch(self, stocks, period, *, start: int = 0,
                              count: int = 800, adjust: Adjust | None = None,
                              concurrency: int = 6) -> dict[str, list[SecurityBar]]:
        """已废弃 -> :meth:`get_bars`（返回值由 ``{code: bars}`` 变为平铺列表）。"""
        _deprecated("get_kline_batch", "get_bars")
        bars = await self.get_bars(
            [format_symbol(int(m), c) for m, c in stocks], period, start=start,
            count=count, adjust=adjust, concurrency=concurrency)
        out: dict[str, list[SecurityBar]] = {}
        for b in bars:
            out.setdefault(b.code, []).append(b)
        return out

    @framed
    async def get_index_kline(self, market, code, period, *, start: int = 0,
                              count: int = 800) -> list[SecurityBar]:
        """已废弃 -> :meth:`get_bars`（指数自动识别，无需单独接口）。"""
        _deprecated("get_index_kline", "get_bars")
        return await self.get_bars(format_symbol(int(market), code), period,
                                   start=start, count=count)

    async def get_stock_kline_with_indicators(self, market, code, indicators, *,
                                              period: KlinePeriod = KlinePeriod.DAY,
                                              count: int = 30,
                                              adjust: Adjust | None = None,
                                              params: dict | None = None) -> dict:
        """已废弃 -> :meth:`get_indicators`。"""
        _deprecated("get_stock_kline_with_indicators", "get_indicators")
        sets = await self.get_indicators(format_symbol(int(market), code), indicators,
                                         period=period, count=count, adjust=adjust,
                                         params=params)
        one = sets[0]
        return {"bars": one.bars, "indicators": one.indicators}

    @framed
    async def get_stock_quotes(self, stocks, bits=None) -> list[SecurityQuote]:
        """已废弃 -> :meth:`get_quotes`（``fields=bits``）。"""
        _deprecated("get_stock_quotes", "get_quotes")
        return await self.get_quotes([format_symbol(int(m), c) for m, c in stocks],
                                     fields=bits)

    @framed
    async def get_stock_quotes_list(self, category: int, *, start: int = 0,
                                    count: int = 80, sort_type: int = 0
                                    ) -> list[SecurityQuote]:
        """已废弃 -> :meth:`get_board_members`（分类码 = 板块码口径）。"""
        _deprecated("get_stock_quotes_list", "get_board_members")
        return await self._board_members_raw(category, start=start, count=count,
                                             sort_type=sort_type)

    @framed
    async def get_transactions(self, market, code, *, date: int | None = None,
                               start: int = 0, count: int = 2000
                               ) -> list[TransactionRecord]:
        """已废弃 -> :meth:`get_ticks`。"""
        _deprecated("get_transactions", "get_ticks")
        return await self.get_ticks(format_symbol(int(market), code), date=date,
                                    start=start, count=count)

    @framed
    async def get_minute(self, market, code, *, date: int | None = None
                         ) -> list[MinuteBar]:
        """已废弃 -> :meth:`get_minutes`。"""
        _deprecated("get_minute", "get_minutes")
        return await self.get_minutes(format_symbol(int(market), code), date=date)

    @framed
    async def get_minute_batch(self, stocks, *, date: int | None = None,
                               concurrency: int = 6) -> dict[str, list[MinuteBar]]:
        """已废弃 -> :meth:`get_minutes`（返回值由 ``{code: bars}`` 变为平铺列表）。"""
        _deprecated("get_minute_batch", "get_minutes")
        bars = await self.get_minutes([format_symbol(int(m), c) for m, c in stocks],
                                      date=date, concurrency=concurrency)
        out: dict[str, list[MinuteBar]] = {}
        for b in bars:
            out.setdefault(b.code, []).append(b)
        return out

    async def get_chart_sampling(self, market, code) -> list[float]:
        """已废弃 -> :meth:`get_minutes`（``sampling=True``）。"""
        _deprecated("get_chart_sampling", "get_minutes(sampling=True)")
        bars = await self.get_minutes(format_symbol(int(market), code), sampling=True)
        return [b.price for b in bars]

    async def get_security_count(self, market) -> int:
        """已废弃 -> ``len(get_universe(...))``。"""
        _deprecated("get_security_count", "get_universe")
        return await self._security_count(int(market))

    @framed
    async def get_security_list(self, market, *, start: int = 0,
                                count: int | None = None) -> list[SecurityInfo]:
        """已废弃 -> :meth:`get_universe`（本地切片 ``[start:start+count]``）。"""
        _deprecated("get_security_list", "get_universe")
        items = await self.get_universe(market_name(int(market)))
        return items[start:] if count is None else items[start:start + count]

    @framed
    async def get_security_list_all(self, market) -> list[SecurityInfo]:
        """已废弃 -> :meth:`get_universe`。"""
        _deprecated("get_security_list_all", "get_universe")
        return await self.get_universe(market_name(int(market)))

    async def get_financial_file_list(self) -> list[str]:
        """已废弃 -> :meth:`get_financial_file_infos`（返回 ``FinancialFileInfo``）。"""
        _deprecated("get_financial_file_list", "get_financial_file_infos")
        raw = await self.get_file("tdxfin/gpcw.txt")
        text = raw.decode("gbk", errors="replace")
        return [l.strip() for l in text.splitlines() if l.strip()]

    async def get_financial_records(self, filename: str) -> bytes:
        """已废弃 -> :meth:`get_financial_records_parsed`。

        返回 gpcw 财报 ``.dat`` 原始字节（服务器给未压缩 ``.dat`` 时自动回退，
        不再像旧实现那样静默返回 0~1 字节空壳）；取不到时返回 ``b""``。
        """
        _deprecated("get_financial_records", "get_financial_records_parsed")
        return await self._fetch_financial_dat(filename)

    async def get_company_info_category(self, market, code) -> list:
        """已废弃 -> :meth:`get_f10`。"""
        _deprecated("get_company_info_category", "get_f10")
        return await self.get_f10(format_symbol(int(market), code))

    async def get_company_info_content(self, market, code, filename: str,
                                       offset: int = 0, length: int = 65535) -> str:
        """已废弃 -> :meth:`get_f10`。"""
        _deprecated("get_company_info_content", "get_f10")
        return await self.get_f10(format_symbol(int(market), code), filename,
                                  offset=offset, length=length)

    async def get_block_info(self, filename: str) -> bytes:
        """已废弃 -> :meth:`get_file`。"""
        _deprecated("get_block_info", "get_file")
        return await self.get_file(filename)

    async def get_report_file(self, filename: str) -> bytes:
        """已废弃 -> :meth:`get_file`。"""
        _deprecated("get_report_file", "get_file")
        return await self.get_file(filename)

    async def get_file_meta(self, filename: str):
        """已废弃 -> :meth:`get_file`（直接取内容）。"""
        _deprecated("get_file_meta", "get_file")
        return await self._execute_mac(MacFileListCmd(filename))

    async def download_file(self, filename: str, filesize: int = 0) -> bytes:
        """已废弃 -> :meth:`get_file`。"""
        _deprecated("download_file", "get_file")
        return await self.get_file(filename)

    @framed
    async def get_board_list(self, board_type: int | str = 0,
                             count: int = 10000) -> list[BoardInfo]:
        """已废弃 -> :meth:`get_boards`。"""
        _deprecated("get_board_list", "get_boards")
        return await self.get_boards(board_type, count=count)

    @framed
    async def get_belong_board(self, market, code) -> list[BelongBoard]:
        """已废弃 -> :meth:`get_board_of`。"""
        _deprecated("get_belong_board", "get_board_of")
        return await self.get_board_of(format_symbol(int(market), code))

    async def get_symbol_info(self, market, code) -> SymbolSnapshot | None:
        """已废弃 -> :meth:`get_snapshot`（旧版返回单个对象）。"""
        _deprecated("get_symbol_info", "get_snapshot")
        items = await self.get_snapshot(format_symbol(int(market), code))
        return items[0] if items else None

    @framed
    async def get_goods_list(self, market, start: int = 0,
                             count: int = 100) -> list[SecurityInfo]:
        """已废弃 -> :meth:`get_universe`（扩展到 ``SecurityInfo`` 统一模型）。"""
        _deprecated("get_goods_list", "get_universe")
        items = await self._universe_ex(int(market))
        return items[start:start + count]

    async def get_goods_count(self, market: int | None = None) -> int:
        """已废弃 -> ``len(get_universe(...))``。"""
        _deprecated("get_goods_count", "get_universe")
        if market is None:
            return len(await self._ex_all())
        return len(await self._universe_ex(int(market)))

    @framed
    async def get_goods_quotes(self, stocks, bits=None) -> list[SecurityQuote]:
        """已废弃 -> :meth:`get_quotes`。"""
        _deprecated("get_goods_quotes", "get_quotes")
        return await self.get_quotes([format_symbol(int(m), c) for m, c in stocks],
                                     fields=bits)

    @framed
    async def get_goods_quotes_list(self, market, count: int = 80
                                    ) -> list[SecurityQuote]:
        """已废弃 -> :meth:`get_quotes`（或 ``get_universe`` 取清单后自选）。"""
        _deprecated("get_goods_quotes_list", "get_quotes")
        items = await self._universe_ex(int(market))
        if not items:
            return []
        return await self.get_quotes([it.symbol for it in items[:count]])

    async def get_goods_chart_sampling(self, market, code) -> list[float]:
        """已废弃 -> :meth:`get_minutes`（``sampling=True``）。"""
        _deprecated("get_goods_chart_sampling", "get_minutes(sampling=True)")
        bars = await self.get_minutes(format_symbol(int(market), code), sampling=True)
        return [b.price for b in bars]

    @framed
    async def get_goods_tick_chart(self, market, code,
                                   ymd: int = 0) -> list[MinuteBar]:
        """已废弃 -> :meth:`get_minutes`（扩展到统一分时模型）。"""
        _deprecated("get_goods_tick_chart", "get_minutes")
        return await self.get_minutes(format_symbol(int(market), code),
                                      date=ymd or None)

    @framed
    async def get_goods_transaction(self, market, code, *, ymd: int = 0,
                                    start: int = 0, count: int = 1800
                                    ) -> list[TransactionRecord]:
        """已废弃 -> :meth:`get_ticks`（扩展到统一逐笔模型）。"""
        _deprecated("get_goods_transaction", "get_ticks")
        return await self.get_ticks(format_symbol(int(market), code),
                                    date=ymd or None, start=start, count=count)

    @framed
    async def get_goods_transaction_all(self, market, code,
                                        ymd: int = 0) -> list[TransactionRecord]:
        """已废弃 -> :meth:`get_ticks`（``count=None`` 即全量翻页）。"""
        _deprecated("get_goods_transaction_all", "get_ticks(count=None)")
        return await self.get_ticks(format_symbol(int(market), code),
                                    date=ymd or None, count=None)

    async def _board_members_raw(self, board_code: int, *, start: int = 0,
                                 count: int = 80, sort_type: int = 0
                                 ) -> list[SecurityQuote]:
        """按原始板块/分类码取成分报价（旧分类报价接口用）。"""
        items: list[SecurityQuote] = []
        offset = start
        while len(items) < count:
            batch = await self._execute_mac(MacBoardMembersQuotesCmd(
                board_code, sort_type=sort_type, start=offset,
                page_size=min(_QUOTE_PAGE, count - len(items))))
            if not batch:
                break
            items.extend(_quote_from_member(m) for m in batch)
            offset += len(batch)
            if len(batch) < _QUOTE_PAGE:
                break
        return items


