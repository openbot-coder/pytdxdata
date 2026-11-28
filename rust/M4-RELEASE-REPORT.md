# M4 发布交付报告（2026-11-27）

> 环境：Windows x86_64 / Rust 1.100.0 (MSVC) / Python 3.13 / maturin 1.16.0
>
> **结论：代码、CI 配置与干净环境验收全部完成；实际 `git tag` / PyPI 发布未执行（待授权）。**

## 一、出口条件对照

| 出口项 | 判定 | 证据 |
|---|---|---|
| wheels CI | ✅ | `wheels.yml`：6 平台目标 × 3 Python 版本安装冒烟；`release.yml` 通过 `workflow_call` 复用同一矩阵 |
| 文档站 | ✅ | `migration-1.0.md` / `support-policy.md` 入导航；`check_docs.py` 全绿；`mkdocs build --strict` 通过 |
| 迁移指南 | ✅ | 逐项兼容对照、唯一语义变化（`get_market_stat` 10×）、回退路径、源码构建 |
| 0.7.x 冻结策略 | ✅ | `support-policy.md`：只修 bug、不加特性；严重数据错误例外需双线修复 |
| 版本对齐 | ✅ | pyproject / `__init__.py` / uv.lock / CHANGELOG / Rust workspace 全部 1.0.0 |
| 全绿发布 | ⚠️ **待授权** | 未打 tag、未推 PyPI；CI 配置已就位，发布动作不在本次开发范围 |
| 干净环境验收 | ✅ | 全新 venv 从 wheel 安装，`import` / 黄金样本解析 / 请求帧 / parquet 写出全通过 |

## 二、PyO3 绑定层

新增 `rust/tdx-core`，crate 名 `_core`，只暴露**无状态纯函数**：

| 函数 | 用途 |
|---|---|
| `replay_parse(cmd, args_json, body)` | 41 Cmd 响应解析 → JSON（与 Python `expected.json` 同形态） |
| `replay_build(cmd, args_json, channel)` | 41 Cmd 请求帧构造 |
| `parse_quotes(body)` / `build_quotes_request(stocks)` | 0x053E 报价快路径 |
| `to_parquet(cmd, rows_json, path)` | 41 Cmd 通用 JSON → Arrow → parquet |
| `field_dictionary()` / `command_fields(cmd)` | 142 字段字典（编译期嵌入同一 JSON） |
| `parquet_schema_version()` / `build_info()` | schema 版本与验收指纹 |

约束：连接池、缓存、重试仍留在 Python 业务层；`_core` 不直接暴露给用户，
唯一入口是 `src/pytdxdata/_native.py`。扩展缺失时 `field_dictionary()` 直接读随包 JSON，
`require_native()` 抛带处置提示的 `NativeUnavailable`，上层 0.7.x 行为完全不受影响。

⚠️ 实现细节：`parse_quotes()` 走 M1 replay 分派而不是 serde 序列化 `QuoteRow`
（后者只是 M0 内部兼容视图，未实现 `Serialize`）。

测试：`tests/test_native.py` 8 项全过（含黄金样本解析/请求帧逐字节比对、parquet `PAR1` 魔数）。

## 三、构建与 wheel

- `pyproject.toml` 构建后端：`uv_build` → `maturin`
- `[tool.maturin]`：`manifest-path = "rust/tdx-core/Cargo.toml"`（Rust 在 workspace 子目录，
  不写这一行 maturin 会把根 `Cargo.toml` 当 crate 并报 `missing field package`）
- `python-source = "src"` + `module-name = "pytdxdata._core"`（mixed layout）
- `features = ["extension-module"]`，PyO3 `abi3-py311` → **一份 wheel 覆盖 Python 3.11+**
- 产物：`dist/pytdxdata-1.0.0-cp311-abi3-win_amd64.whl`，3,085,421 B

### 干净环境验收

```
uv venv .verify-venv --python 3.13
uv pip install --no-index --find-links dist pytdxdata==1.0.0
```

结果：`version 1.0.0` 从 site-packages 加载（非源码目录）、`HAS_NATIVE=True`、
`tdx-core 1.0.0 / parquet schema 1.0.0`；黄金样本 `std_quotes` 解析与 `.req` 请求帧
逐字节一致；parquet 落盘行数正确且文件头为 `PAR1`。

## 四、CI 流水线

| 文件 | 变化 |
|---|---|
| `.github/workflows/wheels.yml`（新增） | 6 目标：Linux x86_64/aarch64（manylinux）、Windows x86_64/aarch64、macOS x86_64/arm64；`maturin-action` 构建；3 个 Python 版本安装冒烟 |
| `.github/workflows/release.yml` | 测试 → sdist + `build-wheels`（复用 wheels.yml）→ OIDC 发布；tag 与 pyproject 版本强校验保留；发布前断言 7 个发行物（6 wheel + 1 sdist） |
| `.github/workflows/ci.yml` | test/build 增加 Rust 工具链（`uv sync` 现在要编扩展）；新增 `rust-test` job：`cargo fmt --check` + `cargo clippy -D warnings` + `cargo test --workspace` |

为使 `-D warnings` 可过，清掉 5 处历史 warning：`conn.rs` 未用 `Context`、
`pool.rs` 未用 `idx` 与双引用 `.clone()`、`manager.rs` 未用 `Duration`（移入 tests 模块）、
`failover.rs` 多余 `mut`。`cargo check --workspace --all-targets` 现零警告。

⚠️ 本机 `cargo test --workspace` 在链接 parquet rlib 时遇到 Windows
`页面文件太小（os error 1455）`，是环境限制；CI Linux runner 不受影响。
分 crate `cargo check --all-targets` 已全绿。

