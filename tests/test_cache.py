"""缓存单元测试：TTL/LRU/双层/single-flight"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import pytest

from pytdxdata.cache.disk import DiskCache
from pytdxdata.cache.key import CacheKey
from pytdxdata.cache.manager import CacheManager
from pytdxdata.cache.memory import MemoryCache
from pytdxdata.cache.ttl import ttl_for


# ---------- CacheKey ----------

def test_key_roundtrip():
    k = CacheKey("kline", 1, "600000", "DAY", 0, 2400, "QFQ")
    s = k.to_str()
    assert CacheKey.from_str(s) == k


def test_quote_key_order_independent():
    a = CacheKey.quote_key([(0, "000001"), (1, "600000")])
    b = CacheKey.quote_key([(1, "600000"), (0, "000001")])
    assert a.to_str() == b.to_str()


# ---------- TTL ----------

def test_ttl_quote():
    assert ttl_for("quote") == 5.0


def test_ttl_kline_minute():
    assert ttl_for("kline", period="MIN_1") == 60.0


def test_ttl_kline_day():
    t = ttl_for("kline", period="DAY")
    assert 0 < t <= 12 * 3600


def test_ttl_hist_transaction_permanent():
    assert ttl_for("transaction", date=20260101) == 0.0


def test_ttl_today_transaction():
    assert ttl_for("transaction") == 60.0


def test_ttl_aggregation_categories():
    """聚合接口类目 TTL：与 rust/tdx-cache/src/ttl.rs 的同名测试同表（交叉断言）。"""
    cases = {
        "file": 86400.0,
        "board_members": 5.0,
        "index_members": 5.0,
        "f10": 86400.0,
        "server_info": 60.0,  # 含「当日/上一交易日」，跨日必须失效
        "boards": 60.0,
        "auction": 60.0,
        "flow": 60.0,
        "board_of": 60.0,
        "unusual": 60.0,
    }
    for cat, want in cases.items():
        assert ttl_for(cat) == want, f"TTL 分级与 Rust 不一致: {cat}"


# ---------- MemoryCache ----------

def test_memory_ttl_expiry():
    mc = MemoryCache()
    mc.set("k", b"v", ttl=0.1)
    assert mc.get("k") == b"v"
    import time
    time.sleep(0.15)
    assert mc.get("k") is None


def test_memory_lru_eviction():
    mc = MemoryCache(max_entries=2)
    mc.set("a", b"1", 10)
    mc.set("b", b"2", 10)
    mc.set("c", b"3", 10)
    assert len(mc) <= 2
    assert mc.get("a") is None  # 最旧被逐出


def test_memory_permanent():
    mc = MemoryCache()
    mc.set("k", b"v", ttl=0)  # 永久
    assert mc.get("k") == b"v"


# ---------- CacheManager + single-flight ----------

def _make_mgr(disk_path: Path | None, *, native: bool):
    """构造指定后端的缓存管理器（接口同为 get_or_fetch/get/invalidate）。"""
    if native:
        from pytdxdata.cache.native_adapter import NativeCacheAdapter
        return NativeCacheAdapter(disk_path)
    disk = DiskCache(disk_path) if disk_path is not None else None
    return CacheManager(MemoryCache(), disk=disk)


# 后端矩阵：纯 Python 实现 + Rust NativeCache（编排下沉后的双实现同规约）。
_BACKENDS = ["python"]
try:
    from pytdxdata import _native as _n
    if _n.HAS_NATIVE:
        _BACKENDS.append("native")
except ImportError:  # pragma: no cover
    pass
backend_params = pytest.mark.parametrize("native", _BACKENDS)


@pytest.mark.asyncio
@backend_params
async def test_manager_double_layer(native: bool):
    tmp = Path(tempfile.mkdtemp()) / "cache.db"
    mgr = _make_mgr(tmp, native=native)
    await mgr.start()

    key = CacheKey("kline", 1, "600000", "DAY", 0, 800)
    fetch_count = 0

    async def fetcher():
        nonlocal fetch_count
        fetch_count += 1
        return b"payload"

    v1 = await mgr.get_or_fetch(key, fetcher)
    v2 = await mgr.get_or_fetch(key, fetcher)
    assert v1 == v2 == b"payload"
    assert fetch_count == 1  # 第二次命中缓存

    # 磁盘持久：新管理器读同一磁盘库（跨实例）
    mgr2 = _make_mgr(tmp, native=native)
    await mgr2.start()
    v3 = await mgr2.get(key)
    assert v3 == b"payload"
    await mgr.close()
    await mgr2.close()


@pytest.mark.asyncio
@backend_params
async def test_manager_single_flight(native: bool):
    mgr = _make_mgr(None, native=native)
    key = CacheKey("quote", extra="0:000001")
    fetch_count = 0

    async def fetcher():
        nonlocal fetch_count
        fetch_count += 1
        await asyncio.sleep(0.05)
        return b"x"

    await asyncio.gather(
        mgr.get_or_fetch(key, fetcher),
        mgr.get_or_fetch(key, fetcher),
        mgr.get_or_fetch(key, fetcher),
    )
    assert fetch_count == 1  # single-flight 只回源一次
    await mgr.close()


@pytest.mark.asyncio
@backend_params
async def test_manager_invalidate(native: bool):
    mgr = _make_mgr(None, native=native)
    key = CacheKey("kline", 1, "600000", "DAY", 0, 800)
    await mgr.set(key, b"data")
    assert await mgr.get(key) == b"data"
    n = await mgr.invalidate("kline", market=1, code="600000")
    assert n >= 1
    assert await mgr.get(key) is None
    await mgr.close()


@pytest.mark.asyncio
@backend_params
async def test_manager_obj_path(native: bool):
    """对象路径：回源直返对象，命中走 unpack 还原。"""
    import pickle

    mgr = _make_mgr(None, native=native)
    key = CacheKey("list")
    fetch_count = 0

    async def fetcher():
        nonlocal fetch_count
        fetch_count += 1
        return {"rows": [1, 2]}

    o1 = await mgr.get_or_fetch_obj(
        key, fetcher, pack=pickle.dumps, unpack=pickle.loads,
    )
    o2 = await mgr.get_or_fetch_obj(
        key, fetcher, pack=pickle.dumps, unpack=pickle.loads,
    )
    assert o1 == o2 == {"rows": [1, 2]}
    assert fetch_count == 1
    await mgr.close()


@pytest.mark.asyncio
@backend_params
async def test_manager_fetch_error_recovers(native: bool):
    """回源异常后锁条目已清理：同 key 重试可成功。"""
    mgr = _make_mgr(None, native=native)
    key = CacheKey("kline", 1, "600000", "DAY", 0, 800)

    async def bad():
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await mgr.get_or_fetch(key, bad)

    async def ok():
        return b"ok"

    assert await mgr.get_or_fetch(key, ok) == b"ok"
    await mgr.close()
