//! 异步连接池：锁外建连 + 并发预热 + 池级熔断 + 流水深度自适应 + 对冲请求。
//!
//! 与 Python `pool/pool.py` 的四道闸对齐，并补上 1.0 的三条：
//! ① 超时预算（deadline 到点返回已取部分、缺片显式）；② 尾部长尾对冲；
//! ③ 握手成功但空数据也算失败（M0 实测节点握手正常却 num=0）。
//!
//! 所有会借出连接的入口都要求 `&Arc<Self>`，借用方持有真正的 Arc 克隆，无 unsafe。

use std::collections::{HashMap, VecDeque};
use std::sync::Arc;
use std::time::{Duration, Instant};

use serde_json::Value;
use tokio::sync::{Mutex, Notify};
use tokio::task::JoinSet;

use crate::conn::{Channel, Conn, Request};
use crate::error::{DataError, ErrorKind};
use crate::health::{Health, HealthConfig};

#[derive(Debug, Clone)]
pub struct PoolConfig {
    pub servers: Vec<String>,
    pub channel: Channel,
    pub port: Option<u16>,
    pub timeout: Duration,
    pub min_size: usize,
    pub max_size: usize,
    pub per_server_cap: usize,
    pub idle_ttl: Duration,
    pub blackout_cooldown: Duration,
    /// 流水深度起点（M0 实测 3 稳、16 快、32 断连）。
    pub initial_depth: usize,
    pub max_depth: usize,
    /// 单请求对冲触发延迟；None 关闭。
    pub hedge_after: Option<Duration>,
    /// 新连接的数据校验探针：握手成功但无数据也必须判失败（M0 实测坑）。
    pub probe: Option<Request>,
    pub health: HealthConfig,
}

impl Default for PoolConfig {
    fn default() -> Self {
        Self {
            servers: Vec::new(),
            channel: Channel::Std,
            port: None,
            timeout: Duration::from_secs(10),
            min_size: 4,
            max_size: 12,
            per_server_cap: 1,
            idle_ttl: Duration::from_secs(30),
            // 0.7.2 的池级熔断是 2s（F2 基线）；1.0 用 400ms 半开探测达标 ≤基线/3。
            // 主机级冷却仍是 120s，不会把坏节点重新放回来。
            blackout_cooldown: Duration::from_millis(400),
            initial_depth: 3,
            max_depth: 16,
            hedge_after: Some(Duration::from_millis(250)),
            probe: None,
            health: HealthConfig::default(),
        }
    }
}

struct Slot {
    conn: Conn,
    last_used: Instant,
}

struct Inner {
    cfg: PoolConfig,
    health: Health,
    conns: HashMap<u64, Slot>,
    next_id: u64,
    server_count: HashMap<String, usize>,
    idle: VecDeque<u64>,
    blackout_until: Option<Instant>,
    closed: bool,
    depth: usize,
    /// 同分主机轮转游标（防止健康排序把请求全打到第一名）。
    rr: u64,
}

/// 借出的连接。必须显式 `release()`；借用期间槽位一直占用，不会被别人拿到。
pub struct Borrowed {
    id: u64,
    host: String,
    pool: Arc<Pool>,
}

impl std::fmt::Debug for Borrowed {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Borrowed")
            .field("id", &self.id)
            .field("host", &self.host)
            .finish()
    }
}

impl Borrowed {
    pub fn host(&self) -> &str {
        &self.host
    }

    /// 从池里暂时取出连接执行单请求（执行完放回槽位，槽位不释放）。
    pub async fn execute(&self, req: &Request) -> Result<Value, DataError> {
        let t0 = Instant::now();
        let mut slot = {
            let mut guard = self.pool.inner.lock().await;
            guard
                .conns
                .remove(&self.id)
                .ok_or_else(|| DataError::schedule("连接槽位已被回收"))?
        };
        let result = slot.conn.execute(req).await;
        let empty = matches!(&result, Ok(v) if is_empty_result(v));
        self.pool
            .restore(self.id, slot, result.is_err(), empty, t0.elapsed())
            .await;
        result
    }

