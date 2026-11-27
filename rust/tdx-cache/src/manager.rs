//! 双层缓存管理器：内存 → 磁盘 → 回源，single-flight 并发去重。

use std::collections::HashMap;
use std::future::Future;
use std::sync::Arc;
use std::time::Duration;

use anyhow::Result;
use tokio::sync::{Mutex, Semaphore};

use crate::disk::DiskCache;
use crate::key::CacheKey;
use crate::memory::MemoryCache;
use crate::ttl::ttl_for;

pub struct CacheManager {
    memory: MemoryCache,
    disk: Option<Arc<DiskCache>>,
    locks: Mutex<HashMap<String, Arc<Mutex<()>>>>,
    semaphore: Semaphore,
}

impl CacheManager {
    pub fn new(memory: MemoryCache, disk: Option<Arc<DiskCache>>) -> Self {
        Self {
            memory,
            disk,
            locks: Mutex::new(HashMap::new()),
            semaphore: Semaphore::new(64),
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
            if let Some(v) = disk.get(&ks)? {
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
            let _ = disk.set(&ks, &payload, t, &key.category);
        }
        Ok(())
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
            let mut locks = self.locks.lock().await;
            locks
                .entry(ks.clone())
                .or_insert_with(|| Arc::new(Mutex::new(())))
                .clone()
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
        drop(_guard);
        self.locks.lock().await.remove(&ks);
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
            let ck = CacheKey::from_str(&k);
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
            let _ = disk.delete_prefix(&prefix);
        }
        Ok(n)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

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
}
