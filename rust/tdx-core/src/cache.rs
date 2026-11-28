//! `NativeCache`：把 `tdx-cache::CacheManager` 暴露为 PyO3 class。
//!
//! 设计：**编排决策全部在 Rust**——查内存 → 查磁盘 → single-flight →
//! 回源 → 写缓存，一次 `await` 出来的就是缓存后的结果。Python 只提供
//! 原料：fetcher 协程（网络）与 pickle 编解码回调（Rust 无法序列化
//! Python 对象）。
//!
//! async 桥接：`pyo3-async-runtimes`（tokio-runtime，与 pyo3 0.24 配对）。
//! - 出口：`future_into_py` 把 Rust future 变成 Python awaitable；
//! - 入口：`into_future_with_locals` 把 fetcher 协程变回 Rust future 来
//!   await——其内部用 `run_coroutine_threadsafe` 把协程送回**调用方的
//!   事件循环**执行，Python 异步生态（连接池、asyncio 锁）不受影响。
//!
//! GIL 纪律：仅在与 Python 对象交互的瞬间持有 GIL；
//! 缓存查找/逐出/SQLite I/O 全部无 GIL。

use std::sync::{Arc, Mutex as StdMutex};

use anyhow::Result;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyString};
use pyo3_async_runtimes::TaskLocals;
use tdx_cache::{CacheKey, CacheManager, DiskCache, MemoryCache};

fn err<E: std::fmt::Display>(e: E) -> PyErr {
    PyRuntimeError::new_err(e.to_string())
}

/// anyhow 链里还原 Python 异常：fetcher 抛的 `PyErr` 已被包进 anyhow，
/// 回传时 downcast 还原，不吞成字符串。
fn restore(e: anyhow::Error) -> PyErr {
    match e.downcast::<PyErr>() {
        Ok(pyerr) => pyerr,
        Err(other) => PyRuntimeError::new_err(other.to_string()),
    }
}

/// 调用 Python fetcher（`Callable[[], Awaitable]`，仅 miss 时调用）并 await。
///
/// 先 `call0()` 产生协程/awaitable 再桥接——若在命中路径上提前创建协程，
/// 会得到 "coroutine never awaited" 警告；契约与 Python `CacheManager`
/// 的 `fetcher: Callable[[], Awaitable[bytes]]` 一致。
async fn await_fetcher(locals: &TaskLocals, fetcher: Py<PyAny>) -> Result<Py<PyAny>> {
    let fut = Python::with_gil(|py| {
        let awaitable = fetcher.call0(py)?;
        pyo3_async_runtimes::into_future_with_locals(
            &locals.clone_ref(py),
            awaitable.into_bound(py),
        )
    })?;
    fut.await.map_err(anyhow::Error::from)
}

/// bytes 载荷 → Py<PyAny>（PyBytes）。
fn bytes_to_py(payload: &[u8]) -> Py<PyAny> {
    Python::with_gil(|py| PyBytes::new(py, payload).into_any().unbind())
}

/// Python 侧回源产物 → bytes：优先按 bytes 处理（api.py 的 pack 恒返回 bytes），
/// 兼容 bytearray/memoryview。
fn py_to_bytes(_py: Python<'_>, obj: &Bound<'_, PyAny>) -> PyResult<Vec<u8>> {
    if let Ok(b) = obj.downcast::<PyBytes>() {
        return Ok(b.as_bytes().to_vec());
    }
    obj.extract::<Vec<u8>>()
        .map_err(|_| PyRuntimeError::new_err("缓存载荷必须是 bytes/bytearray"))
}

/// 缓存键：字段与 Python `cache/key.py` 的 dataclass 同形。
#[pyclass(frozen)]
#[derive(Clone)]
pub struct NativeCacheKey {
    pub inner: CacheKey,
}

