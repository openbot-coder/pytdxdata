# 全接口逐字段核对清单（pytdxdata 1.0）
> 本清单是**待执行核对项**，不是「已通过」报告。状态列只说明该字段**可用哪种手段核**，不代表已经核过。当前真实进度：45 个黄金样本 / 41 Cmd 离线回放全绿；外部对账 0 未解释差异但 2 项 `unverifiable`（两个外部源本机未安装）。
生成方式：`python scripts/build_field_checklist.py`。机器可读版本：`reports/field-checklist.csv`；可筛选版本：`reports/field-checklist.html`。
清单规模：raw 41 Cmd + TdxData 70 个公开方法，共 **934** 个逐字段核对项；字段字典 142 字段 / 11 条约定；黄金样本 45 个。

## 一、核对方法与判据
| 代号 | 方法 | 说明 |
|---|---|---|
| `G` | 黄金样本离线回放 | 黄金样本离线回放：请求帧逐字节 + 响应逐字段，Python/Rust 双实现 |
| `X` | 外部源逐字段比对 | 外部源逐字段比对：pywestockdata / yfinance 同标的同口径 |
| `I` | 内部自洽恒等式 | 内部自洽恒等式：不依赖外部源（比值、Σ、单调性、枚举范围） |
| `M` | 人工抽检 | 人工抽检：交易所/券商终端、公告、文件内容抽样 |
| `N` | 不可核对 | 不可核对：没有外部对应字段，也没有黄金样本/自洽式（诚实标注） |

数值默认容差 **0.5%**（`scripts/reconcile.py::TOLERANCE`）；复权/报告期口径差 **2%**；量纲验收用比值 1.0（股票 Σ分时/日线=0.01、可转债=1.0、港股主板 amount/(close×vol)=100）。退出码：0=无未解释差异、2=有差异、1=运行错误。

## 二、市场 × 品种覆盖矩阵（18 格）
| 市场·品种 | 可用接口 | EX 市场号 | 黄金样本 | 外部源强度 | 状态 |
|---|---|---|---|---|---|
| A股·股票 | get_universe/get_quotes/get_snapshot/get_auction/get_capital_flow/get_bars/get_indicators/get_ticks/get_minutes/get_xdxr/get_finance/get_price_limits/get_f10/get_market_stat/get_boards* | — | mac_auction, mac_belong, mac_board_list, mac_board_members, mac_capital_flow, mac_kline, mac_kline_min, mac_kline_offset, mac_symbol_info, mac_symbol_quotes, mac_tick_hist, mac_tickchart, mac_unusual, std_count, std_f10_category, std_f10_content, std_finance, std_kline_minute, std_kline_stock, std_list, std_minute, std_quotes, std_tick_hist, std_tick_today, std_xdxr | 强（日线 OHLCV/财务 + 盘后报价快照） | 已可离线回放；外部逐字段按上表强度执行 |
| A股·基金 | get_universe/get_quotes/get_bars/get_ticks/get_minutes/get_price_limits(→None) | — | std_quotes, std_quotes_sz399 | 中（日线可核，vol 单位换算待实测） | 已可离线回放；外部逐字段按上表强度执行 |
| A股·可转债 | get_universe/get_quotes/get_bars/get_ticks/get_minutes/get_xdxr/get_price_limits(待验证) | — | std_quotes | 中（日线可核，vol×10 口径需转换） | 已可离线回放；外部逐字段按上表强度执行 |
| A股·指数 | get_quotes/get_bars/get_ticks/get_minutes/get_index_members/get_index_trade_stats | — | mac_symbol_quotes, std_kline_index, std_quotes, std_quotes_sz399 | 弱（yfinance 指数代码需显式映射；成分汇总可自洽） | 已可离线回放；外部逐字段按上表强度执行 |
| A股·期货 | get_universe/get_quotes/get_bars(+settle/position)/get_ticks?/get_minutes?/get_goods_* | 4/5/6/28/29/30/42/47/60/65/66 | mac_goods | 无（外部源无持仓/结算） | 仅商品列表(mac_goods)有样本；K线/报价/逐笔待补 |
| A股·期权 | get_universe/get_quotes(五档)/get_bars(+settle/position)/get_goods_* | 7/8/9/67 | — | 无（外部源无持仓/结算） | 协议支持（ExMarket 7/8/9/67）但无黄金样本 → 待补 |
| 港股·股票 | get_universe/get_quotes/get_bars/get_ticks(0x23FC)/get_minutes | 31/48/71/98 | ex_bars_hk, ex_bars_min_hk, ex_instruments, ex_quote_hk, ex_tick_hist, ex_tick_today, ex_tickchart, mac_chart_sampling | 强（日线 OHLCV，yfinance .HK） | 已可离线回放；外部逐字段按上表强度执行 |
| 港股·基金 | get_universe/get_quotes/get_bars(49)/get_ticks? | 49 | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 49）但无黄金样本 → 待补 |
| 港股·可转债 | 未验证：ExMarket 无港股可转债专门市场号 | — | — | 无（外部源无对应品种/字段） | 未覆盖 |
| 港股·指数 | get_quotes/get_bars(27, amount 保守为 0) | 27 | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 27）但无黄金样本 → 待补 |
| 港股·期货 | get_universe/get_quotes/get_bars(+settle/position)/get_goods_* | 23/25 | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 23/25）但无黄金样本 → 待补 |
| 港股·期权 | get_universe/get_quotes(完整五档)/get_bars(+settle/position) | 24/26 | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 24/26）但无黄金样本 → 待补 |
| 美股·股票 | get_universe/get_quotes/get_bars(跨日归一化)/get_ticks?/get_minutes(21:30→27:59) | 74 | — | 强（日线 OHLCV，yfinance ticker） | 协议支持（ExMarket 74）但无黄金样本 → 待补 |
| 美股·基金 | get_universe/get_quotes/get_bars(市场号待确认) | 33/74（ETF 归属待确认） | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 33/74（ETF 归属待确认））但无黄金样本 → 待补 |
| 美股·可转债 | 未验证：ExMarket 无美股可转债专门市场号 | — | — | 无（外部源无对应品种/字段） | 未覆盖 |
| 美股·指数 | get_quotes/get_bars(12/62 待确认) | 12/62（待确认） | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 12/62（待确认））但无黄金样本 → 待补 |
| 美股·期货 | get_universe/get_quotes/get_bars(16/17/18)/get_goods_* | 16/17/18 | — | 无（外部源无对应品种/字段） | 协议支持（ExMarket 16/17/18）但无黄金样本 → 待补 |
| 美股·期权 | 未验证：ExMarket 无明确美股期权市场号 | — | — | 无（外部源无对应品种/字段） | 未覆盖 |

## 三、执行前必须先处理的阻塞项
| 级别 | 问题 | 证据 | 处理建议 |
|---|---|---|---|
| P0 | reconcile.py 外部源适配器与 pywestockdata 实际 API 不匹配 | `_theirs_pywestsock()` 找 `get_daily` / `get_history`，而 pywestockdata 0.2.1 只导出 `fetch_kline`（async，返回 `\[date, open, close, high, low, volume\]`）、`fetch_quotes_batch`、`fetch_profile` 等。即使安装依赖，也会返回 `{}` → `unverifiable`，不会产出真实双侧对比。 | 改适配器：`asyncio.run(fetch_kline(...))` + 索引映射 + 单位换算；A股 amount 来自 quote（万元→元）。 |
| P0 | 两个外部源本机均未安装 | `reports/reconcile-sample.json`：pywestockdata=false、yfinance=false，2 项 `unverifiable`，0 未解释差异不等于“已核过”。 | 在独立环境 `uv pip install pywestockdata yfinance` 后重跑每日 job；不进 PR CI。 |
| P1 | 字典 `trade` 语义与 EX K线冲突 | dictionary.json 定义 `trade`=「逐笔成交价」；但 `GetExInstrumentBarsCmd` 用 `trade` 装成交量，API 层映射成 `SecurityBar.vol`。 | 拆成 `trade_price` / `bar_volume`，或在字典里按命令标注 context。 |
| P1 | 字典价格/金额单位写死 CNY，未覆盖 EX 港美股 | `price`/`open`/`high`/`low`/`close`/`amount` 的 unit 均为 CNY；实际港股 HKD、美股 USD。 | unit 改为 `CNY\|HKD\|USD`，并按 market 写换算规则。 |
| P1 | `gudong_renshu` 的 verifiable_by 不成立 | 字典写 pywestockdata 可核；实际 `fetch_shareholder()` 只返回十大股东，没有股东总数。 | 改为 `\[\]`，或补公告/其它数据源。 |
| P1 | `fenhong` 每10股 / 每股口径不统一 | 字典写「分红(每10股)」，`XdxrRecord.fenhong` 注释写「每股分红」。 | 锁定一个口径并在两边同步（含 pywestockdata `bonus_per_share` 换算）。 |
| P2 | 黄金样本未覆盖美股 / 港股基金 / 指数 / 期货K线 / 全部期权 | 45 样本中 EX 只有港股主板（market=31）+ 期货商品列表（market=30）；美股 74、期权 7/8/9/24/26、港股基金 49、指数 27/62 都没有样本。 | 按覆盖矩阵逐格补录 `.bin/.req/.expected.json`，纳入 91 项 golden replay。 |
| P2 | 外部源无五档/逐笔/板块/持仓/结算/server_time | pywestockdata 港美股盘口为 None；yfinance 无逐笔/持仓/结算/板块。 | 这些字段只能用 G+I+M，报告里保持 `unverifiable`，不要伪造数值。 |
| P2 | 同名字段 `fields` 语义碰撞 | 字典把 `fields` 定义为报价的「协议原始字段位」；`FinancialRecord.fields` 是历史财报原始 float 列表。 | 按接口给字段加 context，或拆成 `quote_fields` / `finance_fields`。 |

