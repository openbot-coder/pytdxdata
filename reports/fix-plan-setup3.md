# 修复方案：SETUP_CMD3 握手毒化 std 数据通道

> 2026-12-22 · 状态：**已实施（v1.0.1）** — 方案 A 落地，issue #22，见 CHANGELOG [1.0.1]。
> 回归结果：线上电池 7/7、6 台 ×3 轮抽样 15/18（3 次失败全在 TCP 不可达主机 103.221.142.82，与改动无关）、
> 离线 626 passed / 2 skipped、`scripts/check_docs.py` 通过。
> 关联调查：`reports/std-vs-mac-probe.json`、`reports/std-cmd-probe.json`、`.workbuddy/memory/2026-12-22.md`

---

## 1. 背景与结论

### 1.1 问题是怎么暴露的

今日上午的探测结论是「std 数据命令 27/27 全灭，必须切 mac 通道」。下午顺着
easy-tdx-plus 新增的 0x0547 加密行情命令做交叉验证时发现：

**std 通道没有死。空壳响应是我们自己握手的第 3 条命令 `SETUP_CMD3` 造成的。**

### 1.2 根因（已二分验证）

`src/pytdxdata/protocol/commands/setup.py` 中，连接建立后按序发送 3 条握手命令：

| # | 命令 | 内容 | 影响 |
|---|------|------|------|
| 1 | `SETUP_CMD1` (0x1893) | 客户端环境设置 | ✅ 安全，且让连接更稳 |
| 2 | `SETUP_CMD2` (0x1894) | 客户端环境设置 | ✅ 安全 |
| 3 | **`SETUP_CMD3` (0x1899)** | GBK 解码为 **「招商证券金钻」** 伪登录（终端名+版本号） | ⚠️ **服务器对数据类命令开始返回空壳** |

二分实测（218.75.126.9:7709，同连接同请求，控制变量）：

| 发送的握手组合 | 0x0547 / 0x05053E 数据响应 |
|---|---|
| 不发握手 | ✅ 真实数据（但抖动，约 50% 超时） |
| 仅 setup1 | ✅ 真实数据 |
| 仅 setup2 | ✅ 真实数据 |
| setup1 + setup2 | ✅ 真实数据 |
| **含 setup3 的任意组合** | ❌ 空壳（`9393` → count=0 / 4 字节空 body） |

### 1.3 影响面（带 setup3 时）

| 受影响 | 不受影响（setup3 不管它们） |
|---|---|
| 0x05053E 五档报价（`get_quotes` 无 fields） | 证券列表 / count / xdxr / finance |
| 0x010C K线（`get_bars` 不复权非 1 分钟） | hist_minute 分时、F10 |
| `get_market_stat()` → **静默全 0**（P0） | MAC 通道全部（0x122E/0x122B/0x122A/0x122F…） |
| 指数 K线 `GetIndexBarsCmd` | EX 通道（0x23FA 盘口、期货报价） |

### 1.4 为什么以前没发现

- `setup.py` 自 v0.4.0 初始开源就存在，历史基准（全市场报价 300ms、五档全绿）都带着 setup3 跑通 → **服务器近期才对该伪登录开始降级处理**。
- pytdx 参考实现不发握手，单次连接约 50% 超时返回 `None`/`[]` → 上午把它当作「服务端退化」的交叉证据，实际是超时抖动，**该证据不成立**。
- 探测脚本走连接池（必发 setup3）→ 27/27 稳定复现空壳，掩盖了真因。

---

## 2. 修复方案

### 方案 A（推荐）：std / mac / ex 三池统一去掉 SETUP_CMD3

**改动**：`pool/connection.py::_send_setup()` 只发送 `SETUP_COMMANDS[:2]`
（或直接改 `setup.py`，把 CMD3 从 `SETUP_COMMANDS` 元组中移除、保留常量并注明原因）。

**依据**：
- 三通道在去掉 CMD3 后的实测电池全绿（见 §3.1），没有任何命令依赖它；
- setup1+2 已足够稳定（本轮高层调用 7/7 首次成功）；
- 改动最小、无配置面。

**风险**：未知是否有「部分服务器必须收到登录包才提供非数据服务」的长尾。
→ 用 §3.2 的回归矩阵兜住。

### 方案 B（保守）：CMD3 变为可选开关

`TdxData(..., setup_login: bool = False)` 或环境变量
`PYPYTDX_DATA_SETUP_LOGIN=1` 才发 CMD3，默认不发。

**适用**：如果回归中发现某类命令/某台主机确实需要登录包。
**代价**：多一个配置面，文档/测试要跟着加。

### 方案 C（不推荐）：仅 std 池去掉 CMD3

mac/ex 保留。虽然实测 mac/ex 不受影响，但 CMD3 对 mac/ex 也没有已知收益，
三池行为不一致反而增加心智负担。仅当回归发现 mac/ex 依赖 CMD3 时降级到此方案。

### 决策建议