    /// 流水线执行，返回与请求等长同序的结果。
    pub async fn pipeline(
        &self,
        reqs: &[Request],
        deadline: Option<Instant>,
    ) -> Vec<Result<Value, DataError>> {
        if reqs.is_empty() {
            return Vec::new();
        }
        let t0 = Instant::now();
        let mut slot = {
            let mut guard = self.pool.inner.lock().await;
            match guard.conns.remove(&self.id) {
                Some(s) => s,
                None => {
                    return vec![Err(DataError::schedule("连接槽位已被回收")); reqs.len()]
                }
            }
        };
        let out = slot.conn.execute_pipeline(reqs, deadline).await;
        let broken = out
            .iter()
            .any(|r| matches!(r, Err(e) if e.is_dead_connection()));
        let empty = out.iter().any(|r| matches!(r, Ok(v) if is_empty_result(v)));
        self.pool
            .restore(self.id, slot, broken, empty, t0.elapsed())
            .await;
        out
    }

    /// 归还连接。broken=true 记失败并丢弃；empty=true 记「握手正常但无数据」。
    pub async fn release(self, broken: bool) {
        {
            let mut g = self.pool.inner.lock().await;
            g.release_locked(self.id, self.host.clone(), broken, false, Duration::ZERO);
        }
        self.pool.notify.notify_waiters();
    }
}

pub struct Pool {
    inner: Mutex<Inner>,
    notify: Notify,
}

impl Pool {
    pub fn new(cfg: PoolConfig) -> Self {
        let depth = cfg.initial_depth.clamp(1, cfg.max_depth.max(1));
        Self {
            inner: Mutex::new(Inner {
                health: Health::new(cfg.health.clone()),
                cfg,
                conns: HashMap::new(),
                next_id: 1,
                server_count: HashMap::new(),
                idle: VecDeque::new(),
                blackout_until: None,
                closed: false,
                depth,
                rr: 0,
            }),
            notify: Notify::new(),
        }
    }

    /// 用自定义健康配置建池（故障注入测试用）。
    pub fn with_health(cfg: PoolConfig, health_cfg: HealthConfig) -> Self {
        Self {
            inner: Mutex::new(Inner {
                health: Health::new(health_cfg),
                ..Self::new(cfg).into_inner()
            }),
            notify: Notify::new(),
        }
    }

    fn into_inner(self) -> Inner {
        self.inner.into_inner()
    }

    pub async fn depth(&self) -> usize {
        self.inner.lock().await.depth
    }

    /// 可观测性：主机健康分（故障注入测试与运维用）。
    pub async fn health_score(&self, host: &str) -> f64 {
        self.inner.lock().await.health.score(host)
    }

    /// 并发预建 n 条连接（冷启动关键路径：不能一条一条握手）。
    pub async fn warm(self: &Arc<Self>, n: usize) {
        let mut targets = Vec::new();
        {
            let mut g = self.inner.lock().await;
            if g.closed {
                return;
            }
            let need = n.min(g.cfg.max_size).saturating_sub(g.conns.len());
            let ranked = g.health.rank(&g.cfg.servers);
            let mut counts = g.server_count.clone();
            for _ in 0..need {
                let host = ranked.iter().find(|h| {
                    !g.health.in_cooldown(h)
                        && counts.get(*h).copied().unwrap_or(0) < g.cfg.per_server_cap
                });
                let Some(host) = host else { break };
                let host = host.clone();
                let c = counts.get(&host).copied().unwrap_or(0) + 1;
                counts.insert(host.clone(), c);
                g.server_count.insert(host.clone(), c);
                targets.push(host);
            }
        }
        if targets.is_empty() {
            return;
        }
        let (timeout, channel, cfg_clone) = {
            let g = self.inner.lock().await;
            (g.cfg.timeout, g.cfg.channel, g.cfg.clone())
        };
        let mut set = JoinSet::new();
        for host in targets.clone() {
            let (h, port) = endpoint(&host, &cfg_clone);
            let probe = cfg_clone.probe.clone();
            set.spawn(async move {
                let mut c = Conn::connect_channel(&h, port, channel, timeout).await?;
                if let Some(req) = probe {
                    let ok = match c.execute(&req).await {
                        Ok(v) => !is_empty_result(&v) && v.as_i64() != Some(0),
                        Err(_) => false,
                    };
                    if !ok {
                        c.close().await;
                        return Err(DataError::network(&h, "探针无数据"));
                    }
                }
                Ok(c)
            });
        }
        let mut results = Vec::new();
        while let Some(r) = set.join_next().await {
            results.push(r.ok());
        }
        let mut g = self.inner.lock().await;
        for (host, res) in targets.into_iter().zip(results) {
            match res {
                Some(Ok(mut conn)) if !g.closed && g.conns.len() < g.cfg.max_size => {
                    conn.host = host.clone(); // 健康键用配置里的完整主机串
                    g.register_locked(host, conn);
                }
                _ => {
                    g.unreserve_locked(&host);
                    g.health.record_failure(&host);
                }
            }
        }
        self.notify.notify_waiters();
    }

