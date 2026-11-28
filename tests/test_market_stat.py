"""全市场统计回归：880005/880001/880006 的报价字段是家数，不是价格。

历史 bug：``get_market_stat()`` 把四个家数字段都乘了 10（v0.4.0 起），
2026-11-27 用 ftshare ``stock_market(ChinaStock)`` 逐字段核对时抓到：
协议原值 price=5382 / open=181 / total=5581 与外部源上涨/下跌/总数完全一致，
乘 10 后全部虚高一个数量级。本文件把「协议原值直接透出」锁死。

口径备注：通达信恒等式是
    股票总数 = 上涨家数 + 下跌家数 + 平盘家数 + 当日无成交家数
所以 ``total_count - up_count - down_count - flat_count`` 可以大于 0，
那是「当日无成交」，不是本接口的 bug，也不要把差额塞进 flat_count。
"""
from __future__ import annotations

from unittest import mock

import pytest

from pytdxdata import TdxData
from pytdxdata.models import SecurityQuote


def _quote(code: str, price: float, *, open_: float = 0.0,
           high: float = 0.0, low: float = 0.0) -> SecurityQuote:
    return SecurityQuote(
        market=1, code=code, price=price, pre_close=price,
        open=open_, high=high, low=low,
        vol=1_405_490_692.0, amount=2_017_282_228_224.0,
        s_vol=0.0, b_vol=0.0,
    )


@pytest.mark.asyncio
async def test_market_stat_uses_raw_counts() -> None:
    """真实盘后快照（2026-11-27）：家数不做任何标度换算。"""
    quotes = [
        _quote("880005", 5382.0, open_=181.0, high=5581.0, low=13.0),
        _quote("880001", 9969.36),
        _quote("880006", 426.0, open_=0.01),
    ]
    td = TdxData()
    with mock.patch.object(
        td, "get_quotes", new=mock.AsyncMock(return_value=quotes)
    ) as get_quotes:
        stat = await td.get_market_stat()

    get_quotes.assert_awaited_once_with(["sh880005", "sh880001", "sh880006"])
    assert stat.up_count == 5382          # 不是 53820
    assert stat.down_count == 181         # 不是 1810
    assert stat.flat_count == 13          # 不含当日无成交的 5 家
    assert stat.total_count == 5581       # 不是 55810
    assert stat.limit_up_count == 426     # 不是 4260
    assert stat.limit_down_count == 0     # 协议原值 0.01，取整为 0
    assert stat.total_amount == 2_017_282_228_224.0
    assert stat.total_vol == 1_405_490_692.0
    assert stat.total_market_cap == pytest.approx(9969.36 * 1e10)

    # 恒等式：差额是「当日无成交家数」，属于口径差异而非解析错误。
    no_trade = stat.total_count - (stat.up_count + stat.down_count + stat.flat_count)
    assert no_trade == 5


@pytest.mark.asyncio
async def test_market_stat_partial_quotes() -> None:
    """只拿到部分统计指数时，缺失项保持模型默认值 0。"""
    td = TdxData()
    with mock.patch.object(
        td, "get_quotes", new=mock.AsyncMock(
            return_value=[_quote("880005", 7.0, open_=2.0, high=9.0, low=0.0)]
        )
    ):
        stat = await td.get_market_stat()

    assert stat.up_count == 7
    assert stat.down_count == 2
    assert stat.flat_count == 0
    assert stat.total_count == 9
    assert stat.total_market_cap == 0.0
    assert stat.limit_up_count == 0
    assert stat.limit_down_count == 0
