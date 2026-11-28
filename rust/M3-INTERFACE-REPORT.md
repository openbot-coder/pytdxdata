# M3 接口与准确 —— 交付报告（2026-11-27）

## 出口条件

**达标**：双入口就位（41 Cmd 1:1 直通 + 聚合层）；字段字典 142 字段覆盖全部黄金样本；
对账报告 **0 未解释差异**（外部源未装 → 2 项显式 `unverifiable`，不视为核过）。

## 一、双入口

| 入口 | 内容 | 语义 |
|---|---|---|
| `pytdxdata.TdxData` | 聚合层（现有 70 公开方法）+ 新增 `to_arrow()` / `to_parquet()` | 缓存 / 复权 / 批量 / 日期倒推 / Arrow 导出 |
| `pytdxdata.raw.TdxSession` | **41 Cmd 1:1 直通** + `COMMANDS` 注册表 | 无缓存 / 无重试 / 无聚合 / 协议原生 `market:int, code:str` |

- raw 层通道路由来自 M1 黄金样本 manifest：std 14 / mac 14 / ex 13（含 0x25xx 走 EX）。
- 41 个方法全部 `async def`，签名与命令类 `__init__` 逐参数一致（AST 断言）；
  通用 `execute(cmd, channel=None)` 接受任意 Cmd 实例。
- 失败语义：一次往返失败就原样抛异常，`test_no_retry_on_failure` 断言调用数恰好 1。
- 文档：新增 `docs/api/raw.md`（mkdocs 导航已挂），`docs/API_REFERENCE.md` /
  `docs/llms.txt` / `SKILL.md` / `docs/api/index.md` 同步，`scripts/check_docs.py` 全绿。

## 二、字段字典（机器可读）

- 权威源 `src/pytdxdata/fields/dictionary.json`：**142 字段** + **11 条 conventions**，
  覆盖黄金样本出现的全部 138 个字段名（单测断言）。
- 每字段带 `unit` / `scale` / `semantics` / `verifiable_by`；语义陷阱全部收编：
  可转债 ×10、指数 `trade_count`=均价×1000、ETF 无笔数、`pre_close` 对上一交易日、
  K线时间戳=周期结束、美股 `trading_date` 跨日、`server_time` 十进制拼接 + SS≥60 减 40、
  EX 槽位复用、财务 `SCALE=10000`。
- **单一真源**：Rust `tdx-format::field_dictionary()` 用
  `include_str!("../../../src/pytdxdata/fields/dictionary.json")` 编译期嵌入同一文件，
  parquet `tdx.fields` metadata 由此生成；Python `fields.parquet_metadata()` 同形。
  单测断言 Rust 侧确实 `include_str!` 这份 JSON，杜绝双写漂移。
- `verifiable_by=[]` 显式标注第三方核不了的字段（五档/逐笔/持仓/结算/server_time）。

## 三、第三方对账

- 覆盖矩阵来自 PLAN §6（已固化进字典 JSON 的 `reconciliation.matrix`），
  已定源 pywestockdata + yfinance；不可核对域明写「→ 黄金样本 + 人工抽检」。
- 脚本 `scripts/reconcile.py`：`--dry-run`（依赖状态 + 矩阵，不联网）、`--symbols`、
  `--out`。退出码 0=无未解释差异、2=有差异、1=运行错误。**不进 PR CI**（网络波动假红）。
- 量纲自检：我方 `pre_close ÷ 上一交易日日线 close ≈ 1.0`。实测 sh600000
  `pre_close=10.72 / prev_close=10.72`，比值 1.0。
- 实测报告 `reports/reconcile-sample.json`：1 标的、0 差异、2 `unavailable`
  （两个外部源本机未安装）——**诚实标注不可核对，不伪造数据**。
- 文档：`docs/internals/fields-reconcile.md`（含矩阵、用法、退出码语义）。

## 四、测试

- Rust：`cargo test --workspace` 11 组全绿（含 M1 黄金样本 + M2 池故障注入）。
- Python 分文件（避开 Windows 同跑 SIGTERM）：`test_check_docs` 10 / `test_frames` 46 /
  `test_cache` 13 / `test_protocol` 116 / `test_raw` 13 / `test_fields` 6 /
  `test_reconcile` 4 / `test_golden_replay` 91 / `test_all_interfaces` 24 全绿。
- 文档校验 `scripts/check_docs.py` 全绿（新增 2 方法已同步 4 处文档 + 全接口回归覆盖）。

## 五、已知边界（据实）

- 本机 pyarrow 未装，`to_arrow()` / `to_parquet()` 抛 `FrameBackendError`（带安装提示）；
  生产路径的 parquet 由 Rust `tdx-format` 生成，不需要 pyarrow。
- 两个外部源本机未安装，对账只能做到「本方量纲自检 + 外部源显式不可核对」。装源后
  同一脚本即产出逐字段差异报告；这是 POC 框架就绪、外部数据待接入，不是「已核过」。
- raw 层不做分页/切片；80 只/请求是协议硬上限，调用方自理。
