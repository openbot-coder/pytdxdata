"""NativeCache 适配层：把 Rust ``NativeCache`` 适配成 ``CacheManager`` 接口。

编排决策（查内存/磁盘、single-flight、回源、写缓存）全部在 Rust；
本模块只做两件胶水事：

1. Python ``CacheKey`` dataclass → ``NativeCacheKey`` 的字段搬运；
2. ``pack=``/``unpack=`` 关键字签名对齐（Rust 侧是位置参数）。

``HAS_NATIVE=False``（源码安装无扩展）时 :func:`make_cache` 回退到纯
Python ``CacheManager``——上层 ``api.py`` 只依赖 :func:`make_cache`，
12 个 ``get_or_fetch`` 调用点签名不变。
"""
from __future__ import annotations

from pathlib import Path

from .._native import HAS_NATIVE, _rust
from .key import CacheKey

if HAS_NATIVE:  # pragma: no cover - 取决于安装形态
    NativeCache = _rust.NativeCache
    NativeCacheKey = _rust.NativeCacheKey
else:  # pragma: no cover
    NativeCache = None
    NativeCacheKey = None


def _to_nkey(key: CacheKey) -> "NativeCacheKey":
    """CacheKey → NativeCacheKey（7 字段同形，见键同形性测试）。"""
    return NativeCacheKey(
        key.category, key.market, key.code,
        key.period, key.start, key.count, key.extra,
    )


class NativeCacheAdapter:
    """接口与 :class:`~pytdxdata.cache.manager.CacheManager` 完全一致。

    差异（对调用方透明）：
    - 磁盘 SQLite 在构造时同步打开（Rust 侧毫秒级），``start()`` 只做 sweep；
    - ``close()`` 为 no-op——Rust ``DiskCache`` 随对象 Drop 关闭连接。
    """

    def __init__(
        self,
        cache_path: str | Path | None = None,
        *,
        max_entries: int = 4096,
        max_bytes: int = 512 * 1024 * 1024,
        max_inflight: int = 64,
    ) -> None:
        if not HAS_NATIVE:  # pragma: no cover
            raise RuntimeError("NativeCacheAdapter 需要 Rust _core 扩展")
        path = str(cache_path) if cache_path is not None else None
        self._native = NativeCache(
            path, max_entries=max_entries,
            max_bytes=max_bytes, max_inflight=max_inflight,
        )

    async def start(self) -> None:
        await self._native.sweep()

    async def close(self) -> None:
        # Rust 侧 SQLite 连接随 NativeCache Drop 关闭，无需显式动作。
        return None

    async def get(self, key: CacheKey) -> bytes | None:
        return await self._native.get(_to_nkey(key))

    async def set(
        self, key: CacheKey, payload: bytes, *, ttl: float | None = None,
    ) -> None:
        await self._native.set(_to_nkey(key), payload, ttl)

    async def get_or_fetch(self, key: CacheKey, fetcher) -> bytes:
        """命中返回缓存；未命中 Rust 侧 single-flight 回源并写缓存。"""
        return await self._native.get_or_fetch(_to_nkey(key), fetcher)

    async def get_or_fetch_obj(
        self, key: CacheKey, fetcher, *, pack, unpack,
    ) -> object:
        """对象路径：回源直接返回对象，命中经 ``unpack`` 还原。"""
        return await self._native.get_or_fetch_obj(
            _to_nkey(key), fetcher, pack, unpack,
        )

    async def invalidate(
        self, category: str, *, market: int | None = None,
        code: str | None = None,
    ) -> int:
        return await self._native.invalidate(category, market, code)


def make_cache(
    cache_dir: str | Path | None = None, *, max_inflight: int = 64,
):
    """缓存后端工厂：有 Rust 扩展走 NativeCache，否则回退纯 Python。

    与 1.0.0 前的装配语义一致：``cache_dir=None`` → 纯内存。
    """
    if HAS_NATIVE:
        path = Path(cache_dir) / "tdx_cache.db" if cache_dir else None
        return NativeCacheAdapter(path, max_inflight=max_inflight)
    from .disk import DiskCache
    from .manager import CacheManager
    from .memory import MemoryCache

    disk = DiskCache(Path(cache_dir) / "tdx_cache.db") if cache_dir else None
    return CacheManager(MemoryCache(), disk=disk, max_inflight=max_inflight)


__all__ = ["HAS_NATIVE", "NativeCacheAdapter", "make_cache"]
