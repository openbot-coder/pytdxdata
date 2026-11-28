//! 黄金样本离线回放：41 个 Cmd 用 `tests/golden/*.bin` 复现 Python 解析基线。
//!
//! 每个样本双断言：
//! ① `replay_parse` 输出 == `<name>.expected.json`（Python 基线，数值宽松相等）
//! ② `replay_build` 输出 == `<name>.req`（请求帧逐字节）
//!
//! 样本由 `scripts/spike/golden.py record/expected` 生成，CI 不依赖网络。

use serde_json::Value;
use std::path::{Path, PathBuf};
use tdx_proto::{json_diff, replay_build, replay_parse};

fn golden_dir() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("tests")
        .join("golden")
}

#[test]
fn golden_replay_all() {
    let dir = golden_dir();
    let manifest_raw = std::fs::read_to_string(dir.join("manifest.json"))
        .expect("读取 manifest.json（先跑 scripts/spike/golden.py record）");
    let manifest: Value = serde_json::from_str(&manifest_raw).expect("manifest.json 解析");
    let samples = manifest["samples"].as_array().expect("samples 数组");

    let mut failures: Vec<String> = Vec::new();
    let mut checked = 0usize;

    for s in samples {
        let name = s["name"].as_str().unwrap_or("?");
        if s["ok"].as_bool() != Some(true) {
            continue;
        }
        let cmd = s["cmd"].as_str().expect("cmd");
        let channel = s["channel"].as_str().unwrap_or("std");
        let args = &s["args"];
        let body = std::fs::read(dir.join(format!("{name}.bin")))
            .unwrap_or_else(|e| panic!("[{name}] 读 .bin 失败: {e}"));

        // ① 解析 == Python 基线
        let expected_raw = std::fs::read_to_string(dir.join(format!("{name}.expected.json")))
            .unwrap_or_else(|e| panic!("[{name}] 读 expected.json 失败: {e}"));
        let expected: Value = serde_json::from_str(&expected_raw).expect("expected.json 解析");
        match replay_parse(cmd, args, &body) {
            Ok(got) => {
                if !json_eq_l(&got, &expected) {
                    let mut diffs = Vec::new();
                    json_diff(&got, &expected, "$", &mut diffs, 8);
                    failures.push(format!("[{name}] 解析不一致:\n  {}", diffs.join("\n  ")));
                }
            }
            Err(e) => failures.push(format!("[{name}] 解析报错: {e}")),
        }

        // ② 请求帧 == 录制字节
        let req_path = dir.join(format!("{name}.req"));
        if req_path.exists() {
            let want = std::fs::read(&req_path).expect("读 .req");
            match replay_build(cmd, args, channel) {
                Ok(got) => {
                    if got != want {
                        failures.push(format!(
                            "[{name}] 请求帧不一致: got {}B != want {}B\n  got  {:02x?}\n  want {:02x?}",
                            got.len(),
                            want.len(),
                            &got[..got.len().min(24)],
                            &want[..want.len().min(24)]
                        ));
                    }
                }
                Err(e) => failures.push(format!("[{name}] 构造请求报错: {e}")),
            }
        }
        checked += 1;
    }

    assert!(checked >= 41, "样本数不足: {checked}（应≥41）");
    let unique_cmds: std::collections::HashSet<_> = samples
        .iter()
        .filter(|s| s["ok"].as_bool() == Some(true))
        .filter_map(|s| s["cmd"].as_str())
        .collect();
    assert_eq!(unique_cmds.len(), 41, "Cmd 覆盖不足: {:?}", unique_cmds);
    if !failures.is_empty() {
        panic!(
            "黄金样本回放 {checked} 项中 {} 项失败:\n{}",
            failures.len(),
            failures.join("\n")
        );
    }
    println!("黄金样本回放通过: {checked} 项 / 41 个 Cmd（解析+请求帧）");
}

fn json_eq_l(a: &Value, b: &Value) -> bool {
    tdx_proto::json_eq(a, b)
}

#[test]
fn golden_manifest_sane() {
    let dir = golden_dir();
    let raw = std::fs::read_to_string(dir.join("manifest.json")).expect("manifest");
    let m: Value = serde_json::from_str(&raw).expect("manifest json");
    let ok = m["samples"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|s| s["ok"].as_bool() == Some(true))
        .count();
    assert!(ok >= 41, "manifest ok 样本 {ok} < 41");
}