## 四、字段值两侧对照总表（字典全字段）
「我方」= pytdxdata；「对方」= pywestockdata / yfinance。**单位与口径必须先对齐再比值**。
| 字段 | 我方单位/标度 | 对方字段(pywestockdata) | 对方字段(yfinance) | 换算 | 核对方法 | 判据/容差 | 备注 |
|---|---|---|---|---|---|---|---|
| price | CNY / decimal_point | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | G+X+I | 同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close | 盘后快照才可比；盘中 yfinance 延迟 15 分钟 |
| pre_close | CNY / decimal_point | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | G+X+I | 同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close | 盘后快照才可比；盘中 yfinance 延迟 15 分钟 |
| open | CNY / decimal_point | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | G+X+I | 同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close | 盘后快照才可比；盘中 yfinance 延迟 15 分钟 |
| high | CNY / decimal_point | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | G+X+I | 同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close | 盘后快照才可比；盘中 yfinance 延迟 15 分钟 |
| low | CNY / decimal_point | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | G+X+I | 同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close | 盘后快照才可比；盘中 yfinance 延迟 15 分钟 |
| close | CNY / decimal_point | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | G+X+I | 同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close | 盘后快照才可比；盘中 yfinance 延迟 15 分钟 |
| settle | CNY / decimal_point | — | — | — | G+I+M | 枚举/范围 + 恒等式；settle 仅 EX 期货/期权日线 | 仅 EX 期货/期权日线有值；外部源无对应 |
| avg_price | CNY / decimal_point | — | — | — | G+I+M | 枚举/范围 + 恒等式；settle 仅 EX 期货/期权日线 | 分时均价，与逐笔 VWAP 自洽 |
| avg | CNY / decimal_point | — | — | — | G+I+M | 枚举/范围 + 恒等式；settle 仅 EX 期货/期权日线 | EX 记录均价 |
| fenshu | raw / 1 | — | — | — | G+I | 分数/评级字段范围 |  |
| limit_up | CNY / decimal_point | — | — | — | G+I+M | 枚举/范围 + 恒等式；settle 仅 EX 期货/期权日线 | 本地计算，按 decimal_point 还原 |
| limit_down | CNY / decimal_point | — | — | — | G+I+M | 枚举/范围 + 恒等式；settle 仅 EX 期货/期权日线 | 本地计算，按 decimal_point 还原 |
| vol | share\|lot\|CNY100 / depends | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | G+X+I | Σ分时vol / 日线vol：股票=0.01、转债=1.0；EX 港股 amount/(close×vol)≈100 | 跨品种单位不同是本字段最大陷阱 |
| amount | CNY / 1 | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | G+X+I | amount/vol≈均价（按品种换算）；指数成分汇总 vs 快照 amount（沪 1.0000，深399 例外） |  |
| position | lot / 1 | — | — | — | G+I | 范围/非空/与黄金样本一致 |  |
| cur_vol | lot / 1 | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | G+I+M | 枚举范围 + 与总量自洽 |  |
| s_vol | lot / 1 | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | G+I+M | 枚举范围 + 与总量自洽 |  |
| b_vol | lot / 1 | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | G+I+M | 枚举范围 + 与总量自洽 |  |
| open_amount | CNY / 1 | — | — | 元（开盘金额） | G+I | 与其它金额字段同量级 + 黄金样本回放 |  |
| bid | CNY\|lot / decimal_point | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | G+I+M | 价递增/递减 + 量非负 + 拍卖时点人工抽检 | 第三方港美股盘口为 None，不可核 |
| ask | CNY\|lot / decimal_point | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | G+I+M | 价递增/递减 + 量非负 + 拍卖时点人工抽检 | 第三方港美股盘口为 None，不可核 |
| bid1_price | CNY / decimal_point | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | G+I+M | 价递增/递减 + 量非负 + 拍卖时点人工抽检 | 第三方港美股盘口为 None，不可核 |
| ask1_price | CNY / decimal_point | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | G+I+M | 价递增/递减 + 量非负 + 拍卖时点人工抽检 | 第三方港美股盘口为 None，不可核 |
| trade | CNY / decimal_point | — | — | EX K线中是 成交量（API 层映射为 vol），不是逐笔成交价 | G+I | EX 日线 trade/(close×100) 与 amount 自洽（港股主板） | ⚠️ 字典把 trade 定义为「逐笔成交价」，与 EX K线用途冲突，需拆字段 |
| trade_count | count\|price / depends | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | G+I+M | has_order_count() 分流；Σ逐笔笔数 vs 指数成分汇总 | 第三方没有笔数字段 |
| trade_count_available | bool / 1 | — | — | — | G+I | 布尔语义：False=协议无此字段 ≠ 0 笔 |  |
| bs_flag | enum / 1 | — | — | — | G+I+M | 枚举 0/1/2/5/8；指数不成立；竞价委托被 get_ticks 过滤 |  |
| server_time | HH:MM:SS.ff / decimal | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | G+I+M | 格式断言 + 与本地时钟差 10.5~10.9s（仅参考，不作硬判据） | 协议私有字段，第三方无法逐值核对 |
| trading_date | YYYYMMDD / 1 | — | — | 美股一交易日跨两北京自然日，凌晨段归属前一美东交易日 | I+M | 同 trading_date 内分钟线单调；合成日线 OHLC 与日线接口一致 | 外部源按美东自然日，需显式映射 |
| date | YYYYMMDD / 1 | fetch_kline()\[0\] | history().index | YYYYMMDD | G+X+I | 日期相等；历史日需对齐交易日 |  |
| day_offset | day / 1 | — | — | 相对 date 的自然日偏移；美股凌晨段 +1 | G+I | hour<24 断言 + datetime 单调 |  |
| year | calendar / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| month | calendar / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| day | calendar / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| hour | clock / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| minute | clock / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| minutes | minute / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| time | HH:MM:SS / 1 | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | G+X+I | 范围断言 + 单调递增；跨日 bar 用 trading_date |  |
| market | enum / 1 | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | G+I | 枚举范围 + 与 symbol 前缀一致 |  |
| code | string / 1 | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | G+I | 与 symbol 往返一致 |  |
| symbol | string / 1 | _normalize_code(code) | ticker | 规范化串 | G+I | parse_symbol(format_symbol(m,c)) 往返 |  |
| name | string / 1 | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | G+X | 字符串精确（中文注意全半角） |  |
| decimal_point | digit / 1 | — | — | 权威表优先 + 静态前缀兜底 | G+I | pre_close ÷ 上一交易日 close = 1.0；小数位∈{2,3,4} | 量纲验收的核心字段 |
| volunit | share / 1 | — | — | 每手股数 | G+I | 与 amount/(close×vol) 的 100/10 倍关系一致 |  |
| trading_status | bitmask / 1 | — | — | — | G+I | bitmask 范围 |  |
| rise_speed | percent / 1 | — | — | % | G+I+M | 与 (price/pre_close-1) 同号 |  |
| turnover | percent / 1 | fetch_quotes_batch()\['turnover_rate'\]；fetch_profile()\['turnover_rate'\] | — | % | G+X+I | 比值≈1（tol 2%） |  |
| fields | map / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x0 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x1 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x2 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x3 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x4 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x5 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x6 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| 0x7 | raw / 1 | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | G+I | 位图存在性 + 与属性字段一致；逐字节回放 |  |
| liutong_guben | 10k_share / 10000 | fetch_profile()\['float_shares'/'total_shares'\]（股） | info\['sharesOutstanding'\] | 协议 SCALE=10000 → 万股；外部股数 ÷10000 | G+X+I | 比值≈1（tol 2%）；报告期需对齐 |  |
| zong_guben | 10k_share / 10000 | fetch_profile()\['float_shares'/'total_shares'\]（股） | info\['sharesOutstanding'\] | 协议 SCALE=10000 → 万股；外部股数 ÷10000 | G+X+I | 比值≈1（tol 2%）；报告期需对齐 |  |
| guojia_gu | 10k_share / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| faqiren_faren_gu | 10k_share / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| faren_gu | 10k_share / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| b_gu | 10k_share / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| h_gu | 10k_share / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| zhigong_gu | 10k_share / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| province | enum / 1 | — | — | — | G+I | 省份编码范围 |  |
| industry | enum / 1 | — | — | 通达信行业编码 | G+I+M | get_industry_map() 映射存在性 |  |
| updated_date | YYYYMMDD / 1 | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | G+M | 范围 + 与公告抽检 |  |
| ipo_date | YYYYMMDD / 1 | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | G+M | 范围 + 与公告抽检 |  |
| gudong_renshu | person / 1 | —（fetch_shareholder 只给十大股东，无股东总数） | — | 人 | G+M | 需补外部源；公告抽检 | ⚠️ 字典 verifiable_by 写 pywestockdata，实际没有对应字段，需修正 |
| zong_zichan | 10k_CNY / 10000 | fetch_finance()\[balance\]\[0\]\['TOTAL_ASSETS'\] | financials/balance_sheet/cashflow\['Total Assets'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | G+X+I | 比值≈1（tol 2%）；币种/报告期必须一致 |  |
| liudong_zichan | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| guding_zichan | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| wuxing_zichan | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| liudong_fuzhai | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| changqi_fuzhai | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| ziben_gongjijin | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| jing_zichan | 10k_CNY / 10000 | fetch_finance()\[balance\]\[0\]\['TOTAL_EQUITY'\] | financials/balance_sheet/cashflow\['Total Equity'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | G+X+I | 比值≈1（tol 2%）；币种/报告期必须一致 |  |
| zhuying_shouru | 10k_CNY / 10000 | fetch_finance()\[income\]\[0\]\['TOTAL_OPERATE_INCOME'\] | financials/balance_sheet/cashflow\['Total Revenue'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | G+X+I | 比值≈1（tol 2%）；币种/报告期必须一致 |  |
| zhuying_lirun | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| yingshou_zhangkuan | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| yingye_lirun | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| touzi_shouyu | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| jingying_xianjinliu | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| zong_xianjinliu | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| cunhuo | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| lirun_zonghe | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| shuihou_lirun | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| jing_lirun | 10k_CNY / 10000 | fetch_finance()\[income\]\[0\]\['NETPROFIT'\] | financials/balance_sheet/cashflow\['Net Income'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | G+X+I | 比值≈1（tol 2%）；币种/报告期必须一致 |  |
| weifen_lirun | 10k_CNY / 10000 | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | G+X+I | 比值≈1（tol 2%）+ 报告期对齐 | 外部字段名需逐项锁定，未锁定前按 X-待映射 |
| meigujing_zichan | CNY / 1 | fetch_profile()\['price'\] / \['pb_ratio'\] | info\['bookValue'\] | 元/股 | G+X+I | 比值≈1（tol 2%） |  |
| reserve2 | raw / 1 | — | — | — | G | 保留字段，仅记录原值 |  |
| board_code | int / 1 | fetch_board_list()（板块代码口径不同） | — | API _convert_board_code 转协议码 | G+I+M | 与板块清单往返 |  |
| board_name | string / 1 | fetch_board_list()\['name'\] | — | GBK | G+X | 字符串精确 |  |
| category | enum / 1 | — | — | — | G+I | 按命令解释（K线周期/F10目录/板块类型） |  |
| kind | enum / 1 | — | — | — | G+I | 分类描述，枚举范围 |  |
| type | enum / 1 | — | — | — | G+I+M | 异动类型/方向枚举 |  |
| desc | string / 1 | — | — | — | G+M | 文本非空 + 人工抽检 |  |
| value | depends / 1 | — | — | — | G+I+M | 数值语义随 type |  |
| direction | enum / 1 | — | — | — | G+I+M | EX 逐笔方向枚举 |  |
| filename | string / 1 | — | — | — | G+I | 字符串精确 |  |
| md5 | hex / 1 | — | — | hex；block_meta 不 rstrip、FileMeta 才 rstrip | G+M | 与本地文件 MD5 一致 |  |
| size | byte / 1 | — | — | — | G+I | 范围 + 分块拼接长度自洽 |  |
| length | byte / 1 | — | — | — | G+I | 范围 + 分块拼接长度自洽 |  |
| offset | byte / 1 | — | — | — | G+I | 范围 + 分块拼接长度自洽 |  |
| start | index / 1 | — | — | — | G+I | 范围 + 分块拼接长度自洽 |  |
| __bytes__ | hex / 1 | — | — | 二进制载荷 hex | G | SHA/MD5 与样本一致 |  |
| fenhong | CNY / 1 | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | G+M | 与分红公告逐条核对；category 分流 | ⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一 |
| peigu | share / 1 | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | G+M | 与分红公告逐条核对；category 分流 | ⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一 |
| peigujia | CNY / 1 | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | G+M | 与分红公告逐条核对；category 分流 | ⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一 |
| songzhuangu | share / 1 | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | G+M | 与分红公告逐条核对；category 分流 | ⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一 |
| suogu | share / 1 | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | G+M | 与分红公告逐条核对；category 分流 | ⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一 |
| xingquanjia | CNY / 1 | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | G+M | 与分红公告逐条核对；category 分流 | ⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一 |
| qian_zongguben | 10k_share / 10000 | — | — | 万股（SCALE=10000） | G+M | 与 Xdxr category 2~10 自洽 + 公告抽检 |  |
| hou_zongguben | 10k_share / 10000 | — | — | 万股（SCALE=10000） | G+M | 与 Xdxr category 2~10 自洽 + 公告抽检 |  |
| panqian_liutong | 10k_share / 10000 | — | — | 万股（SCALE=10000） | G+M | 与 Xdxr category 2~10 自洽 + 公告抽检 |  |
| panhou_liutong | 10k_share / 10000 | — | — | 万股（SCALE=10000） | G+M | 与 Xdxr category 2~10 自洽 + 公告抽检 |  |
| activity | enum / 1 | — | — | — | G+I | 除权事件类型枚举 |  |
| last_trade_date | YYYYMMDD / 1 | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | G+M | 范围 + 与公告抽检 |  |
| sessions | count / 1 | — | — | — | G+I | (start,end) 分钟对，范围 0..1439 |  |
| short_name | string / 1 | — | — | — | G+I | GBK 解码 + 非空 |  |
| flag | bitmask / 1 | — | — | — | G+I | bitmask 范围 |  |
| momentum | raw / 1 | — | — | — | G+I | 动量值范围 + 分时序列平滑性 |  |
| big5 | raw / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| mid5 | raw / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| small5 | raw / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| buy5 | raw / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| sell5 | raw / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| main_buy | CNY / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| main_sell | CNY / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| retail_buy | CNY / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| retail_sell | CNY / 1 | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | G+I+M | 分类求和自洽 + 人工抽检；口径不同不强行比值 | 第三方资金流分类口径不同，只能定性交叉 |
| zengcang | lot / 1 | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | G+I+M | 枚举范围 + 与总量自洽 |  |
| matched | count / 1 | — | — | 竞价撮合量/未匹配量 | G+I+M | matched+unmatched 与快照自洽 |  |
| unmatched | count / 1 | — | — | 竞价撮合量/未匹配量 | G+I+M | matched+unmatched 与快照自洽 |  |
| xianliang | raw / 1 | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | G+I+M | 枚举范围 + 与总量自洽 |  |
| zongliang | raw / 1 | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | G+I+M | 枚举范围 + 与总量自洽 |  |
| symbol_code | string / 1 | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | G+M | 与外部领涨股名称/价格人工抽检 |  |
| symbol_market | enum / 1 | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | G+M | 与外部领涨股名称/价格人工抽检 |  |
| symbol_name | string / 1 | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | G+M | 与外部领涨股名称/价格人工抽检 |  |
| symbol_price | CNY / decimal_point | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | G+M | 与外部领涨股名称/价格人工抽检 |  |
| symbol_pre_close | CNY / decimal_point | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | G+M | 与外部领涨股名称/价格人工抽检 |  |
| symbol_rise_speed | percent / 1 | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | G+M | 与外部领涨股名称/价格人工抽检 |  |

## 五、逐接口逐字段清单
每个接口的**输入参数**对所有字段一致，故在每个字段行重复列出，便于单独筛选。

### RAW 直通层（41 Cmd）

#### `raw.ex_setup()` — () → ExSetupCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <bool> | — | G+I | — | — | — | ex_setup | 可离线回放 |

#### `raw.get_block_info()` — (filename: str, start: int = 0, length: int = 0) → GetBlockInfoCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | std_block_data | 可离线回放 |

#### `raw.get_block_info_meta()` — (filename: str) → GetBlockInfoMetaCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| filename | — | G+I | — | — | — | std_block_meta | 可离线回放 |
| md5 | — | G+M | — | — | hex；block_meta 不 rstrip、FileMeta 才 rstrip | std_block_meta | 可离线回放 |
| size | — | G+I | — | — | — | std_block_meta | 可离线回放 |

#### `raw.get_company_info_category()` — (market: Market, code: str) → GetCompanyInfoCategoryCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| filename | — | G+I | — | — | — | std_f10_category | 可离线回放 |
| length | — | G+I | — | — | — | std_f10_category | 可离线回放 |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_f10_category | 可离线回放；需外部源(当前未装) |
| start | — | G+I | — | — | — | std_f10_category | 可离线回放 |

#### `raw.get_company_info_content()` — (market: Market, code: str, filename: str, offset: int = 0, length: int = 65535) → GetCompanyInfoContentCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| value | — | G+I+M | — | — | — | std_f10_content | 可离线回放 |

#### `raw.get_ex_history_transaction_data()` — (ymd: int, market: int, code: str, start: int = 0, count: int = 1800) → GetExHistoryTransactionDataCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| direction | — | G+I+M | — | — | — | ex_tick_hist | 可离线回放 |
| minutes | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tick_hist | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tick_hist | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tick_hist | 可离线回放；需外部源(当前未装) |
| zengcang | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_tick_hist | 可离线回放；需外部源(当前未装) |

#### `raw.get_ex_instrument_bars()` — (market: int, code: str, category: int = 0, start: int = 0, count: int = 700) → GetExInstrumentBarsCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |
| position | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk | 可离线回放 |
| settle | — | G+I+M | — | — | — | ex_bars_hk, ex_bars_min_hk | 可离线回放 |
| trade | — | G+I | — | — | EX K线中是 成交量（API 层映射为 vol），不是逐笔成交价 | ex_bars_hk, ex_bars_min_hk | 可离线回放 |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk | 可离线回放；需外部源(当前未装) |

#### `raw.get_ex_instrument_count()` — () → GetExInstrumentCountCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <标量> | — | G+I | — | — | — | ex_instrument_count | 可离线回放 |

#### `raw.get_ex_instrument_info()` — (market: int, start: int = 0, count: int = 100) → GetExInstrumentInfoCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| category | — | G+I | — | — | — | ex_instruments | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_instruments | 可离线回放；需外部源(当前未装) |
| desc | — | G+M | — | — | — | ex_instruments | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_instruments | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_instruments | 可离线回放；需外部源(当前未装) |

#### `raw.get_ex_instrument_quote()` — (market: int, code: str) → GetExInstrumentQuoteCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| xianliang | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk | 可离线回放；需外部源(当前未装) |
| zongliang | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk | 可离线回放；需外部源(当前未装) |

#### `raw.get_ex_transaction_data()` — (market: int, code: str, start: int = 0, count: int = 1800) → GetExTransactionDataCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| direction | — | G+I+M | — | — | — | ex_tick_today | 可离线回放 |
| minutes | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tick_today | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tick_today | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tick_today | 可离线回放；需外部源(当前未装) |
| zengcang | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_tick_today | 可离线回放；需外部源(当前未装) |

#### `raw.get_finance_info()` — (market: int, code: str) → GetFinanceInfoCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| b_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| changqi_fuzhai | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_finance | 可离线回放；需外部源(当前未装) |
| cunhuo | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| faqiren_faren_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| faren_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| guding_zichan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| gudong_renshu | — | G+M+X | —（fetch_shareholder 只给十大股东，无股东总数） | — | 人 | std_finance | 可离线回放；需外部源(当前未装) |
| guojia_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| h_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| industry | — | G+I+M | — | — | 通达信行业编码 | std_finance | 可离线回放 |
| ipo_date | — | G+M+X | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | std_finance | 可离线回放；需外部源(当前未装) |
| jing_lirun | — | G+X+I | fetch_finance()\[income\]\[0\]\['NETPROFIT'\] | financials/balance_sheet/cashflow\['Net Income'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| jing_zichan | — | G+X+I | fetch_finance()\[balance\]\[0\]\['TOTAL_EQUITY'\] | financials/balance_sheet/cashflow\['Total Equity'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| jingying_xianjinliu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| lirun_zonghe | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| liudong_fuzhai | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| liudong_zichan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| liutong_guben | — | G+X+I | fetch_profile()\['float_shares'/'total_shares'\]（股） | info\['sharesOutstanding'\] | 协议 SCALE=10000 → 万股；外部股数 ÷10000 | std_finance | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_finance | 可离线回放；需外部源(当前未装) |
| meigujing_zichan | — | G+X+I | fetch_profile()\['price'\] / \['pb_ratio'\] | info\['bookValue'\] | 元/股 | std_finance | 可离线回放；需外部源(当前未装) |
| province | — | G+I | — | — | — | std_finance | 可离线回放 |
| reserve2 | — | G | — | — | — | std_finance | 可离线回放 |
| shuihou_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_finance | 可离线回放；需外部源(当前未装) |
| touzi_shouyu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| updated_date | — | G+M+X | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | std_finance | 可离线回放；需外部源(当前未装) |
| weifen_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| wuxing_zichan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| yingshou_zhangkuan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| yingye_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zhigong_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zhuying_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zhuying_shouru | — | G+X+I | fetch_finance()\[income\]\[0\]\['TOTAL_OPERATE_INCOME'\] | financials/balance_sheet/cashflow\['Total Revenue'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| ziben_gongjijin | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zong_guben | — | G+X+I | fetch_profile()\['float_shares'/'total_shares'\]（股） | info\['sharesOutstanding'\] | 协议 SCALE=10000 → 万股；外部股数 ÷10000 | std_finance | 可离线回放；需外部源(当前未装) |
| zong_xianjinliu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zong_zichan | — | G+X+I | fetch_finance()\[balance\]\[0\]\['TOTAL_ASSETS'\] | financials/balance_sheet/cashflow\['Total Assets'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |

#### `raw.get_history_minute_time_data()` — (market: int, code: str, date: int) → GetHistoryMinuteTimeDataCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| avg_price | — | G+I+M | — | — | — | std_minute | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_minute | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | std_minute | 可离线回放；需外部源(当前未装) |
| day_offset | — | G+I | — | — | 相对 date 的自然日偏移；美股凌晨段 +1 | std_minute | 可离线回放 |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | std_minute | 可离线回放 |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_minute | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_minute | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_minute | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_minute | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_minute | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | std_minute | 可离线回放；需外部源(当前未装) |

#### `raw.get_history_transaction_data()` — (market: int, code: str, date: int, start: int, count: int = 800) → GetHistoryTransactionDataCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| bs_flag | — | G+I+M | — | — | — | std_tick_hist | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_tick_hist | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | std_tick_hist | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_tick_hist | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_tick_hist | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_tick_hist | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_tick_hist | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | std_tick_hist | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | std_tick_hist | 可离线回放 |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | std_tick_hist | 可离线回放；需外部源(当前未装) |

#### `raw.get_index_bars()` — () → GetIndexBarsCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | std_kline_index | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_index | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_kline_index | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_index | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_index | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_index | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_index | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_kline_index | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_index | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_index | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_index | 可离线回放；需外部源(当前未装) |
| position | — | G+I | — | — | — | std_kline_index | 可离线回放 |
| settle | — | G+I+M | — | — | — | std_kline_index | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_kline_index | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | std_kline_index | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_index | 可离线回放；需外部源(当前未装) |

#### `raw.get_markets()` — () → GetMarketsCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| category | — | G+I | — | — | — | ex_markets | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_markets | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_markets | 可离线回放；需外部源(当前未装) |
| short_name | — | G+I | — | — | — | ex_markets | 可离线回放 |

#### `raw.get_report_file()` — (filename: str, start: int = 0, length: int = 30000) → GetReportFileCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | std_report_file | 可离线回放 |

#### `raw.get_security_bars()` — (market: int, code: str, category: KlinePeriod, start: int, count: int = 800) → GetSecurityBarsCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| position | — | G+I | — | — | — | std_kline_stock, std_kline_minute | 可离线回放 |
| settle | — | G+I+M | — | — | — | std_kline_stock, std_kline_minute | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_kline_stock, std_kline_minute | 可离线回放；需外部源(当前未装) |

#### `raw.get_security_count()` — (market: int) → GetSecurityCountCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <标量> | — | G+I | — | — | — | std_count | 可离线回放 |

#### `raw.get_security_list()` — (market: int, start: int) → GetSecurityListCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_list | 可离线回放；需外部源(当前未装) |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | std_list | 可离线回放 |
| kind | — | G+I | — | — | — | std_list | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_list | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_list | 可离线回放；需外部源(当前未装) |
| volunit | — | G+I | — | — | 每手股数 | std_list | 可离线回放 |

#### `raw.get_security_quotes()` — (stocks: list[tuple[int, str]]) → GetSecurityQuotesCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | std_quotes, std_quotes_sz399 | 可离线回放 |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | std_quotes, std_quotes_sz399 | 可离线回放 |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| limit_down | — | G+I+M | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| open_amount | — | G+I | — | — | 元（开盘金额） | std_quotes, std_quotes_sz399 | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | std_quotes, std_quotes_sz399 | 可离线回放 |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |

#### `raw.get_transaction_data()` — (market: int, code: str, start: int, count: int = 800) → GetTransactionDataCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| bs_flag | — | G+I+M | — | — | — | std_tick_today | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_tick_today | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | std_tick_today | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_tick_today | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | std_tick_today | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_tick_today | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_tick_today | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | std_tick_today | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | std_tick_today | 可离线回放 |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | std_tick_today | 可离线回放；需外部源(当前未装) |

#### `raw.get_xdxr_info()` — (market: int, code: str) → GetXdxrInfoCmd（std；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| category | — | G+I | — | — | — | std_xdxr | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_xdxr | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_xdxr | 可离线回放；需外部源(当前未装) |
| fenhong | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| fenshu | — | G+I | — | — | — | std_xdxr | 可离线回放 |
| hou_zongguben | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_xdxr | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_xdxr | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_xdxr | 可离线回放；需外部源(当前未装) |
| panhou_liutong | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| panqian_liutong | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| peigu | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| peigujia | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| qian_zongguben | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| songzhuangu | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| suogu | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_xdxr | 可离线回放；需外部源(当前未装) |
| xingquanjia | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_xdxr | 可离线回放；需外部源(当前未装) |

#### `raw.mac_auction()` — (market: int, code: str, start: int = 0, count: int = 100) → MacAuctionCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| matched | — | G+I+M | — | — | 竞价撮合量/未匹配量 | mac_auction | 可离线回放 |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_auction | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_auction | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_auction | 可离线回放；需外部源(当前未装) |
| unmatched | — | G+I+M | — | — | 竞价撮合量/未匹配量 | mac_auction | 可离线回放 |

#### `raw.mac_belong_board()` — (market: int, code: str) → MacBelongBoardCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| board_code | — | G+I+M+X | fetch_board_list()（板块代码口径不同） | — | API _convert_board_code 转协议码 | mac_belong | 可离线回放；需外部源(当前未装) |
| board_name | — | G+X | fetch_board_list()\['name'\] | — | GBK | mac_belong | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_belong | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_belong | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_belong | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_belong | 可离线回放；需外部源(当前未装) |

#### `raw.mac_board_list()` — (board_type: int = 0, start: int = 0, page_size: int = 150) → MacBoardListCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_list | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_list | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_list | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_list | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | mac_board_list | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_code | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_market | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_name | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_pre_close | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_price | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_rise_speed | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |

#### `raw.mac_board_members_quotes()` — (board_code: int, *, sort_type: int = 0, start: int = 0, page_size: int = 80, bits: list[int] | None = None) → MacBoardMembersQuotesCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_members | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_board_members | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_members | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_members | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_members | 可离线回放；需外部源(当前未装) |

#### `raw.mac_capital_flow()` — (market: int, code: str) → MacCapitalFlowCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| big5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| buy5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| main_buy | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| main_sell | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| mid5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| retail_buy | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| retail_sell | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| sell5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_capital_flow | 可离线回放；需外部源(当前未装) |

#### `raw.mac_chart_sampling()` — (market: int, code: str) → MacChartSamplingCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <float序列> | — | G+I | — | — | — | mac_chart_sampling | 可离线回放 |

#### `raw.mac_file_download()` — (filename: str, index: int, offset: int, size: int) → MacFileDownloadCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | mac_file_download | 可离线回放 |

#### `raw.mac_file_list()` — (filename: str) → MacFileListCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| flag | — | G+I | — | — | — | mac_file_list | 可离线回放 |
| md5 | — | G+M | — | — | hex；block_meta 不 rstrip、FileMeta 才 rstrip | mac_file_list | 可离线回放 |
| offset | — | G+I | — | — | — | mac_file_list | 可离线回放 |
| size | — | G+I | — | — | — | mac_file_list | 可离线回放 |

#### `raw.mac_goods_list()` — (market: int, start: int = 0, count: int = 600) → MacGoodsListCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| value | — | G+I+M | — | — | — | mac_goods | 可离线回放 |

#### `raw.mac_kline()` — (market: int, code: str, period: KlinePeriod, adjust: Adjust, start: int, count: int = 700, times: int = 1) → MacKlineCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| position | — | G+I | — | — | — | mac_kline, mac_kline_min | 可离线回放 |
| settle | — | G+I+M | — | — | — | mac_kline, mac_kline_min | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_kline, mac_kline_min | 可离线回放；需外部源(当前未装) |

#### `raw.mac_kline_offset()` — (offset: int = 0, count: int = 128000) → MacKlineOffsetCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| value | — | G+I+M | — | — | — | mac_kline_offset | 可离线回放 |

#### `raw.mac_server_info()` — () → MacServerInfoCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_server_info | 可离线回放；需外部源(当前未装) |
| last_trade_date | — | G+M+X | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | mac_server_info | 可离线回放；需外部源(当前未装) |
| sessions | — | G+I | — | — | — | mac_server_info | 可离线回放 |

#### `raw.mac_symbol_info()` — (market: int, code: str) → MacSymbolInfoCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| activity | — | G+I | — | — | — | mac_symbol_info | 可离线回放 |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| avg_price | — | G+I+M | — | — | — | mac_symbol_info | 可离线回放 |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| turnover | — | G+X+I | fetch_quotes_batch()\['turnover_rate'\]；fetch_profile()\['turnover_rate'\] | — | % | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_symbol_info | 可离线回放；需外部源(当前未装) |

#### `raw.mac_symbol_quotes()` — (stocks: list[tuple[int, str]], bits: list[int] | None = None) → MacSymbolQuotesCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_symbol_quotes | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_symbol_quotes | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_symbol_quotes | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_symbol_quotes | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_symbol_quotes | 可离线回放；需外部源(当前未装) |

#### `raw.mac_tick_chart()` — (market: int, code: str, date: int = 0) → MacTickChartCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| avg_price | — | G+I+M | — | — | — | mac_tickchart | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_tickchart | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_tickchart | 可离线回放；需外部源(当前未装) |
| day_offset | — | G+I | — | — | 相对 date 的自然日偏移；美股凌晨段 +1 | mac_tickchart | 可离线回放 |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_tickchart | 可离线回放 |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_tickchart | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_tickchart | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_tickchart | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_tickchart | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_tickchart | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_tickchart | 可离线回放；需外部源(当前未装) |

#### `raw.mac_transaction()` — (market: int, code: str, ymd: int, start: int, count: int = 1000) → MacTransactionCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| bs_flag | — | G+I+M | — | — | — | mac_tick_hist | 可离线回放 |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_tick_hist | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | mac_tick_hist | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_tick_hist | 可离线回放；需外部源(当前未装) |

#### `raw.mac_unusual()` — (market: int, start: int = 0, count: int = 600) → MacUnusualCmd（mac；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_unusual | 可离线回放；需外部源(当前未装) |
| desc | — | G+M | — | — | — | mac_unusual | 可离线回放 |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_unusual | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_unusual | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_unusual | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_unusual | 可离线回放；需外部源(当前未装) |
| type | — | G+I+M | — | — | — | mac_unusual | 可离线回放 |
| value | — | G+I+M | — | — | — | mac_unusual | 可离线回放 |

#### `raw.symbol_tick_chart()` — (market: int, code: str, ymd: int = 0) → SymbolTickChartCmd（ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| avg | — | G+I+M | — | — | — | ex_tickchart | 可离线回放 |
| minutes | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart | 可离线回放；需外部源(当前未装) |
| momentum | — | G+I | — | — | — | ex_tickchart | 可离线回放 |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tickchart | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tickchart | 可离线回放；需外部源(当前未装) |

### TdxData 聚合层（全部公开方法）

#### `TdxData.start()` —  → —（all；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <生命周期: 无输出字段> | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.close()` —  → —（all；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <生命周期: 无输出字段> | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.to_arrow()` — data: object, *, model: str | None=None → 输入模型透传（all；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <输入模型全部字段> | — | G+I | — | — | — | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock, std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.to_parquet()` — data: object, path: str | Path, *, model: str | None=None → Path（all；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <path: 输出路径> | — | G+I | — | — | — | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock, std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.get_universe()` — market: str | None=None → SecurityInfo（std+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| volunit | — | G+I | — | — | 每手股数 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| kind | — | G+I | — | — | — | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |

#### `TdxData.sync_decimal_points()` — markets: Sequence[str]=('sh', 'sz') → dict[str,int]（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| prefixes | — | I | — | — | — | — | 仅自洽/人工 |
| codes | — | I | — | — | — | — | 仅自洽/人工 |
| mixed_prefixes | — | I | — | — | — | — | 仅自洽/人工 |
| stock | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.decimal_point_status()` —  → dict（local；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| source | — | I | — | — | — | — | 仅自洽/人工 |
| stock | — | I | — | — | — | — | 仅自洽/人工 |
| mixed_prefixes | — | I | — | — | — | — | 仅自洽/人工 |
| syncing | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.get_quotes()` — symbols: str | Sequence[str], *, fields: Sequence[int] | None=None, concurrency: int | None=None, pipeline: bool=True → SecurityQuote（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.get_snapshot()` — symbols: str | Sequence[str] → SymbolSnapshot（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| activity | — | G+I | — | — | — | mac_symbol_info | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| turnover | — | G+X+I | fetch_quotes_batch()\['turnover_rate'\]；fetch_profile()\['turnover_rate'\] | — | % | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| avg_price | — | G+I+M | — | — | — | mac_symbol_info | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_symbol_info | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_auction()` — symbols: str | Sequence[str] → AuctionItem（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_auction | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_auction | 可离线回放；需外部源(当前未装) |
| matched | — | G+I+M | — | — | 竞价撮合量/未匹配量 | mac_auction | 可离线回放 |
| unmatched | — | G+I+M | — | — | 竞价撮合量/未匹配量 | mac_auction | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_auction | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_capital_flow()` — symbols: str | Sequence[str] → CapitalFlow（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| main_buy | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| main_sell | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| retail_buy | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| retail_sell | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| buy5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| sell5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| big5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| mid5 | — | G+I+M+X | fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户） | — | 元/手（依字段） | mac_capital_flow | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_capital_flow | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_bars()` — symbols: str | Sequence[str], period: KlinePeriod=KlinePeriod.DAY, *, start: int=0, count: int=800, adjust: Adjust | None=None, start_date: datetime | None=None, end_date: datetime | None=None, concurrency: int=6, pipeline: int | None=None → SecurityBar（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| settle | — | G+I+M | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |
| position | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_indicators()` — symbols: str | Sequence[str], indicators: Sequence[str], *, period: KlinePeriod=KlinePeriod.DAY, count: int=30, adjust: Adjust | None=None, params: dict | None=None → IndicatorSet（mac+ex；A股·股票、港股·股票、美股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| bars | — | G+I | — | — | — | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock | 可离线回放 |
| indicators | — | G+I | — | — | — | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_ticks()` — symbols: str | Sequence[str], *, date: int | None=None, start: int=0, count: int | None=None, concurrency: int=6 → TransactionRecord（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| bs_flag | — | G+I+M | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |

#### `TdxData.get_minutes()` — symbols: str | Sequence[str], *, date: int | None=None, sampling: bool=False, concurrency: int=6 → MinuteBar（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| avg_price | — | G+I+M | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| day_offset | — | G+I | — | — | 相对 date 的自然日偏移；美股凌晨段 +1 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |

#### `TdxData.get_xdxr()` — symbols: str | Sequence[str] → XdxrRecord（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_xdxr | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_xdxr | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_xdxr | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_xdxr | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | std_xdxr | 可离线回放；需外部源(当前未装) |
| category | — | G+I | — | — | — | std_xdxr | 可离线回放 |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_xdxr | 可离线回放；需外部源(当前未装) |
| fenhong | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| peigujia | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| songzhuangu | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| peigu | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| suogu | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| xingquanjia | — | G+M+X | fetch_dividend()\[bonus_per_share/assign_ratio/transfer_ratio\] | actions.dividends / splits | 每10股 vs 每股口径待锁定 | std_xdxr | 可离线回放；需外部源(当前未装) |
| fenshu | — | G+I | — | — | — | std_xdxr | 可离线回放 |
| panqian_liutong | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| qian_zongguben | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| panhou_liutong | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| hou_zongguben | — | G+M | — | — | 万股（SCALE=10000） | std_xdxr | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_xdxr | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_finance()` — symbols: str | Sequence[str] → FinanceRecord（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | std_finance | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | std_finance | 可离线回放；需外部源(当前未装) |
| liutong_guben | — | G+X+I | fetch_profile()\['float_shares'/'total_shares'\]（股） | info\['sharesOutstanding'\] | 协议 SCALE=10000 → 万股；外部股数 ÷10000 | std_finance | 可离线回放；需外部源(当前未装) |
| zong_guben | — | G+X+I | fetch_profile()\['float_shares'/'total_shares'\]（股） | info\['sharesOutstanding'\] | 协议 SCALE=10000 → 万股；外部股数 ÷10000 | std_finance | 可离线回放；需外部源(当前未装) |
| guojia_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| faqiren_faren_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| faren_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| b_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| h_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zhigong_gu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| province | — | G+I | — | — | — | std_finance | 可离线回放 |
| industry | — | G+I+M | — | — | 通达信行业编码 | std_finance | 可离线回放 |
| updated_date | — | G+M+X | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | std_finance | 可离线回放；需外部源(当前未装) |
| ipo_date | — | G+M+X | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | std_finance | 可离线回放；需外部源(当前未装) |
| gudong_renshu | — | G+M+X | —（fetch_shareholder 只给十大股东，无股东总数） | — | 人 | std_finance | 可离线回放；需外部源(当前未装) |
| zong_zichan | — | G+X+I | fetch_finance()\[balance\]\[0\]\['TOTAL_ASSETS'\] | financials/balance_sheet/cashflow\['Total Assets'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| liudong_zichan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| guding_zichan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| wuxing_zichan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| liudong_fuzhai | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| changqi_fuzhai | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| ziben_gongjijin | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| jing_zichan | — | G+X+I | fetch_finance()\[balance\]\[0\]\['TOTAL_EQUITY'\] | financials/balance_sheet/cashflow\['Total Equity'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| zhuying_shouru | — | G+X+I | fetch_finance()\[income\]\[0\]\['TOTAL_OPERATE_INCOME'\] | financials/balance_sheet/cashflow\['Total Revenue'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| zhuying_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| yingshou_zhangkuan | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| yingye_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| touzi_shouyu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| jingying_xianjinliu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| zong_xianjinliu | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| cunhuo | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| lirun_zonghe | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| shuihou_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| jing_lirun | — | G+X+I | fetch_finance()\[income\]\[0\]\['NETPROFIT'\] | financials/balance_sheet/cashflow\['Net Income'\] | 协议 SCALE=10000 → 万元；报告期按 updated_date 对齐 | std_finance | 可离线回放；需外部源(当前未装) |
| weifen_lirun | — | G+X+I | fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射） | financials/balance_sheet/cashflow 对应行 | 协议 SCALE=10000 → 万股/万元 | std_finance | 可离线回放；需外部源(当前未装) |
| meigujing_zichan | — | G+X+I | fetch_profile()\['price'\] / \['pb_ratio'\] | info\['bookValue'\] | 元/股 | std_finance | 可离线回放；需外部源(当前未装) |
| reserve2 | — | G | — | — | — | std_finance | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | std_finance | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_price_limits()` — symbol: str, name: str | None=None, pre_close: float | None=None, listed_days: int=9999 → tuple[float|None,float|None]（local；A股·股票、A股·可转债）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| limit_down | — | I+M | — | — | — | — | 仅自洽/人工 |
| limit_up | — | I+M | — | — | — | — | 仅自洽/人工 |

#### `TdxData.get_f10()` — symbol: str, section: str | None=None, *, offset: int=0, length: int=65535 → list|str（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <目录: name/filename/length/start> | — | G+I | — | — | — | std_f10_category, std_f10_content | 可离线回放 |
| <正文: str> | — | G+I | — | — | — | std_f10_category, std_f10_content | 可离线回放 |

#### `TdxData.get_market_stat()` —  → MarketStat（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| up_count | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| down_count | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| flat_count | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| total_count | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| total_amount | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| total_vol | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| total_market_cap | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_up_count | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_down_count | — | G+I | — | — | — | std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.get_unusual()` — market: str='all', *, start: int=0, count: int=600 → UnusualItem（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_unusual | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_unusual | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_unusual | 可离线回放；需外部源(当前未装) |
| type | — | G+I+M | — | — | — | mac_unusual | 可离线回放 |
| desc | — | G+M | — | — | — | mac_unusual | 可离线回放 |
| value | — | G+I+M | — | — | — | mac_unusual | 可离线回放 |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_unusual | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_unusual | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_server_info()` —  → ServerInfo（mac；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_server_info | 可离线回放；需外部源(当前未装) |
| last_trade_date | — | G+M+X | fetch_profile()（无对应项） | info\['ipoDate'\]（仅 ipo_date） | YYYYMMDD / 服务器 8H 块前 2 u16 | mac_server_info | 可离线回放；需外部源(当前未装) |
| sessions | — | G+I | — | — | — | mac_server_info | 可离线回放 |

#### `TdxData.get_kline_offset()` — offset: int=0, count: int=1 → tuple[int,int]（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| total | — | G+I | — | — | — | mac_kline_offset | 可离线回放 |
| returned | — | G+I | — | — | — | mac_kline_offset | 可离线回放 |

#### `TdxData.get_boards()` — kind: str='all', *, count: int=10000 → BoardInfo（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_list | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_list | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_list | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | mac_board_list | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_market | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_code | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_name | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_price | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_rise_speed | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_pre_close | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_list | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_board_members()` — board: str, count: int=100000, sort_type: int=0, *, fields: Sequence[int] | None=None → SecurityQuote（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_members | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_members | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_board_members | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_board_members | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | mac_board_members | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | mac_board_members | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | mac_board_members | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | mac_board_members | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | mac_board_members | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | mac_board_members | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | mac_board_members | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | mac_board_members | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | mac_board_members | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_members | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_members | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_board_members | 可离线回放 |

#### `TdxData.get_board_of()` — symbols: str | Sequence[str] → BelongBoard（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_belong | 可离线回放；需外部源(当前未装) |
| board_code | — | G+I+M+X | fetch_board_list()（板块代码口径不同） | — | API _convert_board_code 转协议码 | mac_belong | 可离线回放；需外部源(当前未装) |
| board_name | — | G+X | fetch_board_list()\['name'\] | — | GBK | mac_belong | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_belong | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_belong | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_belong | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_board_summary()` — board: str → dict（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| member_count | — | I | — | — | — | — | 仅自洽/人工 |
| amount | — | X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | — | 需外部源(当前未装) |
| main_net_amount | — | I | — | — | — | — | 仅自洽/人工 |
| up_count | — | I | — | — | — | — | 仅自洽/人工 |
| down_count | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.get_board_ranking()` — kind: str='industry', *, top_n: int=20 → dict（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| board | — | I | — | — | — | — | 仅自洽/人工 |
| price | — | X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | — | 需外部源(当前未装) |
| rise_speed | — | I+M | — | — | % | — | 仅自洽/人工 |
| rank | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.get_board_change_ranking()` — kind: str='industry', *, days: int=20, top_n: int=20 → dict（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| board | — | I | — | — | — | — | 仅自洽/人工 |
| close | — | X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | — | 需外部源(当前未装) |
| change_pct | — | I | — | — | — | — | 仅自洽/人工 |
| rank | — | I | — | — | — | — | 仅自洽/人工 |

#### `TdxData.get_index_members()` — index: str, *, count: int=100000, fields: Sequence[int] | None=None → SecurityQuote（mac；A股·指数）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_members | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_members | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_board_members | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_board_members | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | mac_board_members | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | mac_board_members | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | mac_board_members | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | mac_board_members | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | mac_board_members | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | mac_board_members | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | mac_board_members | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | mac_board_members | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | mac_board_members | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_members | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_members | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_board_members | 可离线回放 |

#### `TdxData.get_index_trade_stats()` — index: str, date: int | None=None, *, concurrency: int=24, batch_size: int=50, members: Sequence[str] | None=None, skip_errors: bool=True, on_progress: Callable[[int, int], None] | None=None → IndexTradeStats（mac；A股·指数）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| index | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| member_count | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| active_members | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| trade_count_members | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| minutes | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| total_volume | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| total_trade_count | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| total_amount | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| failed_members | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| elapsed | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| trade_count_available(属性) | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| cumulative(方法) | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |

#### `TdxData.get_index_trade_stats_multi()` — index: str, dates: Sequence[int | None], *, concurrency: int=24, batch_size: int=50, skip_errors: bool=True, on_progress: Callable[[int, int], None] | None=None → IndexTradeStats（mac；A股·指数）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| index | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| member_count | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| active_members | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| trade_count_members | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| minutes | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_tick_hist | 可离线回放；需外部源(当前未装) |
| total_volume | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| total_trade_count | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| total_amount | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| failed_members | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| elapsed | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| trade_count_available(属性) | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |
| cumulative(方法) | — | G+I | — | — | — | mac_tick_hist | 可离线回放 |

#### `TdxData.get_file()` — name: str → bytes（std+mac；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |

#### `TdxData.get_block_parsed()` — filename: str → TdxBlock（file；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_block_data, std_block_meta | 可离线回放；需外部源(当前未装) |
| category | — | G+I | — | — | — | std_block_data, std_block_meta | 可离线回放 |
| count | — | G+I | — | — | — | std_block_data, std_block_meta | 可离线回放 |
| codes | — | G+I | — | — | — | std_block_data, std_block_meta | 可离线回放 |

#### `TdxData.get_industry_map()` —  → IndustryInfo（file；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_file_download, mac_file_list, std_report_file | 可离线回放；需外部源(当前未装) |
| tdx_industry | — | G+I | — | — | — | mac_file_download, mac_file_list, std_report_file | 可离线回放 |
| sw_industry | — | G+I | — | — | — | mac_file_download, mac_file_list, std_report_file | 可离线回放 |

#### `TdxData.get_financial_file_infos()` —  → FinancialFileInfo（file；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| filename | — | G+I | — | — | — | std_report_file | 可离线回放 |
| hash | — | G+I | — | — | — | std_report_file | 可离线回放 |
| filesize | — | G+I | — | — | — | std_report_file | 可离线回放 |

#### `TdxData.get_financial_records_parsed()` — filename: str → FinancialRecord（file；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_file_download, std_report_file | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_file_download, std_report_file | 可离线回放；需外部源(当前未装) |
| report_date | — | G+I | — | — | — | mac_file_download, std_report_file | 可离线回放 |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_file_download, std_report_file | 可离线回放 |

#### `TdxData.get_kline()` — market, code, period, *, start: int=0, count: int=800, adjust: Adjust | None=None, start_date: datetime | None=None, end_date: datetime | None=None → SecurityBar（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| settle | — | G+I+M | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |
| position | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_kline_since()` — market, code, period, since: datetime, adjust: Adjust | None=None → SecurityBar（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| settle | — | G+I+M | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |
| position | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_kline_batch()` — stocks, period, *, start: int=0, count: int=800, adjust: Adjust | None=None, concurrency: int=6 → SecurityBar（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <symbol: dict key> | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |
| <SecurityBar 字段同 get_bars> | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_index_kline()` — market, code, period, *, start: int=0, count: int=800 → SecurityBar（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| year | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| month | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| day | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| settle | — | G+I+M | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |
| position | — | G+I | — | — | — | ex_bars_hk, ex_bars_min_hk, mac_kline, mac_kline_min, std_kline_index, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_stock_kline_with_indicators()` — market, code, indicators, *, period: KlinePeriod=KlinePeriod.DAY, count: int=30, adjust: Adjust | None=None, params: dict | None=None → IndicatorSet（mac+ex；A股·股票、港股·股票、美股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock | 可离线回放；需外部源(当前未装) |
| bars | — | G+I | — | — | — | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock | 可离线回放 |
| indicators | — | G+I | — | — | — | mac_kline, mac_kline_min, std_kline_minute, std_kline_stock | 可离线回放 |

#### `TdxData.get_stock_quotes()` — stocks, bits=None → SecurityQuote（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.get_stock_quotes_list()` — category: int, *, start: int=0, count: int=80, sort_type: int=0 → SecurityQuote（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_members | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_members | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_members | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_board_members | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_board_members | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | mac_board_members | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | mac_board_members | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | mac_board_members | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | mac_board_members | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | mac_board_members | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | mac_board_members | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | mac_board_members | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | mac_board_members | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | mac_board_members | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | mac_board_members | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_members | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_members | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_board_members | 可离线回放 |

#### `TdxData.get_transactions()` — market, code, *, date: int | None=None, start: int=0, count: int=2000 → TransactionRecord（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| bs_flag | — | G+I+M | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |

#### `TdxData.get_minute()` — market, code, *, date: int | None=None → MinuteBar（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| avg_price | — | G+I+M | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| day_offset | — | G+I | — | — | 相对 date 的自然日偏移；美股凌晨段 +1 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |

#### `TdxData.get_minute_batch()` — stocks, *, date: int | None=None, concurrency: int=6 → MinuteBar（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <symbol: dict key> | — | G+I | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| <MinuteBar 字段同 get_minutes> | — | G+I | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |

#### `TdxData.get_chart_sampling()` — market, code → MinuteBar（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <price 采样点: float> | — | G+I | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |

#### `TdxData.get_security_count()` — market → SecurityInfo（std+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <count: int> | — | G+I | — | — | — | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |

#### `TdxData.get_security_list()` — market, *, start: int=0, count: int | None=None → SecurityInfo（std+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| volunit | — | G+I | — | — | 每手股数 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| kind | — | G+I | — | — | — | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |

#### `TdxData.get_security_list_all()` — market → SecurityInfo（std+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| volunit | — | G+I | — | — | 每手股数 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| kind | — | G+I | — | — | — | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |

#### `TdxData.get_financial_file_list()` —  → FinancialFileInfo（file；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <filename: str> | — | G+I | — | — | — | std_report_file | 可离线回放 |

#### `TdxData.get_financial_records()` — filename: str → FinancialRecord（file；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_file_download, std_report_file | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_file_download, std_report_file | 可离线回放；需外部源(当前未装) |
| report_date | — | G+I | — | — | — | mac_file_download, std_report_file | 可离线回放 |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | mac_file_download, std_report_file | 可离线回放 |

#### `TdxData.get_company_info_category()` — market, code → list|str（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | std_f10_category, std_f10_content | 可离线回放；需外部源(当前未装) |
| filename | — | G+I | — | — | — | std_f10_category, std_f10_content | 可离线回放 |
| length | — | G+I | — | — | — | std_f10_category, std_f10_content | 可离线回放 |
| start | — | G+I | — | — | — | std_f10_category, std_f10_content | 可离线回放 |

#### `TdxData.get_company_info_content()` — market, code, filename: str, offset: int=0, length: int=65535 → list|str（std；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <正文: str> | — | G+I | — | — | — | std_f10_category, std_f10_content | 可离线回放 |

#### `TdxData.get_block_info()` — filename: str → bytes（std+mac；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |

#### `TdxData.get_report_file()` — filename: str → bytes（std+mac；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |

#### `TdxData.get_file_meta()` — filename: str → bytes（std+mac；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| filename | — | G+I | — | — | — | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |
| md5 | — | G+M | — | — | hex；block_meta 不 rstrip、FileMeta 才 rstrip | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |
| size | — | G+I | — | — | — | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |
| offset | — | G+I | — | — | — | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |
| flag | — | G+I | — | — | — | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |

#### `TdxData.download_file()` — filename: str, filesize: int=0 → bytes（std+mac；全局/不适用）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| __bytes__ | — | G | — | — | 二进制载荷 hex | mac_file_download, mac_file_list, std_block_data, std_report_file | 可离线回放 |

#### `TdxData.get_board_list()` — board_type: int | str=0, count: int=10000 → BoardInfo（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_board_list | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_board_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_board_list | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_list | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | mac_board_list | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_market | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_code | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_name | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_price | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_rise_speed | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol_pre_close | — | G+M+X | —（板块领涨股，外部源无同构字段） | — | 160B 记录的后 80B | mac_board_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_board_list | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_belong_board()` — market, code → BelongBoard（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_belong | 可离线回放；需外部源(当前未装) |
| board_code | — | G+I+M+X | fetch_board_list()（板块代码口径不同） | — | API _convert_board_code 转协议码 | mac_belong | 可离线回放；需外部源(当前未装) |
| board_name | — | G+X | fetch_board_list()\['name'\] | — | GBK | mac_belong | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_belong | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_belong | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_belong | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_symbol_info()` — market, code → SymbolSnapshot（mac；A股·股票）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| activity | — | G+I | — | — | — | mac_symbol_info | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| turnover | — | G+X+I | fetch_quotes_batch()\['turnover_rate'\]；fetch_profile()\['turnover_rate'\] | — | % | mac_symbol_info | 可离线回放；需外部源(当前未装) |
| avg_price | — | G+I+M | — | — | — | mac_symbol_info | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | mac_symbol_info | 可离线回放；需外部源(当前未装) |

#### `TdxData.get_goods_list()` — market, start: int=0, count: int=100 → SecurityInfo（std+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| volunit | — | G+I | — | — | 每手股数 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放；需外部源(当前未装) |
| kind | — | G+I | — | — | — | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |

#### `TdxData.get_goods_count()` — market: int | None=None → SecurityInfo（std+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <count: int> | — | G+I | — | — | — | ex_instrument_count, ex_instruments, ex_markets, mac_goods, std_count, std_list | 可离线回放 |

#### `TdxData.get_goods_quotes()` — stocks, bits=None → SecurityQuote（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.get_goods_quotes_list()` — market, count: int=80 → SecurityQuote（std+mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| pre_close | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] / \['Close'\].shift(1)（pre_close） | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| open | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Open'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| high | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['High'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| low | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Low'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| amount | — | G+X+I | fetch_quotes_batch()\['amount'\]（A股原始万元→元；港美股已是元） | —（yfinance 无成交额） | 元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| s_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| b_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| bid | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| ask | — | G+I+M+X | fetch_quotes_batch()\[bid1_price..ask5_volume\]（仅 A股有，港美股为 None） | — | \[(价,量)x5\]；空列表=通道无此字段；EX 期权五档/期货一档/权益无 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| server_time | — | G+I+M+X | fetch_quotes_batch()\['update_time'\]（不同源，滞后不同） | — | 十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| trading_status | — | G+I | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| cur_vol | — | G+I+M+X | fetch_quotes_batch()\[volume\]（仅总量，字段粒度不同） | — | 手/元（依字段） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| rise_speed | — | G+I+M | — | — | % | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_up | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| limit_down | — | G+I+M | — | — | — | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| decimal_point | — | G+I | — | — | 权威表优先 + 静态前缀兜底 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| open_amount | — | G+I | — | — | 元（开盘金额） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| name | — | G+X | fetch_quotes_batch()\['name'\]；fetch_profile()\['name'\] | info\['shortName'\] | GBK 解码（EX 记录内嵌名称） | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_quote_hk, mac_board_members, mac_symbol_quotes, std_quotes, std_quotes_sz399 | 可离线回放 |

#### `TdxData.get_goods_chart_sampling()` — market, code → MinuteBar（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| <price 采样点: float> | — | G+I | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |

#### `TdxData.get_goods_tick_chart()` — market, code, ymd: int=0 → MinuteBar（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| avg_price | — | G+I+M | — | — | — | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| hour | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| minute | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| date | — | G+X+I | fetch_kline()\[0\] | history().index | YYYYMMDD | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |
| day_offset | — | G+I | — | — | 相对 date 的自然日偏移；美股凌晨段 +1 | ex_tickchart, mac_chart_sampling, mac_tickchart, std_minute | 可离线回放 |

#### `TdxData.get_goods_transaction()` — market, code, *, ymd: int=0, start: int=0, count: int=1800 → TransactionRecord（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| bs_flag | — | G+I+M | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |

#### `TdxData.get_goods_transaction_all()` — market, code, ymd: int=0 → TransactionRecord（mac+ex；A股·股票、A股·基金、A股·可转债、A股·指数、A股·期货、A股·期权、港股·股票、港股·基金、港股·可转债、港股·指数、港股·期货、港股·期权、美股·股票、美股·基金、美股·可转债、美股·指数、美股·期货、美股·期权）
| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |
|---|---|---|---|---|---|---|---|
| market | — | G+I+X | code 前缀 | ticker 后缀 | A股 0/1/2；EX 见 ExMarket | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| code | — | G+I+X | fetch_kline(code) 入参 | ticker | 6位 / EX 品种代码 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| time | — | G+X+I | fetch_kline()\[0\]（日期）；fetch_minute_data()\['time'\] | history().index | K线时间戳=周期结束时刻；美股 hour 可能 21~27 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| price | — | G+X+I | fetch_quotes_batch()\[price/prev_close/open/high/low\]；fetch_kline()\[1/2/3/4\]=open/close/high/low | history()\['Close'\] | decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正） | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| vol | — | G+X+I | fetch_kline()\[5\]（volume，单位随市场） | history()\['Volume'\] | 股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| trade_count | — | G+I+M | — | — | 股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| bs_flag | — | G+I+M | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| symbol | — | G+I+X | _normalize_code(code) | ticker | 规范化串 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放；需外部源(当前未装) |
| fields | — | G+I | — | — | 协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价 | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |
| trade_count_available | — | G+I | — | — | — | ex_tick_hist, ex_tick_today, mac_tick_hist, std_tick_hist, std_tick_today | 可离线回放 |

## 六、已知边界
- `X` 只在外部源实际安装且同口径时生效；缺依赖/缺返回一律标 `unverifiable`，不视为通过。
- raw 层无分页，80 只/请求是协议硬上限；核对批量接口时须显式切片。
- EX 期货/期权 `amount` 恒 0 是协议槽位限制；`settle`/`position` 只在日线有值。
- 黄金样本固定日期 2026-11-26/27，重放是字节级确定性的；外部逐字段需每日 job 重跑。
