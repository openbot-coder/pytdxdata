# 基础协议层 `pytdxdata.raw`

1.0 新增的第二入口：**41 个 Cmd 1:1 直通**，无缓存、无重试、无聚合、无标的代码解析。
排障「服务器到底回了什么」、或需要逐笔/板块/文件下载这类低层能力时用它。

```python
import pytdxdata.raw as raw
from pytdxdata import KlinePeriod

async with await raw.TdxSession.connect() as s:
    # 协议原生参数：market:int（1=沪 2=深），code:str（6 位）
    bars = await s.get_security_bars(1, "600000", KlinePeriod.DAY, 0, 100)

    # 通用入口：任意 Cmd 实例，自动按类型选通道（也可显式 channel="std"|"mac"|"ex"）
    from pytdxdata.protocol.commands.quotes import GetSecurityQuotesCmd
    quotes = await s.execute(GetSecurityQuotesCmd([(1, "600000")]))
```

## 与 `TdxData` 的边界

| | `TdxData`（聚合层） | `TdxSession`（基础层） |
|---|---|---|
| 标的写法 | `sz000001` 字符串 | `(market: int, code: str)` |
| 缓存 | 双层 TTL + 磁盘 | **无** |
| 失败处理 | 换连接 / 熔断 / 重试 | **原样抛** |
| 分页 / 切片 | 自动 | **调用方自理**（协议单次上限 80） |
| 价格小数位 | 权威表 + 静态兜底 | 命令类自己解析的原值 |
| 返回 | `list[dataclass]` / DataFrame / Arrow | 命令类 `parse_response()` 原值 |

⚠️ `raw` 不做任何容错：`connect()` 任一条握手失败即抛；`execute()` 失败不重试。
这是刻意的 —— 让协议层的问题直接暴露，不被上层的重试掩盖。

## 41 个直通方法

完整清单与签名从命令注册表生成：`pytdxdata.raw.COMMANDS`（`method → CommandSpec`）。
通道映射来自 M1 黄金样本 `tests/golden/manifest.json`，含 0x25xx 走 EX 通道的实测结论。

| 通道 | 方法数 | 代表方法 |
|---|---|---|
| std | 14 | `get_security_bars` / `get_security_quotes` / `get_security_list` |
| mac | 14 | `mac_kline` / `mac_board_list` / `mac_unusual` |
| ex | 13 | `get_ex_instrument_bars` / `ex_setup` / `mac_goods_list` |

名单会随命令扩展更新，以 `COMMANDS` 注册表为准（单测断言 41 项全覆盖）。
