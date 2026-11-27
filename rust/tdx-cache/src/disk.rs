//! 磁盘缓存：SQLite WAL + schema 版本化（v3，沿用 Python 缓存 v2→v3 思路）。
//! rusqlite bundled：用户侧不需要系统 SQLite。

use std::path::Path;
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

use anyhow::{Context, Result};
use rusqlite::{params, Connection};

const SCHEMA_VERSION: i64 = 3;

pub struct DiskCache {
    conn: Mutex<Connection>,
    max_bytes: i64,
}

impl DiskCache {
    pub fn open(path: &Path, max_bytes: i64) -> Result<Self> {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)?;
        }
        let conn = Connection::open(path)?;
        conn.execute_batch("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;")?;
        let version: i64 = conn
            .query_row("SELECT version FROM tdx_cache_meta", [], |r| r.get(0))
            .unwrap_or(0);
        if version != SCHEMA_VERSION {
            // 版本不匹配直接重建：宁可丢缓存，也不读旧 schema 的错误字段。
            conn.execute_batch(
                "DROP TABLE IF EXISTS cache; DROP TABLE IF EXISTS tdx_cache_meta;
                 CREATE TABLE tdx_cache_meta (version INTEGER NOT NULL);
                 CREATE TABLE cache (
                     key TEXT PRIMARY KEY,
                     ttl_name TEXT NOT NULL,
                     expires_at REAL NOT NULL,
                     size INTEGER NOT NULL,
                     payload BLOB NOT NULL,
                     created_at REAL NOT NULL
                 );
                 CREATE INDEX idx_cache_expires ON cache(expires_at);",
            )?;
            conn.execute(
                "INSERT INTO tdx_cache_meta(version) VALUES (?1)",
                params![SCHEMA_VERSION],
            )?;
        }
        Ok(Self {
            conn: Mutex::new(conn),
            max_bytes,
        })
    }

    pub fn version(&self) -> Result<i64> {
        let c = self.conn.lock().unwrap();
        Ok(c.query_row("SELECT version FROM tdx_cache_meta", [], |r| r.get(0))?)
    }

    fn now_f64() -> f64 {
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs_f64()
    }

    pub fn get(&self, key: &str) -> Result<Option<Vec<u8>>> {
        Ok(self.get_many(&[key])?.into_iter().next().flatten())
    }

    pub fn get_many(&self, keys: &[&str]) -> Result<Vec<Option<Vec<u8>>>> {
        let c = self.conn.lock().unwrap();
        let now = Self::now_f64();
        let mut stmt = c.prepare("SELECT payload, expires_at FROM cache WHERE key=?1")?;
        let mut out = Vec::with_capacity(keys.len());
        for k in keys {
            let row = stmt
                .query_row(params![k], |r| {
                    let payload: Vec<u8> = r.get(0)?;
                    let expires: f64 = r.get(1)?;
                    Ok((payload, expires))
                })
                .ok();
            out.push(row.and_then(|(p, exp)| {
                if exp > 0.0 && now > exp {
                    None
                } else {
                    Some(p)
                }
            }));
        }
        Ok(out)
    }

    pub fn set(&self, key: &str, value: &[u8], ttl: f64, ttl_name: &str) -> Result<()> {
        let c = self.conn.lock().unwrap();
        let now = Self::now_f64();
        let expires = if ttl > 0.0 { now + ttl } else { 0.0 };
        c.execute(
            "INSERT OR REPLACE INTO cache (key, ttl_name, expires_at, size, payload, created_at)
             VALUES (?1,?2,?3,?4,?5,?6)",
            params![key, ttl_name, expires, value.len() as i64, value, now],
        )?;
        Ok(())
    }

    pub fn delete(&self, key: &str) -> Result<()> {
        let c = self.conn.lock().unwrap();
        c.execute("DELETE FROM cache WHERE key=?1", params![key])?;
        Ok(())
    }

    pub fn delete_prefix(&self, prefix: &str) -> Result<usize> {
        let c = self.conn.lock().unwrap();
        let n = c.execute(
            "DELETE FROM cache WHERE key LIKE ?1",
            params![format!("{prefix}%")],
        )?;
        Ok(n)
    }

    /// 清过期行 + 超限按 created_at 淘汰最旧，返回清理条数。
    pub fn sweep(&self) -> Result<usize> {
        let mut c = self.conn.lock().unwrap();
        let tx = c.transaction()?;
        let now = Self::now_f64();
        let mut n = tx.execute(
            "DELETE FROM cache WHERE expires_at > 0 AND expires_at < ?1",
            params![now],
        )?;
        let total: i64 = tx.query_row(
            "SELECT COALESCE(SUM(size),0) FROM cache",
            [],
            |r| r.get(0),
        )?;
        if total > self.max_bytes {
            let mut overflow = total - self.max_bytes;
            let rows: Vec<(String, i64)> = {
                let mut stmt = tx.prepare("SELECT key, size FROM cache ORDER BY created_at ASC")?;
                let iter = stmt.query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?;
                iter.filter_map(Result::ok).collect()
            };
            for (k, sz) in rows {
                if overflow <= 0 {
                    break;
                }
                n += tx.execute("DELETE FROM cache WHERE key=?1", params![k])?;
                overflow -= sz;
            }
        }
        tx.commit()?;
        Ok(n)
    }

    pub fn stats(&self) -> Result<(i64, i64)> {
        let c = self.conn.lock().unwrap();
        Ok(c.query_row(
            "SELECT count(*), COALESCE(SUM(size),0) FROM cache",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )?)
    }
}

/// 仅用于测试的便利构造：临时文件路径。
pub fn open_temp(name: &str) -> Result<(DiskCache, std::path::PathBuf)> {
    let path = std::env::temp_dir().join(format!("tdx-cache-test-{name}-{}.sqlite", std::process::id()));
    let _ = std::fs::remove_file(&path);
    let cache = DiskCache::open(&path, 10 * 1024 * 1024).context("打开临时缓存失败")?;
    Ok((cache, path))
}
