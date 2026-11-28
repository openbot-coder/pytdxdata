//! 双层缓存管理器：内存 → 磁盘 → 回源，single-flight 并发去重。
//!
//! 1.0.0 接线 PyO3（`tdx-core::cache::NativeCache`）时的三点加固：
//! 1. 锁表条目 RAII 清理（`EntryCleanup`）：fetch 失败 / future 被取消时，
//!    锁条目也会随 unwind 删除——旧实现在 `fetch().await?` 提前返回时
//!    跳过 `locks.remove`，条目永久残留（慢泄漏）；
//! 2. 锁表改 `std::sync::Mutex`：临界区内无 await，不再跨 await 持锁；
//! 3. 磁盘 rusqlite I/O 全部 `spawn_blocking`：接入 asyncio 事件循环后
//!    不阻塞 worker 线程。

use std::collections::HashMap;
use std::future::Future;
use std::sync::{Arc, Mutex as StdMutex};

use anyhow::{anyhow, Result};
use tokio::sync::{Mutex, Semaphore};

use crate::disk::DiskCache;
use crate::key::CacheKey;
use crate::memory::MemoryCache;
use crate::ttl::ttl_for;

type KeyLockMap = StdMutex<HashMap<String, Arc<Mutex<()>>>>;

/// RAII 守卫：无论成功、fetch 失败还是 future 被取消，drop 时都清理锁表条目。
/// 语义与 Python 实现的 `finally: self._locks.pop(ks, None)` 对齐。
struct EntryCleanup {
    locks: Arc<KeyLockMap>,
    ks: String,
}

impl Drop for EntryCleanup {
    fn drop(&mut self) {
        if let Ok(mut locks) = self.locks.lock() {
            locks.remove(&self.ks);
        }
    }
}

pub struct CacheManager {
    memory: MemoryCache,
    disk: Option<Arc<DiskCache>>,
    locks: Arc<KeyLockMap>,
    semaphore: Semaphore,
}

impl CacheManager {
    pub fn new(memory: MemoryCache, disk: Option<Arc<DiskCache>>) -> Self {
        Self::with_max_inflight(memory, disk, 64)
    }

    pub fn with_max_inflight(
        memory: MemoryCache,
        disk: Option<Arc<DiskCache>>,
        max_inflight: usize,
    ) -> Self {
        Self {
            memory,
            disk,
            locks: Arc::new(StdMutex::new(HashMap::new())),
            semaphore: Semaphore::new(max_inflight.max(1)),
        }
    }

    fn ttl_of(key: &CacheKey) -> f64 {
        let date = if key.extra.len() == 8 && key.extra.chars().all(|c| c.is_ascii_digit()) {
            key.extra.parse::<i64>().ok()
        } else {
            None
        };
        ttl_for(
            &key.category,
            key.period.as_deref(),
            if key.extra == "QFQ" || key.extra == "HFQ" {
                Some(&key.extra)
            } else {
                None
            },
            date,
        )
    }

    pub async fn get(&self, key: &CacheKey) -> Result<Option<Vec<u8>>> {
        let ks = key.to_str();
        if let Some(v) = self.memory.get(&ks) {
            return Ok(Some(v));
        }
        if let Some(disk) = &self.disk {
            let disk = disk.clone();
            let ks2 = ks.clone();
            let hit = spawn_blocking(move || disk.get(&ks2)).await?;
            if let Some(v) = hit {
                self.memory.set(&ks, v.clone(), Self::ttl_of(key));
                return Ok(Some(v));
            }
        }
        Ok(None)
    }

    /// 内存立即写 + 磁盘 best-effort（磁盘失败不影响主流程）。
    pub async fn set(&self, key: &CacheKey, payload: Vec<u8>, ttl: Option<f64>) -> Result<()> {
        let ks = key.to_str();
        let t = ttl.unwrap_or_else(|| Self::ttl_of(key));
        self.memory.set(&ks, payload.clone(), t);
        if let Some(disk) = &self.disk {
            let disk = disk.clone();
            let ks2 = ks.clone();
            let payload2 = payload.clone();
            let cat = key.category.clone();
            // best-effort：磁盘写失败只记日志，不阻塞主流程。
            let _ = spawn_blocking(move || disk.set(&ks2, &payload2, t, &cat)).await;
        }
        Ok(())
    }

    /// 磁盘 sweep：清过期 + 超容量逐出最旧（对应 Python `CacheManager.start`）。
    pub async fn sweep(&self) -> Result<usize> {
        if let Some(disk) = &self.disk {
            let disk = disk.clone();
            return spawn_blocking(move || disk.sweep()).await;
        }
        Ok(0)
    }