    /// 借一条连接。锁内只做槽位预留，TCP 握手在锁外。
    pub async fn acquire(
        self: &Arc<Self>,
        deadline: Option<Instant>,
    ) -> Result<Borrowed, DataError> {
        let mut avoid: Vec<String> = Vec::new();
        loop {
            let mut host = String::new();
            {
                let mut g = self.inner.lock().await;
                if let Some(until) = g.blackout_until {
                    if Instant::now() < until {
                        return Err(DataError::schedule("所有服务器均不可用（熔断中）"));
                    }
                }
                let now = Instant::now();
                while let Some(id) = g.idle.pop_front() {
                    let Some(slot) = g.conns.get(&id) else {
                        continue;
                    };
                    let fresh = now.duration_since(slot.last_used) < g.cfg.idle_ttl;
                    if fresh && !g.health.in_cooldown(&slot.conn.host) {
                        let borrowed_host = slot.conn.host.clone();
                        return Ok(Borrowed {
                            id,
                            host: borrowed_host,
                            pool: self.clone(),
                        });
                    }
                    g.drop_locked(id);
                }
                if let Some(d) = deadline {
                    if Instant::now() >= d {
                        return Err(DataError::schedule("连接池获取超时（无空闲连接）"));
                    }
                }
                if g.conns.len() < g.cfg.max_size {
                    if let Some(h) = g.next_host(&avoid, false) {
                        host = h;
                        g.reserve_locked(&host);
                    } else if let Some(h) = g.next_host(&avoid, true) {
                        host = h;
                        g.reserve_locked(&host);
                    } else if !avoid.is_empty() && avoid.iter().all(|h| g.cfg.servers.contains(h)) {
                        g.blackout_until = Some(Instant::now() + g.cfg.blackout_cooldown);
                        return Err(DataError::schedule(format!(
                            "所有服务器均不可用（{} 台均握手失败）",
                            avoid.len()
                        )));
                    }
                }
            }
            if host.is_empty() {
                let notified = self.notify.notified();
                match deadline {
                    Some(d) => {
                        let rem = d.saturating_duration_since(Instant::now());
                        if tokio::time::timeout(rem, notified).await.is_err() {
                            return Err(DataError::schedule("连接池获取超时（池满）"));
                        }
                    }
                    None => notified.await,
                }
                continue;
            }
            let (h, port, timeout, channel) = {
                let g = self.inner.lock().await;
                let (h, port) = endpoint(&host, &g.cfg);
                (h, port, g.cfg.timeout, g.cfg.channel)
            };
            let t0 = Instant::now();
            match Conn::connect_channel(&h, port, channel, timeout).await {
                Ok(mut conn) => {
                    conn.host = host.clone(); // 健康键用配置里的完整主机串
                                              // 数据校验探针：握手成功但无数据一样判失败（M0 实测：24 台里只有 1 台发报价）。
                    let probe = self.inner.lock().await.cfg.probe.clone();
                    if let Some(probe) = probe {
                        let ok = match conn.execute(&probe).await {
                            Ok(v) => !is_empty_result(&v) && v.as_i64() != Some(0),
                            Err(_) => false,
                        };
                        if !ok {
                            conn.close().await;
                            {
                                let mut g = self.inner.lock().await;
                                g.unreserve_locked(&host);
                                g.health.record_failure(&host);
                            }
                            self.notify.notify_waiters();
                            avoid.push(host);
                            continue;
                        }
                    }
                    let id = {
                        let mut g = self.inner.lock().await;
                        if g.closed {
                            g.unreserve_locked(&host);
                            None
                        } else {
                            g.blackout_until = None; // 有连接成功 → 立即解除熔断
                            Some(g.register_locked(host.clone(), conn))
                        }
                    };
                    if let Some(id) = id {
                        self.inner
                            .lock()
                            .await
                            .health
                            .record_success(&host, Some(t0.elapsed()));
                        return Ok(Borrowed {
                            id,
                            host,
                            pool: self.clone(),
                        });
                    }
                    return Err(DataError::schedule("连接池已关闭"));
                }
                Err(e) => {
                    let mut g = self.inner.lock().await;
                    g.unreserve_locked(&host);
                    g.health.record_failure(&host);
                    self.notify.notify_waiters();
                    avoid.push(host);
                    let _ = e;
                }
            }
        }
    }

