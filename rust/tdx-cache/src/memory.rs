//! 内存 TTL + LRU 缓存。同步实现，由 CacheManager 在 await 间隙调用，锁持有时间极短。

use std::collections::HashMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[derive(Debug)]
struct Entry {
    value: Vec<u8>,
    expires: Option<Instant>,
    tick: u64,
}

pub struct MemoryCache {
    inner: Mutex<State>,
}

#[derive(Debug, Default)]
struct State {
    entries: HashMap<String, Entry>,
    tick: u64,
    max_entries: usize,
}

impl MemoryCache {
    pub fn new(max_entries: usize) -> Self {
        Self {
            inner: Mutex::new(State {
                max_entries: max_entries.max(1),
                ..Default::default()
            }),
        }
    }

    pub fn get(&self, key: &str) -> Option<Vec<u8>> {
        let mut s = self.inner.lock().unwrap();
        let expired = s
            .entries
            .get(key)
            .is_some_and(|e| e.expires.is_some_and(|t| Instant::now() >= t));
        if expired {
            s.entries.remove(key);
            return None;
        }
        s.tick += 1;
        let tick = s.tick;
        let e = s.entries.get_mut(key)?;
        e.tick = tick;
        Some(e.value.clone())
    }

    /// ttl<=0 表示永不过期（与 Python 一致）。
    pub fn set(&self, key: &str, value: Vec<u8>, ttl: f64) {
        let mut s = self.inner.lock().unwrap();
        s.tick += 1;
        let tick = s.tick;
        let expires = if ttl > 0.0 {
            Some(Instant::now() + Duration::from_secs_f64(ttl))
        } else {
            None
        };
        s.entries.insert(
            key.to_string(),
            Entry {
                value,
                expires,
                tick,
            },
        );
        if s.entries.len() > s.max_entries {
            let victim = s
                .entries
                .iter()
                .min_by_key(|(_, e)| e.tick)
                .map(|(k, _)| k.clone());
            if let Some(k) = victim {
                s.entries.remove(&k);
            }
        }
    }

    pub fn delete(&self, key: &str) -> bool {
        self.inner.lock().unwrap().entries.remove(key).is_some()
    }

    pub fn keys(&self) -> Vec<String> {
        self.inner.lock().unwrap().entries.keys().cloned().collect()
    }

    pub fn len(&self) -> usize {
        self.inner.lock().unwrap().entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ttl_and_lru() {
        let c = MemoryCache::new(2);
        c.set("a", b"1".to_vec(), 0.0);
        c.set("b", b"2".to_vec(), 0.0);
        assert_eq!(c.get("a"), Some(b"1".to_vec()));
        c.set("c", b"3".to_vec(), 0.0);
        assert!(c.get("b").is_none(), "最近最少使用的 b 应被淘汰");
        assert_eq!(c.len(), 2);
    }

    #[test]
    fn expired_value_is_gone() {
        let c = MemoryCache::new(4);
        c.set("x", b"v".to_vec(), 0.01);
        assert_eq!(c.get("x"), Some(b"v".to_vec()));
        std::thread::sleep(Duration::from_millis(25));
        assert_eq!(c.get("x"), None);
        assert!(c.is_empty());
    }
}