## 五、文档与版本口径

- 新增 `docs/migration-1.0.md`：升级清单、兼容对照表、新增能力、唯一语义变化、源码构建、回退
- 新增 `docs/support-policy.md`：1.0.x 主线 / 0.7.x 冻结 / 平台矩阵 / 免责
- `mkdocs.yml` 导航挂载两页；README 加迁移提示
- 8 处「零运行时依赖」统一改为「**零 Python 三方依赖**」（Rust 扩展随 wheel 提供）
- 版本对齐：`pyproject.toml` / `src/pytdxdata/__init__.py` / `uv.lock` / `CHANGELOG.md`
  / `rust/Cargo.toml` 全部 1.0.0。顺带修复 `__init__.__version__` 长期停在 0.7.2 的漂移。
- `uv lock --check` 全绿

### 5.1 辅助文档全量审计（README / FAQ / SKILL / llms.txt / 贡献指南）

逐文件核对并修正的过时点：

| 文件 | 修正内容 |
|---|---|
| `README.md` | 特性表新增 Rust 核心与 parquet 两行；「零重型依赖」→「零 Python 三方依赖」；导航补迁移指南 / 版本策略 / raw / 核对接口；方法数 28+33 → **70**；开发段注明需 Rust + 测试数 576+；陷阱数 11 → **21** |
| `docs/index.md` | 「3 连接并发分页」→ 多连接；特性表补 Rust / parquet / 核对；目录补迁移、版本策略、raw、字段字典；设计取舍表修正 |
| `docs/llms.txt` | 首行版本与口径；方法数；新增「1.0 的 Rust 核心与 parquet」章节；文档链接补 4 项 |
| `SKILL.md` | frontmatter 触发词补 1.0/parquet/wheel；新增「1.0 的 Rust 核心与 parquet」章节；陷阱表 +4（扩展未编译、查询路径仍是 Python、parquet pyarrow 边界、`get_market_stat` 计数） |
| `docs/API_REFERENCE.md` | 版本 v0.7.2 → **1.0.0**；头部补 raw 层与 parquet 说明；合计 63 → **70** |
| `docs/contributing.md` | 发布流程改为四阶段表（test / sdist / 6 wheel + 3 Python 冒烟 / publish）；tag 示例 0.6.0 → **1.0.0**；补 Trusted Publisher 前置条件 |
| `docs/faq.md` | 新增「1.0 升级与安装」4 问：与 0.7 区别 / 是否要 Rust / parquet 是否要 pyarrow / 0.7 是否还修 |
| `docs/getting-started.md` | 环境要求补平台 wheel 矩阵与源码构建要求；源码段补 `maturin develop` 与 `HAS_NATIVE` 自检 |
| `docs/dataframe.md` | 开头补 `to_parquet` 路径选择 |
| `docs/ai.md` / `docs/internals/architecture.md` / `docs/refactor-audit.md` | 决策表 18 → 21、陷阱 11 → 21；架构图方法数与分页描述；历史审查文档标注时点 |

### 5.2 parquet 路径真实接线（修复文档与实现不一致）

审计发现 `api.py::to_parquet` 一直走 pyarrow，而文档写「parquet 由 Rust 生成，不需要 pyarrow」——
**文档夸大了**。本次修正：

- `pytdxdata._native.to_parquet(data, path, *, cmd)` 新增：dataclass → JSON → Rust `tdx-format`。
- `TdxData.to_parquet()`：**报价列表（`SecurityQuote`）走 Rust 类型化路径，本机未装 pyarrow 也能写**；
  其余模型暂走 pyarrow（Rust 通用展开的列名与 `frames` 列计划不同，迁移前必须 bump `tdx.schema.version`）。
- 测试 `test_tdxdata_to_parquet_quotes_uses_native` 断言确实调用了 Rust 且文件头为 `PAR1`。
- 全部文档改为**精确口径**：「报价 parquet 由 Rust 完成（无需 pyarrow），其余模型暂需 pyarrow」，
  并明确「默认查询路径仍是 Python，只有报价 parquet 与协议编解码显式走 Rust」。

## 六、回归

| 项 | 结果 |
|---|---|
| Python 全量（28 个测试文件逐个跑） | **576 passed / 2 skipped** |
| 新增 `tests/test_native.py` | 8 passed |
| `cargo check --workspace --all-targets` | 零警告 |
| `cargo test --workspace` | 本机 Windows 页面文件 1455 限制（链接 parquet rlib）；分 crate 检查全绿，CI Linux 覆盖 |
| `check_docs.py` | 全绿 |
| `mkdocs build --strict` | **0 warnings**（修复 14 处：CHANGELOG 相对链接 2 + 清单方括号触发 autorefs 12） |
| `ruff`（本次新增/修改文件） | 全绿 |

`test_decimal_sync.py` 的 `exit=1` 是 pytest 收尾清理 `%TEMP%` 时被 safe-delete 拦截，
不是测试失败；换干净 `TMPDIR` 单跑 16 passed / exit=0，已复验。

## 七、未执行（需授权）

- 未打 `v1.0.0` tag、未推 PyPI、未推 Gitea 镜像。
- 发布动作：`git tag v1.0.0 && git push origin v1.0.0` 触发 `release.yml`
  （test → 6 wheel + sdist → OIDC 发布）；Gitea 侧 `git push gitea main --tags`。
- 发布后按版本专用端点 `https://pypi.org/pypi/pytdxdata/1.0.0/json` 验收，
  并检查 GitHub Actions 三条流水线全绿。
