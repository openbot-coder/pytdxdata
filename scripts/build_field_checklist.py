#!/usr/bin/env python3
"""生成全接口逐字段核对清单（Markdown / CSV / 可筛选 HTML）。

真源：
  * ``src/pytdxdata/fields/dictionary.json``  —— 字段语义 / 单位 / 标度
  * ``src/pytdxdata/raw/commands.py``        —— 41 Cmd 输入参数
  * ``src/pytdxdata/api.py``                 —— TdxData 公开方法输入参数 / 返回类型
  * ``src/pytdxdata/models/__init__.py``     —— 输出模型字段
  * ``tests/golden/manifest.json`` + ``*.expected.json`` —— 黄金样本覆盖到的输出字段
  * ``scripts/reconcile.py`` + pywestockdata 源码 —— 外部源对应字段（不猜、不伪造）

用法::

    python scripts/build_field_checklist.py

输出：docs/internals/FIELD-CHECKLIST.md、reports/field-checklist.csv、
      reports/field-checklist.html
"""
from __future__ import annotations

import ast
import csv
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from pytdxdata.raw.commands import COMMANDS

DICT = json.loads((SRC / "pytdxdata/fields/dictionary.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((ROOT / "tests/golden/manifest.json").read_text(encoding="utf-8"))

# --------------------------------------------------------------------------- #
# 核对方法
# --------------------------------------------------------------------------- #
METHODS = {
    "G": "黄金样本离线回放：请求帧逐字节 + 响应逐字段，Python/Rust 双实现",
    "X": "外部源逐字段比对：pywestockdata / yfinance 同标的同口径",
    "I": "内部自洽恒等式：不依赖外部源（比值、Σ、单调性、枚举范围）",
    "M": "人工抽检：交易所/券商终端、公告、文件内容抽样",
    "N": "不可核对：没有外部对应字段，也没有黄金样本/自洽式（诚实标注）",
}

# --------------------------------------------------------------------------- #
# 市场 × 品种
# --------------------------------------------------------------------------- #
COMBOS = {
    "A_STOCK": "A股·股票",
    "A_FUND": "A股·基金",
    "A_CB": "A股·可转债",
    "A_INDEX": "A股·指数",
    "A_FUT": "A股·期货",
    "A_OPT": "A股·期权",
    "HK_STOCK": "港股·股票",
    "HK_FUND": "港股·基金",
    "HK_CB": "港股·可转债",
    "HK_INDEX": "港股·指数",
    "HK_FUT": "港股·期货",
    "HK_OPT": "港股·期权",
    "US_STOCK": "美股·股票",
    "US_FUND": "美股·基金",
    "US_CB": "美股·可转债",
    "US_INDEX": "美股·指数",
    "US_FUT": "美股·期货",
    "US_OPT": "美股·期权",
}

SAMPLE_COMBOS: dict[str, list[str]] = {
    "std_kline_stock": ["A_STOCK"], "std_kline_index": ["A_INDEX"],
    "std_kline_minute": ["A_STOCK"],
    "std_quotes": ["A_STOCK", "A_INDEX", "A_FUND", "A_CB"],
    "std_quotes_sz399": ["A_INDEX", "A_FUND"],
    "std_tick_today": ["A_STOCK"], "std_tick_hist": ["A_STOCK"],
    "std_minute": ["A_STOCK"], "std_count": ["A_STOCK"], "std_list": ["A_STOCK"],
    "std_finance": ["A_STOCK"], "std_xdxr": ["A_STOCK"],
    "std_f10_category": ["A_STOCK"], "std_f10_content": ["A_STOCK"],
    "mac_kline": ["A_STOCK"], "mac_kline_min": ["A_STOCK"],
    "mac_tick_hist": ["A_STOCK"], "mac_tickchart": ["A_STOCK"],
    "mac_board_list": ["A_STOCK"], "mac_board_members": ["A_STOCK"],
    "mac_belong": ["A_STOCK"], "mac_auction": ["A_STOCK"],
    "mac_unusual": ["A_STOCK"], "mac_symbol_info": ["A_STOCK"],
    "mac_server_info": [], "mac_kline_offset": ["A_STOCK"],
    "mac_capital_flow": ["A_STOCK"], "mac_symbol_quotes": ["A_STOCK", "A_INDEX"],
    "mac_file_list": [], "mac_file_download": [],
    "ex_setup": [], "ex_markets": [], "ex_instrument_count": [],
    "ex_bars_hk": ["HK_STOCK"], "ex_bars_min_hk": ["HK_STOCK"],
    "ex_quote_hk": ["HK_STOCK"], "ex_instruments": ["HK_STOCK"],
    "ex_tick_today": ["HK_STOCK"], "ex_tick_hist": ["HK_STOCK"],
    "ex_tickchart": ["HK_STOCK"], "mac_chart_sampling": ["HK_STOCK"],
    "mac_goods": ["A_FUT"],
}

# 代码里有 ExMarket 枚举支持、但黄金样本没覆盖到的组合（据实标“无样本”）
EX_MARKET_SUPPORT = {
    "HK_STOCK": "31/48/71/98", "HK_FUND": "49", "HK_INDEX": "27",
    "HK_FUT": "23/25", "HK_OPT": "24/26",
    "US_STOCK": "74", "US_FUND": "33/74（ETF 归属待确认）",
    "US_INDEX": "12/62（待确认）", "US_FUT": "16/17/18",
    "A_FUT": "4/5/6/28/29/30/42/47/60/65/66",
    "A_OPT": "7/8/9/67",
}

COMBO_APIS = {
    "A_STOCK": "get_universe/get_quotes/get_snapshot/get_auction/get_capital_flow/get_bars/get_indicators/get_ticks/get_minutes/get_xdxr/get_finance/get_price_limits/get_f10/get_market_stat/get_boards*",
    "A_FUND": "get_universe/get_quotes/get_bars/get_ticks/get_minutes/get_price_limits(→None)",
    "A_CB": "get_universe/get_quotes/get_bars/get_ticks/get_minutes/get_xdxr/get_price_limits(待验证)",
    "A_INDEX": "get_quotes/get_bars/get_ticks/get_minutes/get_index_members/get_index_trade_stats",
    "A_FUT": "get_universe/get_quotes/get_bars(+settle/position)/get_ticks?/get_minutes?/get_goods_*",
    "A_OPT": "get_universe/get_quotes(五档)/get_bars(+settle/position)/get_goods_*",
    "HK_STOCK": "get_universe/get_quotes/get_bars/get_ticks(0x23FC)/get_minutes",
    "HK_FUND": "get_universe/get_quotes/get_bars(49)/get_ticks?",
    "HK_INDEX": "get_quotes/get_bars(27, amount 保守为 0)",
    "HK_FUT": "get_universe/get_quotes/get_bars(+settle/position)/get_goods_*",
    "HK_OPT": "get_universe/get_quotes(完整五档)/get_bars(+settle/position)",
    "US_STOCK": "get_universe/get_quotes/get_bars(跨日归一化)/get_ticks?/get_minutes(21:30→27:59)",
    "US_FUND": "get_universe/get_quotes/get_bars(市场号待确认)",
    "US_INDEX": "get_quotes/get_bars(12/62 待确认)",
    "US_FUT": "get_universe/get_quotes/get_bars(16/17/18)/get_goods_*",
    "US_OPT": "未验证：ExMarket 无明确美股期权市场号",
    "HK_CB": "未验证：ExMarket 无港股可转债专门市场号",
    "US_CB": "未验证：ExMarket 无美股可转债专门市场号",
}

EXTERNAL_STRENGTH = {
    "A_STOCK": "强（日线 OHLCV/财务 + 盘后报价快照）",
    "A_FUND": "中（日线可核，vol 单位换算待实测）",
    "A_CB": "中（日线可核，vol×10 口径需转换）",
    "A_INDEX": "弱（yfinance 指数代码需显式映射；成分汇总可自洽）",
    "HK_STOCK": "强（日线 OHLCV，yfinance .HK）",
    "US_STOCK": "强（日线 OHLCV，yfinance ticker）",
    "A_FUT": "无（外部源无持仓/结算）",
    "A_OPT": "无（外部源无持仓/结算）",
}

# --------------------------------------------------------------------------- #
# 字段 → 外部对应字段 / 换算 / 判据
# --------------------------------------------------------------------------- #
def _e(pw: str = "—", yf: str = "—", conv: str = "—",
       crit: str = "—", methods: str = "I", note: str = "") -> dict[str, str]:
    return {"pw": pw, "yf": yf, "conv": conv, "crit": crit,
            "methods": methods, "note": note}


FIELD_EXTRA: dict[str, dict[str, str]] = {}

# 价格类
for k in ("price", "pre_close", "open", "high", "low", "close"):
    FIELD_EXTRA[k] = _e(
        pw="fetch_quotes_batch()[price/prev_close/open/high/low]；fetch_kline()[1/2/3/4]=open/close/high/low",
        yf=f"history()['{'Open' if k == 'open' else 'High' if k == 'high' else 'Low' if k == 'low' else 'Close'}'"
           + ("] / ['Close'].shift(1)（pre_close）" if k == "pre_close" else "]"),
        conv="decimal_point 还原；EX 港股=HKD、美股=USD（字典写 CNY 需修正）",
        crit="同口径比值≈1（tol 0.5%）；复权口径差 tol 2%；pre_close 必须比上一交易日 close",
        methods="G+X+I",
        note="盘后快照才可比；盘中 yfinance 延迟 15 分钟")
for k in ("settle", "avg_price", "avg", "limit_up", "limit_down"):
    _note = {"settle": "仅 EX 期货/期权日线有值；外部源无对应",
             "avg_price": "分时均价，与逐笔 VWAP 自洽",
             "avg": "EX 记录均价",
             "limit_up": "本地计算，按 decimal_point 还原",
             "limit_down": "本地计算，按 decimal_point 还原"}[k]
    FIELD_EXTRA[k] = _e(crit="枚举/范围 + 恒等式；settle 仅 EX 期货/期权日线", methods="G+I+M",
                        note=_note)
# 量能类
FIELD_EXTRA["vol"] = _e(
    pw="fetch_kline()[5]（volume，单位随市场）", yf="history()['Volume']",
    conv="股票日线=股(需×100 与手对齐)；分时/逐笔=手；转债=手(10张)；港股主板=手(100股)；指数逐笔=百元",
    crit="Σ分时vol / 日线vol：股票=0.01、转债=1.0；EX 港股 amount/(close×vol)≈100",
    methods="G+X+I", note="跨品种单位不同是本字段最大陷阱")
FIELD_EXTRA["amount"] = _e(
    pw="fetch_quotes_batch()['amount']（A股原始万元→元；港美股已是元）",
    yf="—（yfinance 无成交额）",
    conv="元；转债 amount/vol=均价×10；深399xxx 是全板块口径；EX 期货/期权恒 0",
    crit="amount/vol≈均价（按品种换算）；指数成分汇总 vs 快照 amount（沪 1.0000，深399 例外）",
    methods="G+X+I")
FIELD_EXTRA["trade"] = _e(conv="EX K线中是 成交量（API 层映射为 vol），不是逐笔成交价",
                          crit="EX 日线 trade/(close×100) 与 amount 自洽（港股主板）",
                          methods="G+I",
                          note="⚠️ 字典把 trade 定义为「逐笔成交价」，与 EX K线用途冲突，需拆字段")
FIELD_EXTRA["open_amount"] = _e(pw="—", yf="—", conv="元（开盘金额）",
                                 crit="与其它金额字段同量级 + 黄金样本回放", methods="G+I")
for k in ("cur_vol", "s_vol", "b_vol", "zengcang", "xianliang", "zongliang"):
    FIELD_EXTRA[k] = _e(pw="fetch_quotes_batch()[volume]（仅总量，字段粒度不同）",
                        yf="—", conv="手/元（依字段）", crit="枚举范围 + 与总量自洽", methods="G+I+M")
# 逐笔 / 盘口
FIELD_EXTRA["trade_count"] = _e(pw="—", yf="—",
                                conv="股票=真实笔数；指数=均价×1000；ETF/LOF=价格×1000(已置0)；MAC 有符号 i32",
                                crit="has_order_count() 分流；Σ逐笔笔数 vs 指数成分汇总",
                                methods="G+I+M", note="第三方没有笔数字段")
FIELD_EXTRA["trade_count_available"] = _e(crit="布尔语义：False=协议无此字段 ≠ 0 笔", methods="G+I")
FIELD_EXTRA["bs_flag"] = _e(crit="枚举 0/1/2/5/8；指数不成立；竞价委托被 get_ticks 过滤", methods="G+I+M")
FIELD_EXTRA["server_time"] = _e(pw="fetch_quotes_batch()['update_time']（不同源，滞后不同）",
                                yf="—",
                                conv="十进制位拼接 HH*10^(4+d)+MM*10^(2+d)+SS*10^d+小数；SS 50~59→90~99；指数恒空",
                                crit="格式断言 + 与本地时钟差 10.5~10.9s（仅参考，不作硬判据）",
                                methods="G+I+M", note="协议私有字段，第三方无法逐值核对")
FIELD_EXTRA["turnover"] = _e(pw="fetch_quotes_batch()['turnover_rate']；fetch_profile()['turnover_rate']",
                             yf="—", conv="%", crit="比值≈1（tol 2%）", methods="G+X+I")
FIELD_EXTRA["rise_speed"] = _e(pw="—", yf="—", conv="%", crit="与 (price/pre_close-1) 同号", methods="G+I+M")
FIELD_EXTRA["trading_status"] = _e(crit="bitmask 范围", methods="G+I")
for k in ("bid", "ask", "bid1_price", "ask1_price"):
    FIELD_EXTRA[k] = _e(pw="fetch_quotes_batch()[bid1_price..ask5_volume]（仅 A股有，港美股为 None）",
                        yf="—", conv="[(价,量)x5]；空列表=通道无此字段；EX 期权五档/期货一档/权益无",
                        crit="价递增/递减 + 量非负 + 拍卖时点人工抽检", methods="G+I+M",
                        note="第三方港美股盘口为 None，不可核")
# 时间类
for k in ("year", "month", "day", "hour", "minute", "minutes", "time"):
    FIELD_EXTRA[k] = _e(pw="fetch_kline()[0]（日期）；fetch_minute_data()['time']",
                        yf="history().index", conv="K线时间戳=周期结束时刻；美股 hour 可能 21~27",
                        crit="范围断言 + 单调递增；跨日 bar 用 trading_date", methods="G+X+I")
FIELD_EXTRA["date"] = _e(pw="fetch_kline()[0]", yf="history().index", conv="YYYYMMDD",
                         crit="日期相等；历史日需对齐交易日", methods="G+X+I")
FIELD_EXTRA["trading_date"] = _e(pw="—", yf="—",
                                 conv="美股一交易日跨两北京自然日，凌晨段归属前一美东交易日",
                                 crit="同 trading_date 内分钟线单调；合成日线 OHLC 与日线接口一致",
                                 methods="I+M", note="外部源按美东自然日，需显式映射")
FIELD_EXTRA["day_offset"] = _e(conv="相对 date 的自然日偏移；美股凌晨段 +1",
                               crit="hour<24 断言 + datetime 单调", methods="G+I")
for k in ("updated_date", "ipo_date", "last_trade_date"):
    FIELD_EXTRA[k] = _e(pw="fetch_profile()（无对应项）", yf="info['ipoDate']（仅 ipo_date）",
                        conv="YYYYMMDD / 服务器 8H 块前 2 u16", crit="范围 + 与公告抽检", methods="G+M")
# 标识 / 枚举
FIELD_EXTRA["market"] = _e(pw="code 前缀", yf="ticker 后缀", conv="A股 0/1/2；EX 见 ExMarket",
                           crit="枚举范围 + 与 symbol 前缀一致", methods="G+I")
FIELD_EXTRA["code"] = _e(pw="fetch_kline(code) 入参", yf="ticker", conv="6位 / EX 品种代码",
                         crit="与 symbol 往返一致", methods="G+I")
FIELD_EXTRA["symbol"] = _e(pw="_normalize_code(code)", yf="ticker", conv="规范化串",
                           crit="parse_symbol(format_symbol(m,c)) 往返", methods="G+I")
FIELD_EXTRA["name"] = _e(pw="fetch_quotes_batch()['name']；fetch_profile()['name']", yf="info['shortName']",
                         conv="GBK 解码（EX 记录内嵌名称）", crit="字符串精确（中文注意全半角）", methods="G+X")
FIELD_EXTRA["decimal_point"] = _e(pw="—", yf="—", conv="权威表优先 + 静态前缀兜底",
                                  crit="pre_close ÷ 上一交易日 close = 1.0；小数位∈{2,3,4}",
                                  methods="G+I", note="量纲验收的核心字段")
FIELD_EXTRA["volunit"] = _e(conv="每手股数", crit="与 amount/(close×vol) 的 100/10 倍关系一致", methods="G+I")
FIELD_EXTRA["board_code"] = _e(pw="fetch_board_list()（板块代码口径不同）", yf="—",
                               conv="API _convert_board_code 转协议码", crit="与板块清单往返", methods="G+I+M")
FIELD_EXTRA["board_name"] = _e(pw="fetch_board_list()['name']", yf="—", conv="GBK",
                               crit="字符串精确", methods="G+X")
FIELD_EXTRA["category"] = _e(crit="按命令解释（K线周期/F10目录/板块类型）", methods="G+I")
FIELD_EXTRA["kind"] = _e(crit="分类描述，枚举范围", methods="G+I")
FIELD_EXTRA["type"] = _e(crit="异动类型/方向枚举", methods="G+I+M")
FIELD_EXTRA["direction"] = _e(crit="EX 逐笔方向枚举", methods="G+I+M")
FIELD_EXTRA["desc"] = _e(crit="文本非空 + 人工抽检", methods="M")
FIELD_EXTRA["value"] = _e(crit="数值语义随 type", methods="I+M")
FIELD_EXTRA["activity"] = _e(crit="活跃度枚举范围", methods="G+I")
FIELD_EXTRA["flag"] = _e(crit="bitmask 范围", methods="G+I")
FIELD_EXTRA["province"] = _e(crit="省份编码范围", methods="G+I")
FIELD_EXTRA["industry"] = _e(pw="—", yf="—", conv="通达信行业编码",
                             crit="get_industry_map() 映射存在性", methods="I+M")
FIELD_EXTRA["short_name"] = _e(crit="GBK 解码 + 非空", methods="G+I")
FIELD_EXTRA["sessions"] = _e(crit="(start,end) 分钟对，范围 0..1439", methods="G+I")
# 原始字段位 / 二进制
for k in ("fields", "0x0", "0x1", "0x2", "0x3", "0x4", "0x5", "0x6", "0x7"):
    FIELD_EXTRA[k] = _e(conv="协议原始字段位；EX 0x5=成交额/持仓、0x7=结算价",
                        crit="位图存在性 + 与属性字段一致；逐字节回放", methods="G+I")
FIELD_EXTRA["__bytes__"] = _e(conv="二进制载荷 hex", crit="SHA/MD5 与样本一致", methods="G")
FIELD_EXTRA["md5"] = _e(conv="hex；block_meta 不 rstrip、FileMeta 才 rstrip",
                        crit="与本地文件 MD5 一致", methods="G+M")
FIELD_EXTRA["filename"] = _e(crit="字符串精确", methods="G+I")
for k in ("size", "length", "offset", "start"):
    FIELD_EXTRA[k] = _e(crit="范围 + 分块拼接长度自洽", methods="G+I")
FIELD_EXTRA["reserve2"] = _e(crit="保留字段，仅记录原值", methods="G")
# 财务
for k in ("liutong_guben", "zong_guben"):
    FIELD_EXTRA[k] = _e(
        pw="fetch_profile()['float_shares'/'total_shares']（股）",
        yf="info['sharesOutstanding']",
        conv="协议 SCALE=10000 → 万股；外部股数 ÷10000",
        crit="比值≈1（tol 2%）；报告期需对齐", methods="G+X+I")
for k in ("zong_zichan", "jing_zichan", "zhuying_shouru", "jing_lirun"):
    key = {"zong_zichan": ("TOTAL_ASSETS", "Total Assets"),
           "jing_zichan": ("TOTAL_EQUITY", "Total Equity"),
           "zhuying_shouru": ("TOTAL_OPERATE_INCOME", "Total Revenue"),
           "jing_lirun": ("NETPROFIT", "Net Income")}[k]
    FIELD_EXTRA[k] = _e(pw=f"fetch_finance()[{'income' if k in ('zhuying_shouru','jing_lirun') else 'balance'}][0]['{key[0]}']",
                        yf=f"financials/balance_sheet/cashflow['{key[1]}']",
                        conv="协议 SCALE=10000 → 万元；报告期按 updated_date 对齐",
                        crit="比值≈1（tol 2%）；币种/报告期必须一致", methods="G+X+I")
FIELD_EXTRA["gudong_renshu"] = _e(pw="—（fetch_shareholder 只给十大股东，无股东总数）", yf="—",
                                  conv="人", crit="需补外部源；公告抽检", methods="G+M",
                                  note="⚠️ 字典 verifiable_by 写 pywestockdata，实际没有对应字段，需修正")
FIELD_EXTRA["meigujing_zichan"] = _e(pw="fetch_profile()['price'] / ['pb_ratio']",
                                     yf="info['bookValue']", conv="元/股",
                                     crit="比值≈1（tol 2%）", methods="G+X+I")
for k in ("guojia_gu", "faqiren_faren_gu", "faren_gu", "b_gu", "h_gu", "zhigong_gu",
          "liudong_zichan", "guding_zichan", "wuxing_zichan", "liudong_fuzhai", "changqi_fuzhai",
          "ziben_gongjijin", "zhuying_lirun", "yingshou_zhangkuan", "yingye_lirun", "touzi_shouyu",
          "jingying_xianjinliu", "zong_xianjinliu", "cunhuo", "lirun_zonghe", "shuihou_lirun", "weifen_lirun"):
    FIELD_EXTRA[k] = _e(pw="fetch_finance() 原始 RPT_DMSK_FN_* 字段（需按 EastMoney key 映射）",
                        yf="financials/balance_sheet/cashflow 对应行",
                        conv="协议 SCALE=10000 → 万股/万元", crit="比值≈1（tol 2%）+ 报告期对齐",
                        methods="G+X+I", note="外部字段名需逐项锁定，未锁定前按 X-待映射")
# 除权
for k in ("fenhong", "peigu", "songzhuangu", "peigujia", "suogu", "xingquanjia"):
    FIELD_EXTRA[k] = _e(pw="fetch_dividend()[bonus_per_share/assign_ratio/transfer_ratio]",
                        yf="actions.dividends / splits", conv="每10股 vs 每股口径待锁定",
                        crit="与分红公告逐条核对；category 分流", methods="G+M",
                        note="⚠️ 字典写「每10股」、模型注释写「每股」，口径需统一")
for k in ("qian_zongguben", "hou_zongguben", "panqian_liutong", "panhou_liutong"):
    FIELD_EXTRA[k] = _e(conv="万股（SCALE=10000）", crit="与 Xdxr category 2~10 自洽 + 公告抽检", methods="G+M")
FIELD_EXTRA["activity"] = _e(crit="除权事件类型枚举", methods="G+I")
FIELD_EXTRA["fenshu"] = _e(crit="分数/评级字段范围", methods="G+I")
# MAC 扩展
for k in ("big5", "mid5", "small5", "buy5", "sell5", "main_buy", "main_sell", "retail_buy", "retail_sell"):
    FIELD_EXTRA[k] = _e(pw="fetch_fund_flow()（口径不同，第三方为 EastMoney 主力/散户）",
                        yf="—", conv="元/手（依字段）",
                        crit="分类求和自洽 + 人工抽检；口径不同不强行比值", methods="G+I+M",
                        note="第三方资金流分类口径不同，只能定性交叉")
for k in ("matched", "unmatched"):
    FIELD_EXTRA[k] = _e(conv="竞价撮合量/未匹配量", crit="matched+unmatched 与快照自洽", methods="G+I+M")
FIELD_EXTRA["momentum"] = _e(crit="动量值范围 + 分时序列平滑性", methods="G+I")
for k in ("symbol_code", "symbol_market", "symbol_name", "symbol_price", "symbol_pre_close", "symbol_rise_speed"):
    FIELD_EXTRA[k] = _e(pw="—（板块领涨股，外部源无同构字段）", yf="—",
                        conv="160B 记录的后 80B", crit="与外部领涨股名称/价格人工抽检", methods="G+M")

# 一些字典里存在但上面没覆盖的字段，给保守默认
for k in DICT["fields"]:
    if k not in FIELD_EXTRA:
        FIELD_EXTRA[k] = _e(crit="范围/非空/与黄金样本一致", methods="G+I")

# --------------------------------------------------------------------------- #
# 黄金样本：命令 → 样本 / 输出字段
# --------------------------------------------------------------------------- #
golden_by_cmd: dict[str, list[str]] = defaultdict(list)
golden_fields_by_cmd: dict[str, set[str]] = defaultdict(set)
golden_fields: set[str] = set()
for s in MANIFEST["samples"]:
    golden_by_cmd[s["cmd"]].append(s["name"])
    p = ROOT / "tests/golden" / f"{s['name']}.expected.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else [data]
        keys: set[str] = set()
        for r in rows:
            if isinstance(r, dict):
                keys |= set(r)
        golden_fields_by_cmd[s["cmd"]] |= keys
        golden_fields |= keys

# --------------------------------------------------------------------------- #
# 输出模型字段
# --------------------------------------------------------------------------- #
spec = importlib.util.spec_from_file_location("_models", SRC / "pytdxdata/models/__init__.py")
models = importlib.util.module_from_spec(spec)
assert spec.loader
sys.modules["_models"] = models
spec.loader.exec_module(models)

MODEL_FIELDS: dict[str, list[str]] = {}


def model_fields(name: str) -> list[str]:
    if name in MODEL_FIELDS:
        return MODEL_FIELDS[name]
    obj = getattr(models, name, None)
    out: list[str] = []
    if obj is not None and hasattr(obj, "__dataclass_fields__"):
        out = list(obj.__dataclass_fields__)
    elif name == "MarketStat":
        out = ["up_count", "down_count", "flat_count", "total_count", "total_amount",
               "total_vol", "total_market_cap", "limit_up_count", "limit_down_count"]
    MODEL_FIELDS[name] = out
    return out


# --------------------------------------------------------------------------- #
# API 方法：签名 / 返回 / 输出模型 / 覆盖组合
# --------------------------------------------------------------------------- #
api_tree = ast.parse((SRC / "pytdxdata/api.py").read_text(encoding="utf-8"))
api_cls = next(n for n in api_tree.body if isinstance(n, ast.ClassDef) and n.name == "TdxData")
API: dict[str, dict[str, Any]] = {}
for m in api_cls.body:
    if not isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) or m.name.startswith("_"):
        continue
    sig = ast.unparse(m.args).replace("self, ", "").replace("self", "")
    ret = ast.unparse(m.returns) if m.returns else "—"
    doc = ast.get_docstring(m) or ""
    API[m.name] = {"sig": sig, "ret": ret, "doc": doc.strip().splitlines()[0] if doc.strip() else ""}

# method -> (output model or special, combos, channel, note)
API_META: dict[str, tuple[str, list[str], str, str]] = {
    "start": ("—", [], "all", "生命周期"),
    "close": ("—", [], "all", "生命周期"),
    "to_arrow": ("输入模型透传", list(COMBOS), "all", "导出：字段与输入一致"),
    "to_parquet": ("Path", list(COMBOS), "all", "导出：schema metadata=tdx.fields"),
    "get_universe": ("SecurityInfo", list(COMBOS), "std+ex", "北交所清单协议不支持"),
    "sync_decimal_points": ("dict[str,int]", ["A_STOCK"], "std", "统计值"),
    "decimal_point_status": ("dict", ["A_STOCK"], "local", "状态值"),
    "get_quotes": ("SecurityQuote", list(COMBOS), "std+mac+ex", "五档/字段位按通道不同"),
    "get_snapshot": ("SymbolSnapshot", ["A_STOCK"], "mac", "仅 A股"),
    "get_auction": ("AuctionItem", ["A_STOCK"], "mac", "仅 A股"),
    "get_capital_flow": ("CapitalFlow", ["A_STOCK"], "mac", "仅 A股"),
    "get_bars": ("SecurityBar", list(COMBOS), "std+mac+ex", "跨市场"),
    "get_indicators": ("IndicatorSet", ["A_STOCK", "HK_STOCK", "US_STOCK"], "mac+ex", "bars+指标序列"),
    "get_ticks": ("TransactionRecord", list(COMBOS), "mac+ex", "指数/基金语义不同"),
    "get_minutes": ("MinuteBar", list(COMBOS), "mac+ex", "美股跨日"),
    "get_xdxr": ("XdxrRecord", ["A_STOCK"], "std", "仅 A股"),
    "get_finance": ("FinanceRecord", ["A_STOCK"], "std", "仅 A股"),
    "get_price_limits": ("tuple[float|None,float|None]", ["A_STOCK", "A_CB"], "local", "本地计算"),
    "get_f10": ("list|str", ["A_STOCK"], "std", "文本"),
    "get_market_stat": ("MarketStat", ["A_STOCK"], "std", "全市场统计"),
    "get_unusual": ("UnusualItem", ["A_STOCK"], "mac", "仅 A股"),
    "get_server_info": ("ServerInfo", [], "mac", "全局"),
    "get_kline_offset": ("tuple[int,int]", ["A_STOCK"], "mac", "全局偏移"),
    "get_boards": ("BoardInfo", ["A_STOCK"], "mac", "板块"),
    "get_board_members": ("SecurityQuote", ["A_STOCK"], "mac", "板块成分"),
    "get_board_of": ("BelongBoard", ["A_STOCK"], "mac", "仅 A股"),
    "get_board_summary": ("dict", ["A_STOCK"], "mac", "派生统计"),
    "get_board_ranking": ("dict", ["A_STOCK"], "mac", "派生排行"),
    "get_board_change_ranking": ("dict", ["A_STOCK"], "mac", "派生排行"),
    "get_index_members": ("SecurityQuote", ["A_INDEX"], "mac", "指数成分"),
    "get_index_trade_stats": ("IndexTradeStats", ["A_INDEX"], "mac", "成分逐笔汇总"),
    "get_index_trade_stats_multi": ("IndexTradeStats", ["A_INDEX"], "mac", "多日汇总"),
    "get_file": ("bytes", [], "std+mac", "原始字节"),
    "get_block_parsed": ("TdxBlock", ["A_STOCK"], "file", "本地解析"),
    "get_industry_map": ("IndustryInfo", ["A_STOCK"], "file", "本地解析"),
    "get_financial_file_infos": ("FinancialFileInfo", ["A_STOCK"], "file", "本地解析"),
    "get_financial_records_parsed": ("FinancialRecord", ["A_STOCK"], "file", "本地解析"),
}
# 废弃别名 → 目标
ALIASES = {
    "get_kline": "get_bars", "get_kline_since": "get_bars", "get_kline_batch": "get_bars",
    "get_index_kline": "get_bars", "get_stock_kline_with_indicators": "get_indicators",
    "get_stock_quotes": "get_quotes", "get_stock_quotes_list": "get_board_members",
    "get_transactions": "get_ticks", "get_minute": "get_minutes", "get_minute_batch": "get_minutes",
    "get_chart_sampling": "get_minutes", "get_security_count": "get_universe",
    "get_security_list": "get_universe", "get_security_list_all": "get_universe",
    "get_financial_file_list": "get_financial_file_infos",
    "get_financial_records": "get_financial_records_parsed",
    "get_company_info_category": "get_f10", "get_company_info_content": "get_f10",
    "get_block_info": "get_file", "get_report_file": "get_file", "get_file_meta": "get_file",
    "download_file": "get_file", "get_board_list": "get_boards", "get_belong_board": "get_board_of",
    "get_symbol_info": "get_snapshot", "get_goods_list": "get_universe", "get_goods_count": "get_universe",
    "get_goods_quotes": "get_quotes", "get_goods_quotes_list": "get_quotes",
    "get_goods_chart_sampling": "get_minutes", "get_goods_tick_chart": "get_minutes",
    "get_goods_transaction": "get_ticks", "get_goods_transaction_all": "get_ticks",
}
for name, target in ALIASES.items():
    model, combos, chan, _ = API_META[target]
    API_META[name] = (model, combos, chan, f"废弃别名 → {target}")

# API 方法 → 底层 raw 方法名（用于继承黄金样本；一个 API 常跨多通道）
API_CMDS: dict[str, list[str]] = {
    "get_bars": ["get_security_bars", "get_index_bars", "mac_kline", "get_ex_instrument_bars"],
    "get_quotes": ["get_security_quotes", "mac_symbol_quotes", "get_ex_instrument_quote",
                   "mac_board_members_quotes"],
    "get_ticks": ["get_transaction_data", "get_history_transaction_data", "mac_transaction",
                  "get_ex_transaction_data", "get_ex_history_transaction_data"],
    "get_minutes": ["get_history_minute_time_data", "mac_tick_chart", "symbol_tick_chart",
                    "mac_chart_sampling"],
    "get_universe": ["get_security_count", "get_security_list", "get_ex_instrument_count",
                     "get_ex_instrument_info", "mac_goods_list", "get_markets"],
    "get_indicators": ["mac_kline", "get_security_bars"],
    "get_snapshot": ["mac_symbol_info"], "get_auction": ["mac_auction"],
    "get_capital_flow": ["mac_capital_flow"], "get_xdxr": ["get_xdxr_info"],
    "get_finance": ["get_finance_info"], "get_f10": ["get_company_info_category", "get_company_info_content"],
    "get_market_stat": ["get_security_quotes"], "get_unusual": ["mac_unusual"],
    "get_server_info": ["mac_server_info"], "get_kline_offset": ["mac_kline_offset"],
    "get_boards": ["mac_board_list"], "get_board_members": ["mac_board_members_quotes"],
    "get_board_of": ["mac_belong_board"], "get_index_members": ["mac_board_members_quotes"],
    "get_index_trade_stats": ["mac_transaction"], "get_index_trade_stats_multi": ["mac_transaction"],
    "get_file": ["get_block_info", "get_report_file", "mac_file_list", "mac_file_download"],
    "get_block_parsed": ["get_block_info", "get_block_info_meta"],
    "get_industry_map": ["get_report_file", "mac_file_list", "mac_file_download"],
    "get_financial_file_infos": ["get_report_file"],
    "get_financial_records_parsed": ["get_report_file", "mac_file_download"],
    "to_arrow": ["get_security_bars", "mac_kline", "get_security_quotes"],
    "to_parquet": ["get_security_bars", "mac_kline", "get_security_quotes"],
}

SPECIAL_FIELDS = {
    "to_arrow": ["<输入模型全部字段>"],
    "to_parquet": ["<path: 输出路径>"],
    "sync_decimal_points": ["prefixes", "codes", "mixed_prefixes", "stock"],
    "decimal_point_status": ["source", "stock", "mixed_prefixes", "syncing"],
    "get_price_limits": ["limit_down", "limit_up"],
    "get_f10": ["<目录: name/filename/length/start>", "<正文: str>"],
    "get_board_summary": ["member_count", "amount", "main_net_amount", "up_count", "down_count"],
    "get_board_ranking": ["board", "price", "rise_speed", "rank"],
    "get_board_change_ranking": ["board", "close", "change_pct", "rank"],
    "get_file": ["__bytes__"],
    "get_kline_offset": ["total", "returned"],
    "get_server_info": ["date", "last_trade_date", "sessions"],
    "start": ["<生命周期: 无输出字段>"],
    "close": ["<生命周期: 无输出字段>"],
    "get_file_meta": ["filename", "md5", "size", "offset", "flag"],
    "download_file": ["__bytes__"],
    "get_block_info": ["__bytes__"],
    "get_report_file": ["__bytes__"],
    "get_company_info_category": ["name", "filename", "length", "start"],
    "get_company_info_content": ["<正文: str>"],
    "get_security_count": ["<count: int>"],
    "get_goods_count": ["<count: int>"],
    "get_financial_file_list": ["<filename: str>"],
    "get_chart_sampling": ["<price 采样点: float>"],
    "get_goods_chart_sampling": ["<price 采样点: float>"],
    "get_kline_batch": ["<symbol: dict key>", "<SecurityBar 字段同 get_bars>"],
    "get_minute_batch": ["<symbol: dict key>", "<MinuteBar 字段同 get_minutes>"],
}
EXTRA_MODEL_FIELDS = {
    "IndicatorSet": ["symbol", "bars", "indicators"],
    "IndexTradeStats": ["index", "date", "member_count", "active_members", "trade_count_members",
                        "minutes", "total_volume", "total_trade_count", "total_amount",
                        "failed_members", "elapsed", "trade_count_available(属性)", "cumulative(方法)"],
    "FinancialFileInfo": ["filename", "hash", "filesize"],
    "IndustryInfo": ["code", "tdx_industry", "sw_industry"],
    "TdxBlock": ["name", "category", "count", "codes"],
}
for name, fs in EXTRA_MODEL_FIELDS.items():
    MODEL_FIELDS[name] = fs


def fields_for_api(name: str) -> list[str]:
    model = API_META[name][0]
    if name in SPECIAL_FIELDS:
        return SPECIAL_FIELDS[name]
    return model_fields(model)


# --------------------------------------------------------------------------- #
# 组装清单行
# --------------------------------------------------------------------------- #
def field_row(layer: str, iface: str, channel: str, sig: str, out: str,
              field: str, combos: list[str], samples: list[str], note: str = "") -> dict[str, str]:
    base = field if field in DICT["fields"] else {}
    meta = FIELD_EXTRA.get(field, _e())
    unit = base.get("unit", "—") if isinstance(base, dict) else "—"
    scale = base.get("scale", "—") if isinstance(base, dict) else "—"
    sem = base.get("semantics", "—") if isinstance(base, dict) else "—"
    methods = meta["methods"]
    if samples and "G" not in methods:
        methods = "G+" + methods
    if not samples:
        methods = methods.replace("G+", "").replace("G", "") or "I"
    if meta["pw"] == "—" and meta["yf"] == "—" and "X" in methods:
        methods = methods.replace("X+", "").replace("+X", "").replace("X", "") or "I"
    if "X" not in methods and (meta["pw"] != "—" or meta["yf"] != "—"):
        methods = methods + "+X"
    status = ("可离线回放" if "G" in methods and samples else "")
    if "X" in methods:
        status += ("；需外部源(当前未装)" if status else "需外部源(当前未装)")
    if not status:
        status = "不可外部核对" if "N" in methods else "仅自洽/人工"
    combos_text = "、".join(COMBOS[c] for c in combos) if combos else "全局/不适用"
    return {
        "层级": layer, "接口": iface, "通道": channel, "输入参数": sig,
        "输出类型": out, "输出字段": field, "单位": unit, "标度/换算": scale,
        "语义": sem, "适用市场品种": combos_text, "核对方法": methods,
        "对应字段(pywestockdata)": meta["pw"], "对应字段(yfinance)": meta["yf"],
        "换算说明": meta["conv"], "判据/容差": meta["crit"],
        "黄金样本": ", ".join(samples) if samples else "—",
        "状态": status, "备注": (meta["note"] + ("；" + note if note else "")).strip("；"),
    }


rows: list[dict[str, str]] = []
# raw 41 Cmd
for name, spec_ in COMMANDS.items():
    cmd = spec_.qualname
    samples = golden_by_cmd.get(cmd, [])
    fs = sorted(golden_fields_by_cmd.get(cmd, set()))
    if not fs:
        fs = ["<标量>" if cmd in ("GetSecurityCountCmd", "GetExInstrumentCountCmd")
              else "<bool>" if cmd == "ExSetupCmd"
              else "__bytes__" if cmd in ("GetBlockInfoCmd", "GetReportFileCmd", "MacFileDownloadCmd")
              else "<float序列>" if cmd == "MacChartSamplingCmd"
              else "value"]
    for f in fs:
        rows.append(field_row("raw", f"raw.{name}()", spec_.channel, spec_.signature,
                              cmd, f, list(COMBOS), samples))

# api 公开方法
for name, info in API.items():
    model, combos, chan, note = API_META[name]
    source_methods = API_CMDS.get(name)
    if source_methods is None:
        target = ALIASES.get(name)
        source_methods = API_CMDS.get(target, [target or name])
    samples: list[str] = []
    for spec_ in COMMANDS.values():
        if spec_.method in source_methods:
            samples += golden_by_cmd.get(spec_.qualname, [])
    for f in fields_for_api(name):
        rows.append(field_row("api", f"TdxData.{name}()", chan, info["sig"], model,
                              f, combos, sorted(set(samples)), note))

HEADERS = list(rows[0].keys())

# --------------------------------------------------------------------------- #
# 覆盖矩阵
# --------------------------------------------------------------------------- #
matrix_rows: list[list[str]] = []
for key, label in COMBOS.items():
    samples = sorted({s for s, cs in SAMPLE_COMBOS.items() if key in cs})
    ex = EX_MARKET_SUPPORT.get(key, "—")
    strength = EXTERNAL_STRENGTH.get(key, "无（外部源无对应品种/字段）")
    if key == "A_FUT":
        state = "仅商品列表(mac_goods)有样本；K线/报价/逐笔待补"
    elif samples:
        state = "已可离线回放；外部逐字段按上表强度执行"
    elif ex.startswith("未验证"):
        state = "未验证：需补黄金样本 + 交易所数据核对"
    elif ex != "—":
        state = "协议支持（ExMarket " + ex + "）但无黄金样本 → 待补"
    else:
        state = "未覆盖"
    matrix_rows.append([label, COMBO_APIS.get(key, "—"), ex, ", ".join(samples) or "—",
                        strength, state])

# --------------------------------------------------------------------------- #
# 字典层面的冲突 / 阻塞项（据实，不静默修正）
# --------------------------------------------------------------------------- #
ISSUES = [
    ("P0", "reconcile.py 外部源适配器与 pywestockdata 实际 API 不匹配",
     ("`_theirs_pywestsock()` 找 `get_daily` / `get_history`，而 pywestockdata 0.2.1 只导出 "
      "`fetch_kline`（async，返回 `[date, open, close, high, low, volume]`）、`fetch_quotes_batch`、"
      "`fetch_profile` 等。即使安装依赖，也会返回 `{}` → `unverifiable`，不会产出真实双侧对比。"),
     "改适配器：`asyncio.run(fetch_kline(...))` + 索引映射 + 单位换算；A股 amount 来自 quote（万元→元）。"),
    ("P0", "两个外部源本机均未安装",
     ("`reports/reconcile-sample.json`：pywestockdata=false、yfinance=false，2 项 `unverifiable`，"
      "0 未解释差异不等于“已核过”。"),
     "在独立环境 `uv pip install pywestockdata yfinance` 后重跑每日 job；不进 PR CI。"),
    ("P1", "字典 `trade` 语义与 EX K线冲突",
     ("dictionary.json 定义 `trade`=「逐笔成交价」；但 `GetExInstrumentBarsCmd` 用 `trade` 装成交量，"
      "API 层映射成 `SecurityBar.vol`。"),
     "拆成 `trade_price` / `bar_volume`，或在字典里按命令标注 context。"),
    ("P1", "字典价格/金额单位写死 CNY，未覆盖 EX 港美股",
     "`price`/`open`/`high`/`low`/`close`/`amount` 的 unit 均为 CNY；实际港股 HKD、美股 USD。",
     "unit 改为 `CNY|HKD|USD`，并按 market 写换算规则。"),
    ("P1", "`gudong_renshu` 的 verifiable_by 不成立",
     "字典写 pywestockdata 可核；实际 `fetch_shareholder()` 只返回十大股东，没有股东总数。",
     "改为 `[]`，或补公告/其它数据源。"),
    ("P1", "`fenhong` 每10股 / 每股口径不统一",
     "字典写「分红(每10股)」，`XdxrRecord.fenhong` 注释写「每股分红」。",
     "锁定一个口径并在两边同步（含 pywestockdata `bonus_per_share` 换算）。"),
    ("P2", "黄金样本未覆盖美股 / 港股基金 / 指数 / 期货K线 / 全部期权",
     ("45 样本中 EX 只有港股主板（market=31）+ 期货商品列表（market=30）；美股 74、期权 7/8/9/24/26、"
      "港股基金 49、指数 27/62 都没有样本。"),
     "按覆盖矩阵逐格补录 `.bin/.req/.expected.json`，纳入 91 项 golden replay。"),
    ("P2", "外部源无五档/逐笔/板块/持仓/结算/server_time",
     "pywestockdata 港美股盘口为 None；yfinance 无逐笔/持仓/结算/板块。",
     "这些字段只能用 G+I+M，报告里保持 `unverifiable`，不要伪造数值。"),
    ("P2", "同名字段 `fields` 语义碰撞",
     "字典把 `fields` 定义为报价的「协议原始字段位」；`FinancialRecord.fields` 是历史财报原始 float 列表。",
     "按接口给字段加 context，或拆成 `quote_fields` / `finance_fields`。"),
]

# --------------------------------------------------------------------------- #
# 输出 Markdown
# --------------------------------------------------------------------------- #
def md_escape(s: str) -> str:
    # 方括号必须转义：mkdocs_autorefs 会把 `fetch_kline()[0]` 当交叉引用
    return (str(s).replace("|", "\\|").replace("\n", " ")
            .replace("[", "\\[").replace("]", "\\]"))


md: list[str] = []
md.append("# 全接口逐字段核对清单（pytdxdata 1.0）\n")
md.append("> 本清单是**待执行核对项**，不是「已通过」报告。状态列只说明该字段**可用哪种手段核**，"
          "不代表已经核过。当前真实进度：45 个黄金样本 / 41 Cmd 离线回放全绿；外部对账 0 未解释差异"
          "但 2 项 `unverifiable`（两个外部源本机未安装）。\n")
md.append("生成方式：`python scripts/build_field_checklist.py`。机器可读版本：`reports/field-checklist.csv`；"
          "可筛选版本：`reports/field-checklist.html`。\n")
md.append(f"清单规模：raw 41 Cmd + TdxData {len(API)} 个公开方法，共 **{len(rows)}** 个逐字段核对项；"
          f"字段字典 {len(DICT['fields'])} 字段 / {len(DICT['conventions'])} 条约定；"
          f"黄金样本 {MANIFEST['count']} 个。\n")

md.append("\n## 一、核对方法与判据\n")
md.append("| 代号 | 方法 | 说明 |\n|---|---|---|\n")
for k, v in METHODS.items():
    md.append(f"| `{k}` | {v.split('：')[0]} | {v} |\n")
md.append("\n数值默认容差 **0.5%**（`scripts/reconcile.py::TOLERANCE`）；复权/报告期口径差 **2%**；"
          "量纲验收用比值 1.0（股票 Σ分时/日线=0.01、可转债=1.0、港股主板 amount/(close×vol)=100）。"
          "退出码：0=无未解释差异、2=有差异、1=运行错误。\n")

md.append("\n## 二、市场 × 品种覆盖矩阵（18 格）\n")
md.append("| 市场·品种 | 可用接口 | EX 市场号 | 黄金样本 | 外部源强度 | 状态 |\n|---|---|---|---|---|---|\n")
for r in matrix_rows:
    md.append("| " + " | ".join(md_escape(x) for x in r) + " |\n")

md.append("\n## 三、执行前必须先处理的阻塞项\n")
md.append("| 级别 | 问题 | 证据 | 处理建议 |\n|---|---|---|---|\n")
for lvl, title, evidence, fix in ISSUES:
    md.append(f"| {lvl} | {md_escape(title)} | {md_escape(evidence)} | {md_escape(fix)} |\n")

md.append("\n## 四、字段值两侧对照总表（字典全字段）\n")
md.append("「我方」= pytdxdata；「对方」= pywestockdata / yfinance。**单位与口径必须先对齐再比值**。\n")
md.append("| 字段 | 我方单位/标度 | 对方字段(pywestockdata) | 对方字段(yfinance) | 换算 | 核对方法 | 判据/容差 | 备注 |\n|---|---|---|---|---|---|---|---|\n")
for k, d in DICT["fields"].items():
    e = FIELD_EXTRA[k]
    methods = e["methods"]
    if k in golden_fields and "G" not in methods:
        methods = "G+" + methods
    if e["pw"] == "—" and e["yf"] == "—":
        methods = methods.replace("X+", "").replace("+X", "").replace("X", "") or "I"
    md.append("| " + " | ".join(md_escape(x) for x in [
        k, f"{d['unit']} / {d['scale']}", e["pw"], e["yf"], e["conv"], methods,
        e["crit"], e["note"]]) + " |\n")

md.append("\n## 五、逐接口逐字段清单\n")
md.append("每个接口的**输入参数**对所有字段一致，故在每个字段行重复列出，便于单独筛选。\n")
for layer in ("raw", "api"):
    md.append(f"\n### {'RAW 直通层（41 Cmd）' if layer == 'raw' else 'TdxData 聚合层（全部公开方法）'}\n")
    group: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        if r["层级"] == layer:
            group[r["接口"]].append(r)
    for iface, items in group.items():
        md.append(f"\n#### `{iface}` — {items[0]['输入参数']} → {items[0]['输出类型']}"
                  f"（{items[0]['通道']}；{items[0]['适用市场品种']}）\n")
        md.append("| 输出字段 | 单位 | 核对方法 | 对应字段(pywestockdata) | 对应字段(yfinance) | 换算/判据 | 黄金样本 | 状态 |\n|---|---|---|---|---|---|---|---|\n")
        for r in items:
            md.append("| " + " | ".join(md_escape(r[x]) for x in (
                "输出字段", "单位", "核对方法", "对应字段(pywestockdata)", "对应字段(yfinance)",
                "换算说明", "黄金样本", "状态")) + " |\n")

md.append("\n## 六、已知边界\n")
md.append("- `X` 只在外部源实际安装且同口径时生效；缺依赖/缺返回一律标 `unverifiable`，不视为通过。\n")
md.append("- raw 层无分页，80 只/请求是协议硬上限；核对批量接口时须显式切片。\n")
md.append("- EX 期货/期权 `amount` 恒 0 是协议槽位限制；`settle`/`position` 只在日线有值。\n")
md.append("- 黄金样本固定日期 2026-11-26/27，重放是字节级确定性的；外部逐字段需每日 job 重跑。\n")

MD_PATH = ROOT / "docs/internals/FIELD-CHECKLIST.md"
CSV_PATH = ROOT / "reports/field-checklist.csv"
HTML_PATH = ROOT / "reports/field-checklist.html"
MD_PATH.write_text("".join(md), encoding="utf-8")

with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=HEADERS)
    w.writeheader()
    w.writerows(rows)

