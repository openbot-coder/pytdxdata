"""内部：Rust ``_core`` 扩展的可选加载层。

1.0 的 wheel 带编译扩展；源码安装 / 纯 Python 回退场景下扩展缺失，
上层必须能继续工作。本模块是**唯一**允许 import ``_core`` 的地方，
业务代码只依赖这里暴露的稳定函数。

公开 API 不变：``pytdxdata._core`` 不是积木对外的入口。
"""
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

try:  # pragma: no cover - 取决于安装形态
    from . import _core as _rust
except ImportError:  # pragma: no cover
    _rust = None  # type: ignore[assignment]

HAS_NATIVE = _rust is not None

_DICT_PATH = Path(__file__).resolve().parent / "fields" / "dictionary.json"


class NativeUnavailable(RuntimeError):
    """当前安装未包含 Rust 扩展（源码安装或未编译 wheel）。"""


def require_native() -> Any:
    """返回已加载的 Rust 模块；不可用时抛出带处置提示的错误。"""
    if _rust is None:
        raise NativeUnavailable(
            "当前 pytdxdata 安装不含 Rust _core 扩展。"
            "请用 `pip install pytdxdata==1.0.0` 安装官方 wheel，"
            "或从源码构建时安装 maturin 并执行 `maturin develop --release`。"
        )
    return _rust


def field_dictionary() -> dict[str, Any]:
    """字段字典；扩展不可用时直接读随包分发的 JSON（单一真源）。"""
    if _rust is not None:
        return json.loads(_rust.field_dictionary())
    return json.loads(_DICT_PATH.read_text(encoding="utf-8"))


def parquet_schema_version() -> str:
    if _rust is not None:
        return str(_rust.parquet_schema_version())
    return "1.0.0"


def build_info() -> str:
    if _rust is not None:
        return str(_rust.build_info())
    return "pure-python fallback (no _core extension)"


def rows_to_json(data: object) -> str:
    """把 dataclass / dict 组成的行序列转成 Rust 侧接受的 JSON 数组。"""
    rows = data if isinstance(data, list) else [data]
    payload: list[dict[str, Any]] = []
    for row in rows:
        if is_dataclass(row) and not isinstance(row, type):
            payload.append(asdict(row))
        elif isinstance(row, dict):
            payload.append(row)
        else:
            raise TypeError(f"parquet 行必须是 dataclass 或 dict，收到 {type(row).__name__}")
    # datetime/date 等非 JSON 类型统一转字符串，Rust 侧按 Utf8 列处理
    return json.dumps(payload, ensure_ascii=False, default=str)


def to_parquet(data: object, path: str | Path, *, cmd: str) -> int:
    """用 Rust ``tdx-format`` 写 parquet，返回行数。扩展缺失时抛 ``NativeUnavailable``。"""
    core = require_native()
    return int(core.to_parquet(cmd, rows_to_json(data), str(path)))


__all__ = [
    "HAS_NATIVE",
    "NativeUnavailable",
    "build_info",
    "field_dictionary",
    "parquet_schema_version",
    "require_native",
    "rows_to_json",
    "to_parquet",
]