#[pymethods]
impl NativeCacheKey {
    #[new]
    #[pyo3(signature = (category, market=None, code=None, period=None, start=None, count=None, extra=""))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        category: String,
        market: Option<i64>,
        code: Option<String>,
        period: Option<String>,
        start: Option<i64>,
        count: Option<i64>,
        extra: &str,
    ) -> Self {
        Self {
            inner: CacheKey {
                category,
                market,
                code,
                period,
                start,
                count,
                extra: extra.to_string(),
            },
        }
    }

    /// 与 Python `CacheKey.to_str()` 逐字节同形（7 段 `|` 拼接）。
    fn to_str<'py>(&self, py: Python<'py>) -> Bound<'py, PyString> {
        PyString::new(py, &self.inner.to_str())
    }

    #[staticmethod]
    #[pyo3(name = "from_str")]
    fn parse_key(s: &str) -> Self {
        Self {
            inner: CacheKey::parse_key(s),
        }
    }

    /// 报价键：股票集规范化排序（顺序无关），tag 区分取数口径。
    #[staticmethod]
    fn quote_key(stocks: Vec<(u8, String)>, tag: &str) -> Self {
        Self {
            inner: CacheKey::quote_key(&stocks, tag),
        }
    }
}

/// 双层缓存（内存 LRU + SQLite 磁盘），single-flight 编排下沉 Rust。
#[pyclass(frozen)]
pub struct NativeCache {
    mgr: Arc<CacheManager>,
}

#[pymethods]
impl NativeCache {
    /// `cache_path=None` → 纯内存；其余参数与 Python 侧语义一致。
    #[new]
    #[pyo3(signature = (cache_path=None, *, max_entries=4096, max_bytes=524_288_000, max_inflight=64))]
    fn new(
        cache_path: Option<&str>,
        max_entries: usize,
        max_bytes: i64,
        max_inflight: usize,
    ) -> PyResult<Self> {
        let disk = match cache_path {
            // 同步打开（rusqlite open+PRAGMA 毫秒级）；sweep 走异步。
            Some(p) => Some(Arc::new(
                DiskCache::open(std::path::Path::new(p), max_bytes).map_err(err)?,
            )),
            None => None,
        };
        Ok(Self {
            mgr: Arc::new(CacheManager::with_max_inflight(
                MemoryCache::new(max_entries),
                disk,
                max_inflight,
            )),
        })
    }