# --------------------------------------------------------------------------- #
# 输出 HTML（零依赖，可筛选）
# --------------------------------------------------------------------------- #
payload = json.dumps({"rows": rows, "headers": HEADERS, "methods": METHODS,
                      "combos": COMBOS, "issues": ISSUES}, ensure_ascii=False)
html_doc = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>pytdxdata 全接口逐字段核对清单</title>
<style>
:root{--bg:#f7f8fa;--fg:#1f2329;--line:#e5e6eb;--card:#fff;--accent:#1664ff;--muted:#646a73}
*{box-sizing:border-box}body{margin:0;padding:24px;background:var(--bg);color:var(--fg);
font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;font-size:13px}
h1{font-size:22px;margin:0 0 6px}h2{font-size:16px;margin:28px 0 10px}
p.note{color:var(--muted);line-height:1.7}
.controls{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0;position:sticky;top:0;background:var(--bg);padding:10px 0;z-index:2}
select,input{padding:6px 9px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg)}
input{flex:1;min-width:220px}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:12px}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{position:sticky;top:54px;background:#eef2ff;z-index:1;white-space:nowrap}
tr:nth-child(even) td{background:#fafbfc}
.count{color:var(--muted);margin-left:8px}
.tag{display:inline-block;padding:1px 5px;border-radius:4px;background:#e8f3ff;color:#1664ff;margin-right:3px}
.tag.N{background:#fff1e8;color:#d25f00}.tag.M{background:#f0eaff;color:#722ed1}
code{font-family:Consolas,monospace;color:#096dd9}
.issues td{font-size:12px}
</style></head><body>
<h1>pytdxdata 全接口逐字段核对清单</h1>
<p class="note">这是<b>待执行核对项</b>，不是「已通过」报告。G=黄金样本回放 / X=外部源逐字段 / I=内部自洽 / M=人工抽检 / N=不可核对。
当前外部源本机未安装，所有 X 项均标「需外部源(当前未装)」。</p>
<div class="controls">
<select id="layer"><option value="">全部层级</option><option>raw</option><option>api</option></select>
<select id="market"><option value="">全部市场品种</option></select>
<select id="method"><option value="">全部核对方法</option></select>
<select id="status"><option value="">全部状态</option></select>
<input id="q" placeholder="搜索接口 / 字段 / 对应字段…">
<span class="count" id="count"></span>
</div>
<table id="tbl"><thead></thead><tbody></tbody></table>
<h2>执行前阻塞项</h2><table class="issues" id="issues"><thead><tr><th>级别</th><th>问题</th><th>证据</th><th>建议</th></tr></thead><tbody></tbody></table>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const cols=['层级','接口','通道','输入参数','输出类型','输出字段','单位','核对方法','对应字段(pywestockdata)','对应字段(yfinance)','判据/容差','黄金样本','状态'];
document.querySelector('#tbl thead').innerHTML='<tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr>';
const tb=document.querySelector('#tbl tbody');
for(const [k,v] of Object.entries(D.combos)){const o=document.createElement('option');o.value=v;o.textContent=v;document.getElementById('market').appendChild(o)}
const filters={layer:document.getElementById('layer'),market:document.getElementById('market'),method:document.getElementById('method'),status:document.getElementById('status'),q:document.getElementById('q')};
const statuses=[...new Set(D.rows.map(r=>r['状态']))].sort();
for(const s of statuses){const o=document.createElement('option');o.value=s;o.textContent=s;filters.status.appendChild(o)}
function render(){
 const f=Object.fromEntries(Object.entries(filters).map(([k,v])=>[k,v.value.trim()]));
 const rows=D.rows.filter(r=>{
  if(f.layer&&r['层级']!==f.layer)return false;
  if(f.market&&!r['适用市场品种'].includes(f.market))return false;
  if(f.method&&!r['核对方法'].includes(f.method))return false;
  if(f.status&&r['状态']!==f.status)return false;
  if(f.q){const s=JSON.stringify(r).toLowerCase();if(!s.includes(f.q.toLowerCase()))return false}
  return true;
 });
 tb.innerHTML=rows.map(r=>'<tr>'+cols.map(c=>{
   let v=esc(r[c]);
   if(c==='核对方法')v=v.split('+').map(x=>'<span class="tag '+x+'">'+x+'</span>').join('');
   if(c==='接口'||c==='输出字段')v='<code>'+v+'</code>';
   return '<td>'+v+'</td>';
 }).join('')+'</tr>').join('');
 document.getElementById('count').textContent=rows.length+' / '+D.rows.length+' 项';
}
Object.values(filters).forEach(e=>e.addEventListener('input',render));
document.querySelector('#issues tbody').innerHTML=D.issues.map(i=>'<tr>'+i.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('');
render();
</script></body></html>
""".replace("__DATA__", payload)
HTML_PATH.write_text(html_doc, encoding="utf-8")

print(f"[OK] {MD_PATH.relative_to(ROOT)}")
print(f"[OK] {CSV_PATH.relative_to(ROOT)} ({len(rows)} rows)")
print(f"[OK] {HTML_PATH.relative_to(ROOT)}")
