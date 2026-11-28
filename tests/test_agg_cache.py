"""聚合接口缓存行为测试（1.0.0 M5）。

覆盖：各聚合接口二次调用命中缓存（回源计数=1）、
多标的并发回源、键隔离（不同参数不串味）、失效后重取。
"""
from __future__ import annotations

import asyncio

import pytest

from pytdxdata import _native
from pytdxdata.api import TdxData

pytestmark = pytest.mark.asyncio


@pytest.fixture
def td():
    """纯内存缓存的 TdxData（不联网，_execute_* 由测试逐个替换）。"""
    return TdxData(cache_dir=None)


class TestFileCache:
    async def test_get_file_cached(self, td):
        calls: list[str] = []

        async def fake_fetch(name: str) -> bytes:
            calls.append(name)
            return b"payload"

        td._fetch_file = fake_fetch  # type: ignore[method-assign]
        r1 = await td.get_file("block_gn.dat")
        r2 = await td.get_file("block_gn.dat")
        assert r1 == r2 == b"payload"
        assert calls == ["block_gn.dat"], "第二次应命中缓存"

    async def test_get_file_key_by_name(self, td):
        calls: list[str] = []

        async def fake_fetch(name: str) -> bytes:
            calls.append(name)
            return name.encode()

        td._fetch_file = fake_fetch  # type: ignore[method-assign]
        await td.get_file("a.dat")
        await td.get_file("b.dat")
        assert calls == ["a.dat", "b.dat"], "不同文件名不共享缓存"

    async def test_get_file_invalidate(self, td):
        calls: list[str] = []

        async def fake_fetch(name: str) -> bytes:
            calls.append(name)
            return str(len(calls)).encode()

        td._fetch_file = fake_fetch  # type: ignore[method-assign]
        await td.get_file("x.dat")
        await td.get_file("x.dat")
        n = await td._cache.invalidate("file")
        assert n == 1
        await td.get_file("x.dat")
        assert calls == ["x.dat", "x.dat"], "失效后必须重新回源"


class TestServerInfoCache:
    async def test_server_info_cached(self, td):
        calls = {"n": 0}

        async def fake_exec(cmd):
            calls["n"] += 1
            from pytdxdata.models import ServerInfo
            return ServerInfo(date=20261128, last_trade_date=20261127)

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        i1 = await td.get_server_info()
        i2 = await td.get_server_info()
        assert i1 == i2
        assert calls["n"] == 1, "二次调用应命中缓存"


class TestUnusualCache:
    async def test_unusual_cached_by_params(self, td):
        calls: list[tuple] = []

        async def fake_exec(cmd):
            calls.append((type(cmd).__name__, cmd.market, cmd.start, cmd.count))
            return []

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        await td.get_unusual("sh")
        await td.get_unusual("sh")
        # market="sh" 只查一个市场 → 2 次调用（每次 1 个市场请求），第二次全命中
        assert len(calls) == 1, f"第二次应命中缓存，实际 {len(calls)} 次"
        await td.get_unusual("sh", count=100)
        assert len(calls) == 2, "count 不同 → 不同键"


class TestBoardsCache:
    async def test_boards_cached_with_count_in_key(self, td):
        calls: list[int] = []

        async def fake_exec(cmd):
            calls.append(cmd.start)
            return []  # 空页立即终止分页

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        await td.get_boards("all")
        await td.get_boards("all")
        assert len(calls) == 1, "同参数二次调用命中缓存"
        await td.get_boards("all", count=200)
        assert len(calls) == 2, "count 进键，不同分页深度不串味"


