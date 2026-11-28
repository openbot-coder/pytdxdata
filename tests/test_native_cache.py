"""NativeCache（Rust 编排后端）行为测试。

覆盖：命中/未命中、single-flight 冷并发去重、失效后回源、
get_or_fetch_obj 对象直返与缓存还原、fetcher 异常类型穿越、
与 Python CacheKey 的键字符串同形性。
"""
from __future__ import annotations

import asyncio
import pickle

import pytest

from pytdxdata import _native

pytestmark = pytest.mark.skipif(
    not _native.HAS_NATIVE, reason="Rust _core 扩展不可用"
)

NativeCache = _native._rust.NativeCache  # type: ignore[attr-defined]
NativeCacheKey = _native._rust.NativeCacheKey  # type: ignore[attr-defined]


def _key(**kw):
    return NativeCacheKey(**kw)


class TestBasicPath:
    def test_miss_then_hit(self):
        async def main():
            c = NativeCache(None)
            calls = {"n": 0}

            async def fetcher():
                calls["n"] += 1
                await asyncio.sleep(0.01)
                return b"payload"

            key = _key(category="kline", market=1, code="600000",
                       period="MIN_1", start=0, count=240)
            r1 = await c.get_or_fetch(key, fetcher)
            r2 = await c.get_or_fetch(key, fetcher)
            assert r1 == b"payload"
            assert r2 == b"payload"
            assert calls["n"] == 1, "第二次应命中缓存，不再回源"

        asyncio.run(main())

    def test_set_get_roundtrip(self):
        async def main():
            c = NativeCache(None)
            key = _key(category="list")
            assert await c.get(key) is None
            await c.set(key, b"abc")
            assert await c.get(key) == b"abc"
            assert await c.get(_key(category="kline")) is None

        asyncio.run(main())

    def test_cold_single_flight_one_fetch(self):
        """同 key 冷启动 10 并发：只回源 1 次，结果全部一致。"""
        async def main():
            c = NativeCache(None)
            calls = {"n": 0}

            async def fetcher():
                calls["n"] += 1
                await asyncio.sleep(0.05)
                return b"v"

            key = _key(category="kline", market=0, code="000001",
                       period="DAY", start=0, count=100)
            results = await asyncio.gather(
                *[c.get_or_fetch(key, fetcher) for _ in range(10)]
            )
            assert all(r == b"v" for r in results)
            assert calls["n"] == 1, "single-flight：10 并发只回源 1 次"

        asyncio.run(main())

    def test_invalidate_then_refetch(self):
        async def main():
            c = NativeCache(None)
            calls = {"n": 0}

            async def fetcher():
                calls["n"] += 1
                return b"v"

            key = _key(category="kline", market=1, code="600000")
            await c.get_or_fetch(key, fetcher)
            n = await c.invalidate("kline", 1)
            assert n == 1
            assert await c.get(key) is None, "失效后缓存应为空"
            await c.get_or_fetch(key, fetcher)
            assert calls["n"] == 2, "失效后必须重新回源"

        asyncio.run(main())


class TestObjectPath:
    def test_fetch_returns_object_directly(self):
        """回源路径直接返回对象（省 pack→unpack），缓存路径 loads 还原。"""
        async def main():
            c = NativeCache(None)
            calls = {"n": 0}
            rows = [{"code": "600000", "price": 10.0}]

            async def fetcher():
                calls["n"] += 1
                return rows

            key = _key(category="quote", extra="std#1:600000")
            o1 = await c.get_or_fetch_obj(key, fetcher, pickle.dumps, pickle.loads)
            o2 = await c.get_or_fetch_obj(key, fetcher, pickle.dumps, pickle.loads)
            assert o1 == rows
            assert o2 == rows
            assert calls["n"] == 1

        asyncio.run(main())

    def test_cache_hit_uses_loads(self):
        """先用 bytes 路径写入，再走对象路径命中 → loads 还原。"""
        async def main():
            c = NativeCache(None)
            key = _key(category="list")
            await c.set(key, pickle.dumps([1, 2, 3]))

            async def fetcher():
                raise AssertionError("命中缓存不应回源")

            obj = await c.get_or_fetch_obj(
                key, fetcher, pickle.dumps, pickle.loads
            )
            assert obj == [1, 2, 3]

        asyncio.run(main())


class TestErrorPropagation:
    def test_exception_type_preserved(self):
        """fetcher 抛的自定义异常原样穿越（不被吞成 RuntimeError）。"""
        async def main():
            c = NativeCache(None)

            class MyErr(Exception):
                pass

            async def fetcher():
                raise MyErr("boom")

            with pytest.raises(MyErr, match="boom"):
                await c.get_or_fetch(_key(category="quote"), fetcher)

            # 失败后锁条目已清理：重试可正常回源
            async def ok():
                return b"ok"

            r = await c.get_or_fetch(_key(category="quote"), ok)
            assert r == b"ok"

        asyncio.run(main())

    def test_fetcher_not_called_on_hit(self):
        async def main():
            c = NativeCache(None)
            key = _key(category="minute")
            await c.set(key, b"x")

            async def fetcher():
                raise AssertionError("不应被调用")

            assert await c.get_or_fetch(key, fetcher) == b"x"

        asyncio.run(main())


class TestKeyParity:
    def test_key_string_matches_python(self):
        from pytdxdata.cache.key import CacheKey

        pyk = CacheKey("kline", 1, "600000", "MIN_1", 0, 240, "QFQ").to_str()
        rk = NativeCacheKey("kline", 1, "600000", "MIN_1", 0, 240, "QFQ").to_str()
        assert rk == pyk
        assert rk == "kline|1|600000|MIN_1|0|240|QFQ"

    def test_quote_key_normalizes_order(self):
        from pytdxdata.cache.key import CacheKey

        a = CacheKey.quote_key([(1, "600000"), (0, "000001")], "mac").to_str()
        b = NativeCacheKey.quote_key([(1, "600000"), (0, "000001")], "mac").to_str()
        # Rust quote_key 对股票集排序后拼接，与 Python 的 sorted 结果一致
        assert b == a
        assert NativeCacheKey.quote_key(
            [(0, "000001"), (1, "600000")], "mac"
        ).to_str() == b

    def test_from_str_roundtrip(self):
        key = _key(category="kline", market=1, code="600000",
                   period="DAY", start=0, count=10, extra="QFQ")
        s = key.to_str()
        assert NativeCacheKey.from_str(s).to_str() == s


class TestDiskBackend:
    def test_disk_persistence_across_instances(self, tmp_path):
        """同一 cache 文件开两个实例：A 写入后 B 仍能命中磁盘。"""
        path = str(tmp_path / "native_cache.db")

        async def main():
            a = NativeCache(path)
            key = _key(category="list")
            await a.set(key, b"persisted")

            b = NativeCache(path)  # 新实例：内存为空
            assert await b.get(key) == b"persisted", "应从磁盘层命中"

        asyncio.run(main())
