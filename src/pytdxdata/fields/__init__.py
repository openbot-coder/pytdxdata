"""机器可读字段字典（1.0 新增）。

字段的 ``unit`` / ``scale`` / ``semantics`` 只在这份 JSON 里定义一次：

* Python 侧 :func:`load` / :func:`field_info` / :func:`parquet_metadata` 读它；
* Rust 侧 ``tdx-format`` 通过 ``include_str!`` 编译期嵌入**同一文件**，
  parquet schema 的 ``tdx.fields`` metadata 由此生成 —— 不存在两处手写字典漂移。

``verifiable_by`` 列出能对账的外部源（``pywestockdata`` / ``yfinance``）；空列表表示
第三方源无此字段，只能走黄金样本 + 通达信客户端人工抽检，对账报告里显式标为
``unverifiable``，不伪装成「核过」。
"""
from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

__all__ = [
    "DICTIONARY_PATH",
    "load",
    "field_info",
    "parquet_metadata",
    "reconciliation_matrix",
    "conventions",
]

DICTIONARY_PATH = Path(__file__).with_name("dictionary.json")


@functools.lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    """返回字段字典（进程内缓存）。修改 JSON 后需重启进程。"""
    with DICTIONARY_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def field_info(name: str) -> dict[str, Any] | None:
    """单字段定义；未收录返回 ``None``。"""
    return load()["fields"].get(name)


def parquet_metadata(cmd: str) -> dict[str, Any]:
    """与 ``tdx-format`` 写出的 ``tdx.fields`` metadata 同形（字段→三元组）。"""
    base = {
        name: {k: v for k, v in info.items() if k in ("unit", "scale", "semantics")}
        for name, info in load()["fields"].items()
    }
    # K线命令额外标注「时间戳=周期结束时刻」，与 Rust 侧 cmd 条件分支一致。
    if "Kline" in cmd or "Bars" in cmd:
        base["close"] = {
            "unit": "CNY",
            "scale": "decimal_point",
            "semantics": "收盘；K线时间戳是周期结束时刻",
        }
    return base


def reconciliation_matrix() -> list[dict[str, str]]:
    """第三方对账覆盖矩阵（不可核对的域显式标注）。"""
    return load()["reconciliation"]["matrix"]


def conventions() -> list[dict[str, Any]]:
    """语义陷阱规则清单。"""
    return load()["conventions"]
