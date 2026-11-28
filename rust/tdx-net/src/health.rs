//! 健康分引擎：失败乘性 ×0.5 / 成功加性 +0.2 / 失败即冷却 / EWMA 延迟。
//! 与 Python `pool/health.py` 语义一致，排序键 = 延迟 / 健康分。

use std::collections::HashMap;
use std::time::{Duration, Instant};

#[derive(Debug, Clone)]
pub struct HealthConfig {
    pub cooldown: Duration,
    pub fail_penalty: f64,
    pub success_bonus: f64,
    pub ewma_alpha: f64,
    pub min_score: f64,
    /// 本轮数据校验失败（握手成功但空数据）也算失败。
    pub empty_is_failure: bool,
}

impl Default for HealthConfig {
    fn default() -> Self {
        Self {
            cooldown: Duration::from_secs(120),
            fail_penalty: 0.5,
            success_bonus: 0.2,
            ewma_alpha: 0.3,
            min_score: 0.05,
            empty_is_failure: true,
        }
    }
}

#[derive(Debug, Default, Clone)]
struct HostState {
    score: f64,
    fail_streak: u32,
    cooldown_until: Option<Instant>,
    ewma: Option<f64>,
}

#[derive(Debug, Clone)]
pub struct Health {
    cfg: HealthConfig,
    states: HashMap<String, HostState>,
}

impl Health {
    pub fn new(cfg: HealthConfig) -> Self {
        Self {
            cfg,
            states: HashMap::new(),
        }
    }

    fn state_mut(&mut self, host: &str) -> &mut HostState {
        self.states
            .entry(host.to_string())
            .or_insert_with(|| HostState {
                score: 1.0,
                ..Default::default()
            })
    }

    pub fn record_success(&mut self, host: &str, latency: Option<Duration>) {
        let (bonus, alpha) = (self.cfg.success_bonus, self.cfg.ewma_alpha);
        let st = self.state_mut(host);
        st.score = (st.score + bonus).min(1.0);
        st.fail_streak = 0;
        st.cooldown_until = None;
        if let Some(lat) = latency {
            let v = lat.as_secs_f64();
            st.ewma = Some(match st.ewma {
                None => v,
                Some(old) => alpha * v + (1.0 - alpha) * old,
            });
        }
    }

    pub fn record_failure(&mut self, host: &str) {
        let (penalty, min_score, cooldown) =
            (self.cfg.fail_penalty, self.cfg.min_score, self.cfg.cooldown);
        let st = self.state_mut(host);
        st.score = (st.score * penalty).max(min_score);
        st.fail_streak += 1;
        st.cooldown_until = Some(Instant::now() + cooldown);
    }

    /// 握手成功但无数据 —— M0 实测的坑，必须当成失败。
    pub fn record_empty(&mut self, host: &str) {
        if self.cfg.empty_is_failure {
            self.record_failure(host);
        }
    }

    pub fn score(&self, host: &str) -> f64 {
        self.states.get(host).map(|s| s.score).unwrap_or(1.0)
    }

    pub fn latency(&self, host: &str) -> f64 {
        self.states
            .get(host)
            .and_then(|s| s.ewma)
            .unwrap_or(f64::INFINITY)
    }

    pub fn effective_latency(&self, host: &str) -> f64 {
        self.latency(host) / self.score(host)
    }

    pub fn in_cooldown(&self, host: &str) -> bool {
        self.states
            .get(host)
            .and_then(|s| s.cooldown_until)
            .map(|t| Instant::now() < t)
            .unwrap_or(false)
    }

    /// 未冷却的排前面，其余按 effective_latency 升序。
    pub fn rank(&self, candidates: &[String]) -> Vec<String> {
        let mut ok: Vec<String> = candidates
            .iter()
            .filter(|h| !self.in_cooldown(h))
            .cloned()
            .collect();
        let mut bad: Vec<String> = candidates
            .iter()
            .filter(|h| self.in_cooldown(h))
            .cloned()
            .collect();
        ok.sort_by(|a, b| {
            self.effective_latency(a)
                .total_cmp(&self.effective_latency(b))
        });
        bad.sort_by(|a, b| {
            self.effective_latency(a)
                .total_cmp(&self.effective_latency(b))
        });
        ok.extend(bad);
        ok
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cfg() -> HealthConfig {
        HealthConfig {
            cooldown: Duration::from_millis(30),
            ..Default::default()
        }
    }

    #[test]
    fn failure_cooldown_and_recovery() {
        let mut h = Health::new(cfg());
        assert_eq!(h.score("h1"), 1.0);
        h.record_failure("h1");
        assert_eq!(h.score("h1"), 0.5);
        assert!(h.in_cooldown("h1"));
        h.record_success("h1", Some(Duration::from_millis(20)));
        assert_eq!(h.score("h1"), 0.7);
        assert!(!h.in_cooldown("h1"));
        assert!((h.latency("h1") - 0.02).abs() < 1e-9);
        h.record_success("h1", Some(Duration::from_millis(40)));
        assert!((h.latency("h1") - 0.026).abs() < 1e-9); // 0.3*0.04+0.7*0.02
    }

    #[test]
    fn rank_puts_cooldown_last() {
        let mut h = Health::new(cfg());
        let hosts = vec!["a".to_string(), "b".to_string()];
        h.record_success("b", Some(Duration::from_millis(1)));
        h.record_failure("a");
        assert_eq!(h.rank(&hosts), vec!["b", "a"]);
    }
}
