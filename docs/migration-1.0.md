# 从 0.7.x 迁移到 1.0.0

> 1.0.0 的兼容性承诺：**方法名不改、参数不改、返回语义不改，只加不减**。
> 唯一的语义纠正是 `get_market_stat()` 的计数（0.7.x 多乘了 10，属 bug 修复）。

## 一、升级清单（按顺序做）

| 步骤 | 动作 | 验收 |
|---|---|---|
| 1 | `pip install --upgrade pytdxdata==1.0.0` | `python -c "from pytdxdata._native import build_info; print(build_info())"` 打印 `tdx-core …` |
| 2 | 原样跑一遍业务冒烟（报价 / K 线 / 逐笔各一次） | 返回结构与 0.7.x 一致 |
| 3 | 检查是否用到了 `get_market_stat()` 的计数字段 | 见下文「唯一语义变化」 |
| 4 | 需要 parquet 时再评估 `to_arrow()` / `to_parquet()` | 不再需要自行装 pyarrow |

如果第 1 步打印 `pure-python fallback`，说明装的是源码构建且未编译扩展：功能仍可用，
但没有 Rust 加速与内置 parquet 写出。改用官方 wheel 或按
[源码构建](#五源码构建) 安装 maturin 后重新构建。

## 二、兼容性对照

| 项目 | 0.7.x | 1.0.0 |
|---|---|---|
| `TdxData` 公开方法 | 全部 | **全部保留**，签名不变 |
| 默认返回 | `list[dataclass]` | **不变**（`df=None`） |
| `TdxData(df="polars"\|"pandas")` | 支持 | 支持，行为不变 |
| 运行时依赖 | 零 Python 三方依赖 | **零 Python 三方依赖**（parquet 由 Rust 生成） |
| 协议实现 | 纯 Python | Rust 核心 + Python 业务语义；`raw` 层可绕过上层 |
| K 线日期倒推 / 缓存 / 批量流水线 | 支持 | 支持，行为不变 |
| 小数位同步后台任务 | 支持 | 支持 |
| 安装方式 | 纯 Python wheel，任意平台 | 编译 wheel（Win/Linux/macOS × cp311–313）；源码构建需 Rust 工具链 |

## 三、新增能力

### 3.1 基础协议层 `pytdxdata.raw`

41 个命令 1:1 直通，无缓存、无重试、无聚合，用于排查协议问题或做新场景：

```python
import pytdxdata.raw as raw

session = await raw.TdxSession.connect()
rows = await session.get_security_quotes([(1, "600000"), (0, "000001")])
await session.close()
```

`raw` 使用协议原生 `market:int, code:str`，不做符号解析；80 只/请求的协议硬上限由调用方自理。

### 3.2 Arrow / parquet 导出

```python
await td.to_arrow(bars)                 # 需要 df 后端时才返回内存表
await td.to_parquet(bars, "bars.parquet")  # Rust 写出，无需 pyarrow
```

parquet 列带 `tdx.schema.version`（当前 `1.0.0`）与 `tdx.fields`（字段字典）metadata。
字段语义变更必须 bump schema 版本，详见
[字段字典与对账](internals/fields-reconcile.md)。

### 3.3 机器可读字段字典

```python
from pytdxdata._native import field_dictionary
fields = field_dictionary()  # 142 字段 + 11 条约定，含单位/标度/可核对性
```

## 四、唯一语义变化

`get_market_stat()` 的 6 个计数字段在 0.7.x 误乘了 10：

| 字段 | 0.7.x | 1.0.0 |
|---|---|---|
| `up_count` / `down_count` / `total_count` / `flat_count` / `limit_up_count` / `limit_down_count` | `协议原值 × 10` | **协议原值** |

依据：880005「涨跌家数」的 `price/open/low/high` 与 880006「停板家数」的 `price/open`
本身就是家数。ftshare 盘后快照独立验证：协议原值 5382 / 181 / 5581 / 426 与
外部源上涨/下跌/总数/涨停完全一致。

`flat_count` 仍可能与第三方差几家：通达信恒等式是
`总数 = 上涨 + 下跌 + 平盘 + 当日无成交`，我方 `low` 是平盘，
部分外部源把「当日无成交」并入 flat。这是口径差异，不是 bug。

**如果你的代码依赖旧值**，显式乘以 10 即可恢复，但不建议——旧值是错的。

## 五、源码构建

官方 wheel 不需要本机 Rust。源码安装需要 Rust stable + 对应平台 C 工具链
（Windows 为 MSVC）：

```bash
uv sync --locked
uv tool run maturin develop --release
```

或直接从源码出 wheel：

```bash
uv tool run maturin build --release
```

## 六、回退

0.7.x 线已冻结，只修 bug、不加特性，见 [版本支持策略](support-policy.md)。
需要回退时：

```bash
pip install pytdxdata==0.7.4
```

回退前注意：1.0 生成的 parquet 带新 schema metadata，0.7.x 不读 parquet，
但如果你把 metadata 透传给别的系统，需要自行处理版本差异。