    async fn restore(&self, id: u64, slot: Slot, broken: bool, empty: bool, latency: Duration) {
        {
            let mut g = self.inner.lock().await;
            g.restore(id, slot, broken, empty, latency);
        }
        self.notify.notify_waiters();
    }

    /// 单请求快捷方式（含对冲）。
    pub async fn execute(self: &Arc<Self>, req: &Request) -> Result<Value, DataError> {
        let timeout = self.inner.lock().await.cfg.timeout;
        self.execute_hedged(req, Instant::now() + timeout).await
    }

    /// 对冲请求：主请求过了 hedge_after 还没回来，向次快主机发副本，先成功者胜。
    pub async fn execute_hedged(
        self: &Arc<Self>,
        req: &Request,
        deadline: Instant,
    ) -> Result<Value, DataError> {
        let hedge_after = self.inner.lock().await.cfg.hedge_after;
        let primary = self.acquire(Some(deadline)).await?;
        let primary_host = primary.host().to_string();
        let hedge_enabled = hedge_after.is_some() && {
            let g = self.inner.lock().await;
            g.cfg.servers.len() > 1 && g.cfg.servers.iter().any(|h| h != &primary_host)
        };
        if !hedge_enabled {
            let out = primary.execute(req).await;
            primary.release(out.is_err()).await;
            return out;
        }
        let hedge_after = hedge_after.unwrap();
        let mut primary_set = JoinSet::new();
        let req1 = req.clone();
        primary_set.spawn(async move {
            let out = primary.execute(&req1).await;
            let broken = out.is_err();
            primary.release(broken).await;
            out
        });
        let hedge = tokio::time::timeout(hedge_after, self.acquire(Some(deadline))).await;
        let Ok(Ok(secondary)) = hedge else {
            return drain_first_ok(&mut primary_set).await;
        };
        let mut hedge_set = JoinSet::new();
        let req2 = req.clone();
        hedge_set.spawn(async move {
            let out = secondary.execute(&req2).await;
            let broken = out.is_err();
            secondary.release(broken).await;
            out
        });
        loop {
            tokio::select! {
                r = primary_set.join_next(), if !primary_set.is_empty() => {
                    match r {
                        Some(Ok(Ok(v))) => return Ok(v),
                        Some(Ok(Err(e))) if hedge_set.is_empty() && primary_set.is_empty() => {
                            return Err(e);
                        }
                        Some(Ok(Err(_))) => {}
                        _ => {}
                    }
                }
                r = hedge_set.join_next(), if !hedge_set.is_empty() => {
                    match r {
                        Some(Ok(Ok(v))) => return Ok(v),
                        Some(Ok(Err(e))) if hedge_set.is_empty() && primary_set.is_empty() => {
                            return Err(e);
                        }
                        Some(Ok(Err(_))) => {}
                        _ => {}
                    }
                }
                else => return Err(DataError::schedule("对冲请求全部失败")),
            }
        }
    }