class TestSerialEndpointsGather:
    async def test_auction_multi_symbol_concurrent(self, td):
        """多标的并发回源：全部取到，顺序与入参一致。"""
        seen: list[str] = []

        async def fake_exec(cmd):
            seen.append(f"{cmd.market}:{cmd.code}")
            from pytdxdata.models import AuctionItem
            return [AuctionItem(time="09:25:00", price=10.0,
                                matched=100, unmatched=50)]

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        out = await td.get_auction(["sh600000", "sz000001", "sh600519"])
        assert len(out) == 3
        assert [o.symbol for o in out] == ["sh600000", "sz000001", "sh600519"]
        assert len(seen) == 3

        # 二次调用（部分重叠）：已缓存的 symbol 不回源
        out2 = await td.get_auction(["sh600000", "sz000002"])
        assert len(out2) == 2
        assert len(seen) == 4, "只有新 symbol sz000002 回源"

    async def test_capital_flow_multi_symbol(self, td):
        async def fake_exec(cmd):
            from pytdxdata.models import CapitalFlow
            return CapitalFlow(
                market=cmd.market, code=cmd.code,
                main_buy=0.0, main_sell=0.0, retail_buy=0.0,
                retail_sell=0.0, buy5=0.0, sell5=0.0,
                big5=0.0, mid5=0.0)

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        out = await td.get_capital_flow(["sh600000", "sz000001"])
        assert len(out) == 2
        assert [o.symbol for o in out] == ["sh600000", "sz000001"]
        # 二次全命中
        out2 = await td.get_capital_flow(["sh600000", "sz000001"])
        assert len(out2) == 2

    async def test_board_of_multi_symbol(self, td):
        async def fake_exec(cmd):
            from pytdxdata.models import BelongBoard
            return [BelongBoard(market=cmd.market, board_code="881001",
                                board_name="测试板块", close=1.0,
                                pre_close=1.0)]

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        out = await td.get_board_of(["sh600000", "sz000001"])
        assert len(out) == 2
        out2 = await td.get_board_of(["sh600000", "sz000001"])
        assert len(out2) == 2


class TestMembersCache:
    async def test_board_members_cached(self, td):
        calls = {"n": 0}

        async def fake_exec(cmd):
            calls["n"] += 1
            return []  # 空页终止

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        await td.get_board_members("881001")
        await td.get_board_members("881001")
        assert calls["n"] == 1, "二次调用命中缓存"
        # fields 不同 → 不同键
        await td.get_board_members("881001", fields=[0x38])
        assert calls["n"] == 2

    async def test_index_members_cached(self, td):
        calls = {"n": 0}

        async def fake_exec(cmd):
            calls["n"] += 1
            return []

        td._execute_mac = fake_exec  # type: ignore[method-assign]
        await td.get_index_members("000016")
        await td.get_index_members("000016")
        assert calls["n"] == 1
        await td.get_index_members("000300")
        assert calls["n"] == 2, "不同指数不共享缓存"


class TestF10Cache:
    async def test_f10_cached_per_section(self, td):
        calls: list[tuple] = []

        async def fake_exec(cmd):
            calls.append(type(cmd).__name__)
            return [] if type(cmd).__name__ == "GetCompanyInfoCategoryCmd" else "body"

        td._execute_standard = fake_exec  # type: ignore[method-assign]
        cat1 = await td.get_f10("sh600000")
        cat2 = await td.get_f10("sh600000")
        assert calls == ["GetCompanyInfoCategoryCmd"], "目录二次调用命中"
        body1 = await td.get_f10("sh600000", section="600000.txt")
        body2 = await td.get_f10("sh600000", section="600000.txt")
        assert calls.count("GetCompanyInfoContentCmd") == 1, "正文二次调用命中"
        assert cat1 == cat2 and body1 == body2 == "body"


class TestNativeBackendAvailable:
    async def test_backend_is_native_when_extension_present(self):
        """HAS_NATIVE 环境下装配必须走 Rust 后端（防止静默回退）。"""
        if not _native.HAS_NATIVE:
            pytest.skip("无 Rust 扩展")
        from pytdxdata.cache.native_adapter import make_cache
        assert type(make_cache(None)).__name__ == "NativeCacheAdapter"
