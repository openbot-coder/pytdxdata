//! tdx-cache：双层 TTL（内存 LRU + SQLite 磁盘），schema 版本化 v3，single-flight 去重。

pub mod disk;
pub mod key;
pub mod manager;
pub mod memory;
pub mod ttl;

pub use disk::DiskCache;
pub use key::CacheKey;
pub use manager::CacheManager;
pub use memory::MemoryCache;
pub use ttl::ttl_for;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn disk_schema_version_and_roundtrip() -> anyhow::Result<()> {
        let (disk, path) = disk::open_temp("roundtrip")?;
        assert_eq!(disk.version()?, 3);
        disk.set("kline|1|600000|DAY|0|240|", b"abc", 0.0, "kline")?;
        assert_eq!(
            disk.get("kline|1|600000|DAY|0|240|")?,
            Some(b"abc".to_vec())
        );
        assert_eq!(disk.delete_prefix("kline|1|")?, 1);
        assert_eq!(disk.get("kline|1|600000|DAY|0|240|")?, None);
        let _ = std::fs::remove_file(path);
        Ok(())
    }

    #[test]
    fn disk_expired_and_schema_upgrade() -> anyhow::Result<()> {
        let (disk, path) = disk::open_temp("expired")?;
        disk.set("quote||||||", b"v", 0.01, "quote")?;
        std::thread::sleep(std::time::Duration::from_millis(25));
        assert_eq!(disk.get("quote||||||")?, None);
        drop(disk);
        // 模拟旧版本库：写个 version=2 再打开，应自动重建为 v3。
        {
            let c = rusqlite::Connection::open(&path)?;
            c.execute_batch(
                "DROP TABLE IF EXISTS tdx_cache_meta;
                 CREATE TABLE tdx_cache_meta (version INTEGER NOT NULL);
                 INSERT INTO tdx_cache_meta VALUES (2);",
            )?;
        }
        let disk2 = DiskCache::open(&path, 10 * 1024 * 1024)?;
        assert_eq!(disk2.version()?, 3);
        let _ = std::fs::remove_file(path);
        Ok(())
    }
}