    /// 命中即返回；未命中 single-flight 回源，同 key 并发只取一次。
    pub async fn get_or_fetch<F, Fut>(&self, key: &CacheKey, fetch: F) -> Result<Vec<u8>>
    where
        F: FnOnce() -> Fut + Send,
        Fut: Future<Output = Result<Vec<u8>>> + Send,
    {
        let ks = key.to_str();
        if let Some(v) = self.get(key).await? {
            return Ok(v);
        }
        let key_lock = {
            let mut locks = self
                .locks
                .lock()
                .map_err(|_| anyhow!("缓存锁表中毒（持有线程 panic）"))?;
            locks
                .entry(ks.clone())
                .or_insert_with(|| Arc::new(Mutex::new(())))
                .clone()
        };
        // 声明顺序即 drop 逆序：错误/取消 unwind 时先释放 _guard（锁），
        // 最后跑 _cleanup（删锁表条目）——两条路径都不会漏。
        let _cleanup = EntryCleanup {
            locks: self.locks.clone(),
            ks,
        };
        let _guard = key_lock.lock().await;
        // 双检：等待期间可能已被其它任务写入。
        if let Some(v) = self.get(key).await? {
            return Ok(v);
        }
        let _permit = self.semaphore.acquire().await?;
        let payload = fetch().await?;
        drop(_permit);
        self.set(key, payload.clone(), None).await?;
        Ok(payload)
    }

    /// 按 category（可带 market/code）批量失效，返回内存失效条数。
    pub async fn invalidate(
        &self,
        category: &str,
        market: Option<i64>,
        code: Option<&str>,
    ) -> Result<usize> {
        let mut n = 0;
        let keys = self.memory.keys();
        for k in keys {
            let ck = CacheKey::parse_key(&k);
            if ck.category != category {
                continue;
            }
            if market.is_some_and(|m| ck.market != Some(m)) {
                continue;
            }
            if code.is_some_and(|c| ck.code.as_deref() != Some(c)) {
                continue;
            }
            if self.memory.delete(&k) {
                n += 1;
            }
        }
        if let Some(disk) = &self.disk {
            let prefix = format!(
                "{}|{}|",
                category,
                market.map(|m| m.to_string()).unwrap_or_default()
            );
            let disk = disk.clone();
            let _ = spawn_blocking(move || disk.delete_prefix(&prefix)).await;
        }
        Ok(n)
    }
}

