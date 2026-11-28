# 字段字典与第三方对账

1.0 的「更准」承诺由三件事撑起来：黄金样本（M1，离线可重放）、字段字典（本页）、
第三方对账（每日 job，不进 CI）。

## 字段字典（机器可读）

权威源是 [`src/pytdxdata/fields/dictionary.json`](https://github.com/openbot-coder/pytdxdata/blob/main/src/pytdxdata/fields/dictionary.json)：
142 个字段，每个带 `unit` / `scale` / `semantics` / `verifiable_by`；
11 条 `conventions` 把散落在文档里的语义陷阱收编：

- 可转债日线 `amount/vol` 是均价 **×10**（手=10张）；
- 指数逐笔 `trade_count` 是**均价×1000** 不是笔数，深 399xxx `amount` 是全板块口径；
- ETF/LOF 协议无笔数，`trade_count_available=False` 与「0 笔」不是一回事；
- `pre_close` 校验必须比**上一交易日**日线 close；
- K 线时间戳是周期**结束**时刻；
- 美股交易日跨两个北京自然日，按 `trading_date` 聚合；
- `server_time` 十进制位拼接，SS=50~59 服务端写 90~99，指数恒空串；
- EX 0x23FF 槽位 5/7 在权益与期货期权间复用（`amount` 恒 0 是协议限制）；
- 财务字段 `SCALE=10000`（万股/万元）。

Python 侧 `pytdxdata.fields.load()` 读它，Rust 侧 `tdx-format` 用 `include_str!`
编译期嵌入**同一文件**写进 parquet 的 `tdx.fields` metadata —— 不存在双写漂移。

## 第三方对账

已定源：**pywestockdata + yfinance**（2026-11-27 拍板）。覆盖矩阵先行：

| 数据域 | pywestockdata | yfinance | 强度 |
|---|---|---|---|
| A股/美股/港股日线 OHLCV、复权 | ✅ | ✅ | 强，逐字段 |
| 财务/股本 | ✅ | ✅ | 强 |
| 分时/分钟 K 线 | 部分 | 近期短窗 | 中，按窗口抽查 |
| 实时报价 | 部分 | 延迟 15 分钟 | 中，只对盘后快照 |
| 五档/逐笔/板块/期货持仓量 | ❌ | ❌ | **不可核对** → 黄金样本 + 人工抽检 |

```bash
# 只看矩阵与依赖状态（不联网）
python scripts/reconcile.py --dry-run

# 每日 job（可挂 cron / GitHub Actions schedule，不进 PR CI）
python scripts/reconcile.py --symbols sh600000,sz000001 \
    --out reports/reconcile-$(date +%Y%m%d).json
```

退出码：`0` = 无未解释差异（含显式不可核对），`2` = 有差异，`1` = 运行错误。
外部源未安装或无返回时标 `unavailable` / `unverifiable`，**不视为通过**，也绝不伪造数值。
量纲自检用「我方 `pre_close` ÷ 上一交易日 close ≈ 1.0」。

## 全接口逐字段清单

[逐字段核对清单](FIELD-CHECKLIST.md) 覆盖 41 个 raw Cmd + 70 个 `TdxData` 公开方法，
逐字段给出输入参数、输出字段、核对方法（G 黄金样本 / X 外部源 / I 自洽 / M 人工）、
对方对应字段与判据，并列出 18 格市场×品种覆盖矩阵和当前阻塞项。
机器可读版在 `reports/field-checklist.csv`，可筛选版在 `reports/field-checklist.html`。