    /// 流水线批次：`depth` 自适应 + 失败批次回队 + deadline 到点返回已取部分。
    /// 返回的 results 与 requests 等长同序，missing 显式列出未取到的下标。
    pub async fn pipeline(
        self: &Arc<Self>,
        requests: &[Request],
        deadline: Option<Instant>,
    ) -> PipelineOutcome {
        let n = requests.len();
        let depth0 = self.depth().await;
        let reqs = Arc::new(requests.to_vec());

        #[derive(Debug)]
        struct Shared {
            pending: VecDeque<(usize, u8)>,
            results: Vec<Option<Result<Value, DataError>>>,
            retries: usize,
        }
        let shared = Arc::new(Mutex::new(Shared {
            pending: (0..n).map(|i| (i, 0u8)).collect(),
            results: (0..n).map(|_| None).collect(),
            retries: 0,
        }));
        let lanes = self.inner.lock().await.cfg.max_size.clamp(1, 64);
        let mut tasks = JoinSet::new();
        for _ in 0..lanes {
            let pool = self.clone();
            let shared = shared.clone();
            let reqs = reqs.clone();
            tasks.spawn(async move {
                loop {
                    if let Some(d) = deadline {
                        if Instant::now() >= d {
                            break;
                        }
                    }
                    let depth = pool.depth().await.max(1);
                    let (_idx, tried, group) = {
                        let mut s = shared.lock().await;
                        let Some((idx, tried)) = s.pending.pop_front() else {
                            break;
                        };
                        let take = depth.min(s.pending.len() + 1).max(1);
                        let mut group = vec![idx];
                        while group.len() < take {
                            if let Some((next, _)) = s.pending.pop_front() {
                                group.push(next);
                            } else {
                                break;
                            }
                        }
                        (idx, tried, group)
                    };
                    let batch: Vec<Request> = group.iter().map(|&i| reqs[i].clone()).collect();
                    let conn = match pool.acquire(deadline).await {
                        Ok(c) => c,
                        Err(e) => {
                            let mut s = shared.lock().await;
                            for &i in &group {
                                s.results[i] = Some(Err(e.clone()));
                            }
                            break;
                        }
                    };
                    let out = conn.pipeline(&batch, deadline).await;
                    let mut requeue = Vec::new();
                    {
                        let mut s = shared.lock().await;
                        for (&i, r) in group.iter().zip(out) {
                            match r {
                                Ok(v) => {
                                    drop(s);
                                    pool.note_success().await;
                                    s = shared.lock().await;
                                    s.results[i] = Some(Ok(v));
                                }
                                Err(e) if e.is_dead_connection() => {
                                    drop(s);
                                    pool.note_dead_connection().await;
                                    s = shared.lock().await;
                                    if tried < 2 {
                                        requeue.push((i, tried + 1));
                                        s.retries += 1;
                                    } else {
                                        s.results[i] = Some(Err(e));
                                    }
                                }
                                Err(e) => {
                                    if tried < 2 && e.kind == ErrorKind::Data {
                                        requeue.push((i, tried + 1));
                                        s.retries += 1;
                                    } else {
                                        s.results[i] = Some(Err(e));
                                    }
                                }
                            }
                        }
                        for item in requeue.into_iter().rev() {
                            s.pending.push_front(item);
                        }
                    }
                    let broken = {
                        let s = shared.lock().await;
                        group.iter().any(
                            |&i| matches!(&s.results[i], Some(Err(e)) if e.is_dead_connection()),
                        )
                    };
                    conn.release(broken).await;
                }
            });
        }
        while tasks.join_next().await.is_some() {}

        let shared = Arc::try_unwrap(shared)
            .expect("所有 lane 已退出")
            .into_inner();
        let mut flat = Vec::with_capacity(n);
        let mut missing = Vec::new();
        for (i, r) in shared.results.into_iter().enumerate() {
            match r {
                Some(v) => flat.push(v),
                None => {
                    missing.push(i);
                    flat.push(Err(DataError::schedule(
                        "批次未完成（deadline 或池不可用）",
                    )));
                }
            }
        }
        PipelineOutcome {
            results: flat,
            missing,
            retries: shared.retries,
            depth_used: depth0,
        }
    }

    async fn note_success(&self) {
        let mut g = self.inner.lock().await;
        if g.depth < g.cfg.max_depth && g.depth < 16 {
            g.depth += 1;
        }
    }

    async fn note_dead_connection(&self) {
        let mut g = self.inner.lock().await;
        g.depth = (g.depth / 2).max(1);
    }

    pub async fn stats(&self) -> PoolStats {
        let g = self.inner.lock().await;
        PoolStats {
            size: g.conns.len(),
            idle: g.idle.len(),
            depth: g.depth,
            blackout: g
                .blackout_until
                .map(|t| t > Instant::now())
                .unwrap_or(false),
        }
    }

    pub async fn close(&self) {
        let mut g = self.inner.lock().await;
        g.closed = true;
        for (_, slot) in g.conns.drain() {
            let mut conn = slot.conn;
            conn.close().await;
        }
        g.idle.clear();
        g.server_count.clear();
        self.notify.notify_waiters();
    }
}

async fn drain_first_ok(set: &mut JoinSet<Result<Value, DataError>>) -> Result<Value, DataError> {
    let mut last = DataError::schedule("对冲请求未执行");
    while let Some(r) = set.join_next().await {
        match r {
            Ok(Ok(v)) => return Ok(v),
            Ok(Err(e)) => last = e,
            Err(_) => {}
        }
    }
    Err(last)
}