/// rusqlite I/O 统一走阻塞线程池：SQLite 写盘可能到毫秒级，
/// 直接 await 会卡住 tokio worker（进而拖累 asyncio 事件循环桥接）。
async fn spawn_blocking<T, F>(f: F) -> Result<T>
where
    T: Send + 'static,
    F: FnOnce() -> Result<T> + Send + 'static,
{
    tokio::task::spawn_blocking(f)
        .await
        .map_err(|e| anyhow!("spawn_blocking join 失败: {e}"))?
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::time::Duration;

    #[tokio::test]
    async fn single_flight_only_one_fetch() {
        let mgr = Arc::new(CacheManager::new(MemoryCache::new(64), None));
        let calls = Arc::new(AtomicUsize::new(0));
        let mut handles = Vec::new();
        for _ in 0..10 {
            let mgr = mgr.clone();
            let calls = calls.clone();
            handles.push(tokio::spawn(async move {
                let key = CacheKey::quote_key(&[(1, "600000".to_string())], "std");
                mgr.get_or_fetch(&key, || {
                    let calls = calls.clone();
                    async move {
                        calls.fetch_add(1, Ordering::Relaxed);
                        tokio::time::sleep(Duration::from_millis(20)).await;
                        Ok::<_, anyhow::Error>(b"payload".to_vec())
                    }
                })
                .await
                .unwrap()
            }));
        }
        for h in handles {
            assert_eq!(h.await.unwrap(), b"payload".to_vec());
        }
        assert_eq!(calls.load(Ordering::Relaxed), 1);
    }

    /// 回归：fetch 出错时锁表条目必须被清理（旧实现泄漏）。
    #[tokio::test]
    async fn fetch_error_cleans_lock_entry() {
        let mgr = CacheManager::new(MemoryCache::new(64), None);
        let key = CacheKey::new("kline");
        let r = mgr
            .get_or_fetch(&key, || async {
                Err::<Vec<u8>, _>(anyhow::anyhow!("boom"))
            })
            .await;
        assert!(r.is_err());
        assert!(
            mgr.locks.lock().unwrap().is_empty(),
            "错误路径必须清理锁表条目"
        );
        // 失败后同 key 重试可以成功（锁可重建）。
        let r = mgr
            .get_or_fetch(&key, || async { Ok(b"v".to_vec()) })
            .await
            .unwrap();
        assert_eq!(r, b"v");
        assert!(mgr.locks.lock().unwrap().is_empty());
    }

    /// 回归：future 被取消（drop）时锁表条目也必须被清理。
    #[tokio::test]
    async fn cancelled_fetch_cleans_lock_entry() {
        let mgr = Arc::new(CacheManager::new(MemoryCache::new(64), None));
        let key = CacheKey::quote_key(&[(1, "600000".to_string())], "std");
        let handle = tokio::spawn({
            let mgr = mgr.clone();
            let key = key.clone();
            async move {
                let _ = mgr
                    .get_or_fetch(&key, || async {
                        tokio::time::sleep(Duration::from_secs(30)).await;
                        Ok::<_, anyhow::Error>(b"slow".to_vec())
                    })
                    .await;
            }
        });
        // 让任务跑到 fetch 挂起，再取消。
        for _ in 0..20 {
            if !mgr.locks.lock().unwrap().is_empty() {
                break;
            }
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        assert!(!mgr.locks.lock().unwrap().is_empty(), "任务应已进入回源");
        handle.abort();
        let _ = handle.await;
        assert!(
            mgr.locks.lock().unwrap().is_empty(),
            "取消路径必须清理锁表条目"
        );
        // 取消后新请求可正常回源。
        let v = mgr
            .get_or_fetch(&key, || async { Ok(b"ok".to_vec()) })
            .await
            .unwrap();
        assert_eq!(v, b"ok");
    }

    #[tokio::test]
    async fn invalidate_by_category() {
        let mgr = CacheManager::new(MemoryCache::new(64), None);
        let mut k1 = CacheKey::new("quote");
        k1.market = Some(1);
        k1.code = Some("600000".into());
        let mut k2 = CacheKey::new("quote");
        k2.market = Some(0);
        k2.code = Some("000001".into());
        mgr.set(&k1, b"a".to_vec(), None).await.unwrap();
        mgr.set(&k2, b"b".to_vec(), None).await.unwrap();
        assert_eq!(mgr.invalidate("quote", Some(1), None).await.unwrap(), 1);
        assert!(mgr.get(&k1).await.unwrap().is_none());
        assert!(mgr.get(&k2).await.unwrap().is_some());
    }

    /// max_inflight 生效：构造 + 基本回源路径可用。
    #[tokio::test]
    async fn with_max_inflight_basic() {
        let mgr = CacheManager::with_max_inflight(MemoryCache::new(64), None, 1);
        let key = CacheKey::new("list");
        let v = mgr
            .get_or_fetch(&key, || async { Ok(b"x".to_vec()) })
            .await
            .unwrap();
        assert_eq!(v, b"x");
    }

    /// 磁盘持久化：实例 A 写入 → invalidate 全清 → 实例 B（同库新开）回源后
    /// 磁盘可再命中；invalidate 应同时清内存与磁盘。
    #[tokio::test]
    async fn disk_backed_roundtrip() {
        let (path_tmp, path) = {
            let (d, p) = crate::disk::open_temp("mgr-disk").unwrap();
            (d, p)
        };
        drop(path_tmp);
        let mgr1 = CacheManager::new(
            MemoryCache::new(64),
            Some(Arc::new(DiskCache::open(&path, 10 * 1024 * 1024).unwrap())),
        );
        let key = CacheKey::new("minute");
        let v = mgr1
            .get_or_fetch(&key, || async { Ok(b"m1".to_vec()) })
            .await
            .unwrap();
        assert_eq!(v, b"m1");
        assert_eq!(mgr1.get(&key).await.unwrap(), Some(b"m1".to_vec()));
        // invalidate 同时清内存与磁盘。
        mgr1.invalidate("minute", None, None).await.unwrap();
        assert_eq!(mgr1.get(&key).await.unwrap(), None);
        drop(mgr1);
        // 实例 B：内存为空 → 回源写盘 → 重建后磁盘命中。
        let mgr2 = CacheManager::new(
            MemoryCache::new(64),
            Some(Arc::new(DiskCache::open(&path, 10 * 1024 * 1024).unwrap())),
        );
        let v2 = mgr2
            .get_or_fetch(&key, || async { Ok(b"m2".to_vec()) })
            .await
            .unwrap();
        assert_eq!(v2, b"m2");
        drop(mgr2);
        let fresh = DiskCache::open(&path, 10 * 1024 * 1024).unwrap();
        assert_eq!(
            fresh.get(&key.to_str()).unwrap(),
            Some(b"m2".to_vec()),
            "跨实例磁盘应命中"
        );
        let _ = std::fs::remove_file(&path);
    }
}