    /// 清过期 + 超容量逐出最旧（对应 Python `CacheManager.start`）。
    fn sweep<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let mgr = self.mgr.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            mgr.sweep().await.map_err(err).map(|n| n as i64)
        })
    }

    /// 查缓存（内存 → 磁盘），命中返回 bytes，未命中返回 None。
    fn get<'py>(&self, py: Python<'py>, key: NativeCacheKey) -> PyResult<Bound<'py, PyAny>> {
        let mgr = self.mgr.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let v = mgr.get(&key.inner).await.map_err(err)?;
            Ok(v.as_deref().map(bytes_to_py))
        })
    }

    /// 写缓存（内存立即 + 磁盘 best-effort）。
    #[pyo3(signature = (key, payload, ttl=None))]
    fn set<'py>(
        &self,
        py: Python<'py>,
        key: NativeCacheKey,
        payload: Vec<u8>,
        ttl: Option<f64>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mgr = self.mgr.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            mgr.set(&key.inner, payload, ttl).await.map_err(err)?;
            Ok(())
        })
    }

    /// 核心（bytes 路径）：查内存/磁盘 → single-flight → 未命中 await
    /// fetcher → 写缓存 → 返回 bytes。fetcher 异常原样穿越。
    #[pyo3(signature = (key, fetcher))]
    fn get_or_fetch<'py>(
        &self,
        py: Python<'py>,
        key: NativeCacheKey,
        fetcher: Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mgr = self.mgr.clone();
        let locals = pyo3_async_runtimes::tokio::get_current_locals(py)?;
        let fetcher = fetcher.unbind();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            // FnOnce：fetcher/locals 直接 move 进回源闭包，
            // 避免在无 GIL 的 tokio 线程上 clone Py 指针（py-clone 会 panic）。
            let payload = mgr
                .get_or_fetch(&key.inner, move || async move {
                    let obj = await_fetcher(&locals, fetcher).await?;
                    Ok(Python::with_gil(|py| py_to_bytes(py, obj.bind(py)))?)
                })
                .await;
            match payload {
                Ok(b) => Ok(Some(bytes_to_py(&b))),
                Err(e) => Err(restore(e)),
            }
        })
    }

    /// 对象路径：命中 → `loads(bytes)`；回源 → 直接返回 fetcher 的对象
    /// （省 pack→unpack 往返），写盘前回调 `pack(obj)`。
    /// 同 key 并发等锁的其它调用方从缓存 `loads` 还原（语义同 Python 实现）。
    #[pyo3(signature = (key, fetcher, pack, loads))]
    fn get_or_fetch_obj<'py>(
        &self,
        py: Python<'py>,
        key: NativeCacheKey,
        fetcher: Bound<'py, PyAny>,
        pack: Bound<'py, PyAny>,
        loads: Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mgr = self.mgr.clone();
        let locals = pyo3_async_runtimes::tokio::get_current_locals(py)?;
        let fetcher = fetcher.unbind();
        let pack = pack.unbind();
        let loads = loads.unbind();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            // 1. 快路径：缓存命中 → loads(bytes) → 对象。
            if let Some(bytes) = mgr.get(&key.inner).await.map_err(err)? {
                let obj = Python::with_gil(|py| loads.call1(py, (PyBytes::new(py, &bytes),)))?;
                return Ok(Some(obj));
            }
            // 2. single-flight 回源。fetcher 的对象存进槽位：本调用方拿到
            //    原对象；同 key 等锁的其它调用方走 get_or_fetch 的双检
            //    → 缓存命中 → 槽位为空 → loads(bytes)。
            let slot: Arc<StdMutex<Option<Py<PyAny>>>> = Arc::new(StdMutex::new(None));
            let slot_w = slot.clone();
            let res = mgr
                .get_or_fetch(&key.inner, move || async move {
                    let obj = await_fetcher(&locals, fetcher).await?;
                    let payload = Python::with_gil(|py| -> PyResult<Vec<u8>> {
                        let packed = pack.call1(py, (obj.bind(py),))?;
                        py_to_bytes(py, packed.bind(py))
                    })?;
                    if let Ok(mut s) = slot_w.lock() {
                        *s = Some(obj);
                    }
                    Ok(payload)
                })
                .await;
            match res {
                Ok(bytes) => {
                    let obj = slot.lock().ok().and_then(|mut s| s.take());
                    match obj {
                        Some(obj) => Ok(Some(obj)),
                        None => {
                            // 本调用方不是回源者：从缓存反序列化。
                            let obj = Python::with_gil(|py| {
                                loads.call1(py, (PyBytes::new(py, &bytes),))
                            })?;
                            Ok(Some(obj))
                        }
                    }
                }
                Err(e) => Err(restore(e)),
            }
        })
    }

    /// 按 category（可带 market/code）批量失效，返回失效条数。
    #[pyo3(signature = (category, market=None, code=None))]
    fn invalidate<'py>(
        &self,
        py: Python<'py>,
        category: &str,
        market: Option<i64>,
        code: Option<&str>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mgr = self.mgr.clone();
        let category = category.to_string();
        let code = code.map(str::to_string);
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            mgr.invalidate(&category, market, code.as_deref())
                .await
                .map_err(err)
                .map(|n| n as i64)
        })
    }
}

/// 惰性启动桥接运行时的哨兵：首次 NativeCache 调用时 pyo3-async-runtimes
/// 会 `get_or_init` 全局 tokio runtime（multi-thread + enable_all），
/// 无需显式 init。
pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeCache>()?;
    m.add_class::<NativeCacheKey>()?;
    Ok(())
}