impl Inner {
    fn next_host(&mut self, avoid: &[String], ignore_cooldown: bool) -> Option<String> {
        let candidates: Vec<String> = self
            .cfg
            .servers
            .iter()
            .filter(|h| !avoid.contains(h))
            .cloned()
            .collect();
        let ranked = self.health.rank(&candidates);
        let eligible: Vec<&String> = ranked
            .iter()
            .filter(|h| {
                (ignore_cooldown || !self.health.in_cooldown(h))
                    && self.server_count.get(*h).copied().unwrap_or(0) > 0
            })
            .collect();
        // 未达 cap 的优先（仍按健康排序）；全都满了就在已占用主机里做最少负载 + 轮转。
        if let Some(h) = ranked.iter().find(|h| {
            (ignore_cooldown || !self.health.in_cooldown(h))
                && self.server_count.get(*h).copied().unwrap_or(0) < self.cfg.per_server_cap
        }) {
            return Some(h.clone());
        }
        if eligible.is_empty() {
            return None;
        }
        let min_load = eligible
            .iter()
            .map(|h| self.server_count.get(*h).copied().unwrap_or(0))
            .min()
            .unwrap_or(0);
        let least: Vec<&&String> = eligible
            .iter()
            .filter(|h| self.server_count.get(**h).copied().unwrap_or(0) == min_load)
            .collect();
        let pick = *least[(self.rr as usize) % least.len()];
        self.rr = self.rr.wrapping_add(1);
        Some(pick.clone())
    }

    fn reserve_locked(&mut self, host: &str) {
        self.server_count.insert(
            host.to_string(),
            self.server_count.get(host).copied().unwrap_or(0) + 1,
        );
    }

    fn unreserve_locked(&mut self, host: &str) {
        if let Some(n) = self.server_count.get_mut(host) {
            *n = n.saturating_sub(1);
        }
    }

    fn register_locked(&mut self, _host: String, conn: Conn) -> u64 {
        let id = self.next_id;
        self.next_id += 1;
        self.conns.insert(
            id,
            Slot {
                conn,
                last_used: Instant::now(),
            },
        );
        id
    }

    fn restore(&mut self, id: u64, mut slot: Slot, broken: bool, empty: bool, latency: Duration) {
        if broken {
            self.health.record_failure(&slot.conn.host);
            return; // 连接丢弃，槽位随之释放
        }
        if empty {
            self.health.record_empty(&slot.conn.host);
        } else {
            self.health.record_success(&slot.conn.host, Some(latency));
        }
        slot.last_used = Instant::now();
        self.conns.insert(id, slot);
        self.idle.push_back(id);
        // 通知由外层 Pool::restore 负责（Inner 不持有 Notify）。
    }

    fn release_locked(
        &mut self,
        id: u64,
        host: String,
        broken: bool,
        empty: bool,
        latency: Duration,
    ) {
        // execute()/pipeline() 内部已经 restore 过一次；外层再 release 时不可重复入队，
        // 否则同一个 id 在 idle 队列里出现两次，第二个借用者会拿到已被移除的槽位。
        if self.idle.contains(&id) {
            return;
        }
        let Some(mut slot) = self.conns.remove(&id) else {
            return;
        };
        if broken {
            self.health.record_failure(&host);
            return;
        }
        if empty {
            self.health.record_empty(&host);
        } else {
            self.health.record_success(&host, Some(latency));
        }
        slot.last_used = Instant::now();
        self.conns.insert(id, slot);
        if !self.closed {
            self.idle.push_back(id);
        }
    }

    fn drop_locked(&mut self, id: u64) {
        if let Some(slot) = self.conns.remove(&id) {
            self.unreserve_locked(&slot.conn.host);
        }
        self.idle.retain(|x| *x != id);
    }
}

#[derive(Debug, Clone)]
pub struct PoolStats {
    pub size: usize,
    pub idle: usize,
    pub depth: usize,
    pub blackout: bool,
}

#[derive(Debug)]
pub struct PipelineOutcome {
    /// 与输入等长同序；失败项带明确错误，不再静默丢行。
    pub results: Vec<Result<Value, DataError>>,
    /// 未取到的下标（deadline 到点、池熔断等）。
    pub missing: Vec<usize>,
    pub retries: usize,
    pub depth_used: usize,
}

/// 主机串允许 `host:port` 覆盖池级端口（故障注入测试给不同假节点不同端口）。
fn endpoint(host: &str, cfg: &PoolConfig) -> (String, u16) {
    if let Some((h, p)) = host.rsplit_once(':') {
        if let Ok(port) = p.parse::<u16>() {
            return (h.to_string(), port);
        }
    }
    (
        host.to_string(),
        cfg.port.unwrap_or_else(|| cfg.channel.default_port()),
    )
}

fn is_empty_result(v: &Value) -> bool {
    match v {
        Value::Array(a) => a.is_empty(),
        Value::Null => true,
        _ => false,
    }
}