**先按方案 A 实施 + 跑 §3 回归；回归若暴露 CMD3 长尾依赖，再降级为方案 B。**

---

## 3. 验证与回归计划

### 3.1 线上实测电池（必跑，改动后当场验）

| # | 用例 | 通过标准 |
|---|---|---|
| 1 | `get_quotes(["sh600519","sz000001"])` | n=2，`bid`/`ask` 各 5 档、买卖阶梯单调、价差合理 |
| 2 | `get_bars("sh600519", KlinePeriod.DAY, count=5)` | n=5，日期连续、close 与报价一致 |
| 3 | `get_market_stat()` | `total_count≈5500`、`up+down+flat=total`、金额 > 0 |
| 4 | `get_security_list` / `get_xdxr` / `get_finance` / `get_minutes` | 与改动前一致 |
| 5 | `get_snapshot`（MAC 0x122A） | 正常返回 |
| 6 | `get_quotes(fields=[...])`（MAC 0x122B） | 正常返回 |
| 7 | `get_quotes(["cffex:IFL0"])`（EX + 0x23FA 盘口） | bid/ask 非空 |
| 8 | 无握手对照（可选） | 确认 setup1+2 相比无握手更稳 |
| 9 | 各主机抽样 ≥5 台重复 3 轮 | 无空壳回归、超时率不升 |

### 3.2 离线测试

- 分文件跑（⚠️ 不要 `test_api.py` + `test_all_interfaces.py` 同跑，Windows 既存 SIGTERM 问题）：
  `test_api.py`、`test_all_interfaces.py`、`test_kline_date.py`、`test_quote_time.py` 等。
- 关注 mock.patch 替身：若测试断言了 setup 字节序列（`SETUP_COMMANDS` 全量），需同步更新。
- ⚠️ 模块级导入名改动会打断 `mock.patch("...")` 字符串替身——优先改**值**（元组内容），不改导入名。

### 3.3 回滚

单 commit、改动集中在 `setup.py` / `connection.py` 一处；出问题
`git revert` 即可恢复原三段握手。无数据迁移、无缓存 schema 变更。

---

## 4. 关联修复（建议同一个 PR 或紧随其后）

| 优先级 | 项 | 说明 |
|---|---|---|
| **P0** | 本方案：去掉 SETUP_CMD3 | 解除 std 五档/K线全灭 + `get_market_stat` 静默全 0 |
| **P1** | `get_market_stat` 空值告警 | 即使根因已修，`qmap` 为空时返回全 0 仍应打 warning/抛错，防再次静默 |
| **P1** | 0x122B 字段 fmt 表补位 | `0x5D/0x5E`（买二量/卖二量）、`0x86~0x8B`（三~五档量）、`0x8C`（委差 `<i>`）目前按 `<f>` 读成垃圾；补完后 **MAC 通道也能拼出完整五档**（参考 easy-tdx-plus `bitmap.py`） |
| **P2** | `SymbolSnapshot.avg_price` 解析异常 | 0x122A body[152] 按 f32 读出 1e-35 垃圾值；`turnover` 偏移语义待对黄金样本核实 |
| **P2** | （可选）收编 0x0547 加密行情 | easy-tdx-plus 独有：XOR 0x93、≤100 只/批、完整五档+内外盘；作为 std 五档备用通道。**依赖方案 A 落地后再评估**（不发 setup3 时 0x05053E 已可用，优先级降低） |
| **P2** | 文档/记忆修正 | ① `MEMORY.md` 中「14 台 0x010C 失效 → standard 退化 mac-only」旧结论要改；② `docs/internals/routing.md` 若写死「五档依赖标准通道」需复核措辞；③ 探测工具 `server_probe` 应同时输出「带/不带 CMD3」两种结果，避免再被握手掩盖 |

---

## 5. 不做的事

- **不改路由**：`router.py` 的 standard/mac 分工维持现状（std 五档恢复后，路由设计依然成立）。
- **不发 0x0547 替换 0x05053E**：0x05053E 恢复后它是主通道；0x0547 只作备用（且已知无握手时才回数据、需重试）。
- **不动 mac/ex 池行为**：它们本来就好，回归确认即可。

---

## 6. 工作量估计

| 步骤 | 内容 | 量级 |
|---|---|---|
| 1 | 改 `setup.py`（+ 注释说明 CMD3 毒化原因与日期） | ~10 行 |
| 2 | §3.1 线上电池 9 项 | 半小时（脚本已有雏形） |
| 3 | 离线测试分文件跑 + 修断言 | 0.5~1 小时（主要看 mock 是否断言握手字节） |
| 4 | P1 两项（market_stat 告警 + fmt 表补位） | ~1 小时 |
| 5 | 文档/CHANGELOG/记忆修正 | ~0.5 小时 |

**合计约半天。** 验收口径：§3.1 全绿 + 离线测试全过 + `scripts/check_docs.py` 通过（若动了公开接口）。
