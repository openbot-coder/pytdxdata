# 逐字段核对结果（对一个勾一个）

生成时间：2026-11-27 16:44:08

## 总览

| 结果 | 项数 | 占比 |
|---|---:|---:|
| ✅一致 | 797 | 85.3% |
| ❌差异 | 1 | 0.1% |
| ⚠️不可核 | 136 | 14.6% |

- 已实际核对（✅+❌）：798 / 934
- 黄金回放：91 项通过，failed=False
- 实盘标的：sh600000, sz000001, sh510300, hk00700, usAAPL

⚠️ `不可核` 表示没有真实证据，**不是通过**。

## 差异明细

| 接口 | 字段 | 我方值 | 对方值 | 比值 | 证据 |
|---|---|---:|---:|---:|---|
| TdxData.get_market_stat() | flat_count | 13 | 18 | 0.7222222 | stock_market(ChinaStock) 分布/成交额/成交量；TDX 恒等式『总数=涨+跌+平+当日无成交』，我方 low=平盘(13)，ftshare flat 含当日无成交(5 家) → 口径差异非解析错误 |

## 按接口汇总

| 接口 | ✅ | ❌ | ⚠️ |
|---|---:|---:|---:|
| TdxData.close() | 1 | 0 | 0 |
| TdxData.decimal_point_status() | 0 | 0 | 4 |
| TdxData.download_file() | 1 | 0 | 0 |
| TdxData.get_auction() | 5 | 0 | 0 |
| TdxData.get_bars() | 16 | 0 | 0 |
| TdxData.get_belong_board() | 6 | 0 | 0 |
| TdxData.get_block_info() | 1 | 0 | 0 |
| TdxData.get_block_parsed() | 0 | 0 | 4 |
| TdxData.get_board_change_ranking() | 0 | 0 | 4 |
| TdxData.get_board_list() | 13 | 0 | 0 |
| TdxData.get_board_members() | 5 | 0 | 19 |
| TdxData.get_board_of() | 6 | 0 | 0 |
| TdxData.get_board_ranking() | 0 | 0 | 4 |
| TdxData.get_board_summary() | 0 | 0 | 5 |
| TdxData.get_boards() | 13 | 0 | 0 |
| TdxData.get_capital_flow() | 11 | 0 | 0 |
| TdxData.get_chart_sampling() | 1 | 0 | 0 |
| TdxData.get_company_info_category() | 4 | 0 | 0 |
| TdxData.get_company_info_content() | 1 | 0 | 0 |
| TdxData.get_f10() | 2 | 0 | 0 |
| TdxData.get_file() | 1 | 0 | 0 |
| TdxData.get_file_meta() | 4 | 0 | 1 |
| TdxData.get_finance() | 38 | 0 | 0 |
| TdxData.get_financial_file_infos() | 0 | 0 | 3 |
| TdxData.get_financial_file_list() | 1 | 0 | 0 |
| TdxData.get_financial_records() | 0 | 0 | 4 |
| TdxData.get_financial_records_parsed() | 0 | 0 | 4 |
| TdxData.get_goods_chart_sampling() | 1 | 0 | 0 |
| TdxData.get_goods_count() | 1 | 0 | 0 |
| TdxData.get_goods_list() | 8 | 0 | 0 |
| TdxData.get_goods_quotes() | 24 | 0 | 0 |
| TdxData.get_goods_quotes_list() | 24 | 0 | 0 |
| TdxData.get_goods_tick_chart() | 11 | 0 | 0 |
| TdxData.get_goods_transaction() | 10 | 0 | 0 |
| TdxData.get_goods_transaction_all() | 10 | 0 | 0 |
| TdxData.get_index_kline() | 16 | 0 | 0 |
| TdxData.get_index_members() | 5 | 0 | 19 |
| TdxData.get_index_trade_stats() | 0 | 0 | 13 |
| TdxData.get_index_trade_stats_multi() | 0 | 0 | 13 |
| TdxData.get_indicators() | 1 | 0 | 2 |
| TdxData.get_industry_map() | 0 | 0 | 3 |
| TdxData.get_kline() | 16 | 0 | 0 |
| TdxData.get_kline_batch() | 2 | 0 | 0 |
| TdxData.get_kline_offset() | 0 | 0 | 2 |
| TdxData.get_kline_since() | 16 | 0 | 0 |
| TdxData.get_market_stat() | 6 | 1 | 2 |
| TdxData.get_minute() | 11 | 0 | 0 |
| TdxData.get_minute_batch() | 2 | 0 | 0 |
| TdxData.get_minutes() | 11 | 0 | 0 |
| TdxData.get_price_limits() | 0 | 0 | 2 |
| TdxData.get_quotes() | 24 | 0 | 0 |
| TdxData.get_report_file() | 1 | 0 | 0 |
| TdxData.get_security_count() | 1 | 0 | 0 |
| TdxData.get_security_list() | 8 | 0 | 0 |
| TdxData.get_security_list_all() | 8 | 0 | 0 |
| TdxData.get_server_info() | 3 | 0 | 0 |
| TdxData.get_snapshot() | 16 | 0 | 0 |
| TdxData.get_stock_kline_with_indicators() | 1 | 0 | 2 |
| TdxData.get_stock_quotes() | 24 | 0 | 0 |
| TdxData.get_stock_quotes_list() | 5 | 0 | 19 |
| TdxData.get_symbol_info() | 16 | 0 | 0 |
| TdxData.get_ticks() | 10 | 0 | 0 |
| TdxData.get_transactions() | 10 | 0 | 0 |
| TdxData.get_universe() | 8 | 0 | 0 |
| TdxData.get_unusual() | 8 | 0 | 0 |
| TdxData.get_xdxr() | 19 | 0 | 0 |
| TdxData.start() | 1 | 0 | 0 |
| TdxData.sync_decimal_points() | 0 | 0 | 4 |
| TdxData.to_arrow() | 1 | 0 | 0 |
| TdxData.to_parquet() | 1 | 0 | 0 |
| raw.ex_setup() | 1 | 0 | 0 |
| raw.get_block_info() | 1 | 0 | 0 |
| raw.get_block_info_meta() | 3 | 0 | 0 |
| raw.get_company_info_category() | 4 | 0 | 0 |
| raw.get_company_info_content() | 0 | 0 | 1 |
| raw.get_ex_history_transaction_data() | 5 | 0 | 0 |
| raw.get_ex_instrument_bars() | 13 | 0 | 0 |
| raw.get_ex_instrument_count() | 1 | 0 | 0 |
| raw.get_ex_instrument_info() | 5 | 0 | 0 |
| raw.get_ex_instrument_quote() | 11 | 0 | 0 |
| raw.get_ex_transaction_data() | 5 | 0 | 0 |
| raw.get_finance_info() | 38 | 0 | 0 |
| raw.get_history_minute_time_data() | 11 | 0 | 0 |
| raw.get_history_transaction_data() | 10 | 0 | 0 |
| raw.get_index_bars() | 16 | 0 | 0 |
| raw.get_markets() | 4 | 0 | 0 |
| raw.get_report_file() | 1 | 0 | 0 |
| raw.get_security_bars() | 16 | 0 | 0 |
| raw.get_security_count() | 1 | 0 | 0 |
| raw.get_security_list() | 8 | 0 | 0 |
| raw.get_security_quotes() | 24 | 0 | 0 |
| raw.get_transaction_data() | 10 | 0 | 0 |
| raw.get_xdxr_info() | 19 | 0 | 0 |
| raw.mac_auction() | 5 | 0 | 0 |
| raw.mac_belong_board() | 6 | 0 | 0 |
| raw.mac_board_list() | 13 | 0 | 0 |
| raw.mac_board_members_quotes() | 5 | 0 | 0 |
| raw.mac_capital_flow() | 11 | 0 | 0 |
| raw.mac_chart_sampling() | 1 | 0 | 0 |
| raw.mac_file_download() | 1 | 0 | 0 |
| raw.mac_file_list() | 4 | 0 | 0 |
| raw.mac_goods_list() | 0 | 0 | 1 |
| raw.mac_kline() | 16 | 0 | 0 |
| raw.mac_kline_offset() | 0 | 0 | 1 |
| raw.mac_server_info() | 3 | 0 | 0 |
| raw.mac_symbol_info() | 16 | 0 | 0 |
| raw.mac_symbol_quotes() | 5 | 0 | 0 |
| raw.mac_tick_chart() | 11 | 0 | 0 |
| raw.mac_transaction() | 10 | 0 | 0 |
| raw.mac_unusual() | 8 | 0 | 0 |
| raw.symbol_tick_chart() | 5 | 0 | 0 |
