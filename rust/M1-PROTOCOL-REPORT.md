# M1 协议层交付报告（2026-11-27）

**出口条件：全部单测用样本离线通过 → ✅ 达成。**
45 个黄金样本 / 41 个协议 Cmd 全部离线回放通过；Rust 与 Python 两套解析器
对同一 `expected.json` 基线逐字段匹配（数值宽松相等），**交叉一致**。
解析断言之外，每个样本同时断言**请求帧与录制 `.req` 逐字节相等**。

## 一、交付物

| 项 | 位置 | 说明 |
|---|---|---|
| 黄金样本工具 | `scripts/spike/golden.py` | `record`（裸通道录制 .bin/.req）+ `expected`（Python 基线生成）双子命令；`--only` 局部重录**合并** manifest |
| 黄金样本 | `tests/golden/` | 45 样本 × 3 文件（.bin 解压响应 / .req 请求帧 / .expected.json 基线）+ manifest.json，共 699KB |
| Rust 协议层 | `rust/tdx-proto/src/` | 模块化：primitives / cursor / frame / datetime / types + 9 个协议解析模块（quotes/kline/transaction/minute/seclist/finance/std_ext/mac_ext/ex） |
| 离线回放 | `rust/tdx-proto/src/replay.rs` | `replay_parse` / `replay_build` / `json_eq`（int/float 兼容宽松比对）/ `json_diff`（失败定位） |
| Rust 侧测试 | `rust/tdx-proto/tests/golden.rs` | `golden_replay_all`（45 样本双断言，断言 unique_cmds == 41）+ `golden_manifest_sane` |
| Python 侧测试 | `tests/test_golden_replay.py` | 91 项（manifest 覆盖 + 45 解析回放 + 45 请求帧比对），autouse 清权威小数位表保证确定性 |
| M0 兼容层 | `rust/tdx-proto/src/lib.rs` | `QuoteRow` 定长数组 + 根级 `parse_quotes`，tdx-net / tdx-format / tdxd-bench **零改动**编译 |

## 二、测试口径

| 端 | 命令 | 结果 |
|---|---|---|
| Rust | `cargo test --workspace` | 全绿（5 单测 + golden 双测，workspace 四 crate 编译通过） |
| Python | `.venv/Scripts/python.exe -m pytest tests/test_golden_replay.py` | **91 passed**（0.27s） |

41 Cmd 覆盖：ex_ext 5 + ex_proto 4 + finance 1 + kline 2 + mac 1 + mac_ext 14 +
mac_tick 1 + minute 1 + quotes 1 + security_list 2 + std_ext 5 + transaction 3 + xdxr 1。
变体样本另含 std_quotes 双市场、std/mac 分钟线、ex_bars_min_hk 等，合计 45。

## 三、协议实测定案（与既有认知的差异，均已写进代码注释与记忆）

1. **帧头 version 是 1 字节**：MAC/EX 头 `<BIBHH>` 第 3 字段是 `B`（u8），之前抄成 u16
   会静默错位 —— 从录制 `.req` 字节 xxd 实测定案。
2. **EX_SETUP_CMD 常量实际 92B**（8×8B 样板 + 16B 尾），不是 84B；以 `ex_setup.req` 为准。
3. **0x25xx 是 EX 协议段**：mac_goods(0x2562) / mac_chart_sampling(0x254D) 在 A 股 7709
   全主机超时，channel 改 "ex" 后录成。
4. **serde_json 必须开 `float_roundtrip`**，否则 f64 解析差 1 ULP（逐字段比对会炸）。
5. **mac_server_info 的 8H 块 = 16B**：取前 2 个 u16 后应 `skip(12)`；`skip(14)` 导致
   last_trade_date 解出 84108 等全字段错位。
6. 语义对齐细节：MAC trade_count 是**有符号 i32**；block_meta.md5 不 rstrip（FileMeta.md5 才 rstrip）；
   f10_content 越界静默截断；`put_price(-63)` 规范编码单字节 `[0x7F]`；
   JSON args→Cmd 时 `period`/`adjust` 必须强转枚举（`period.is_minute` 属性）。

## 四、遗留与边界

- `mac_goods` 样本 0 条记录（该 Cmd 全库无调用点，空响应样本恰好覆盖 count=0 路径）；
  后续如补录制调用点再重录。
- `mac_board_members` 依赖 `_convert_board_code`（881363→21363）链，样本已含 5 行数据。
- 黄金样本含录制时刻线上数据，属**离线回归基线**，不承诺与实时行情一致。

## 五、下一步（M2 数据面）

池 / 缓存 / 熔断 / 对冲 + parquet/Arrow 输出；出口条件 B1~B3 达标或据实修订，
并实测 C2 / F1 / F2 基准（PLAN-1.0.0.md §4）。
