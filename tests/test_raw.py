"""raw 基础协议层回归：41 Cmd 1:1 直通、通道路由、无缓存/无重试语义。

全程 mock 连接，不连公网。
"""
from __future__ import annotations

import ast
import inspect
import pathlib
from unittest import mock

import pytest

from pytdxdata.protocol.commands.base import BaseCommand
from pytdxdata.raw import COMMANDS, TdxSession


class _FakeConn:
    def __init__(self, result=None, fail=False):
        self.calls: list[BaseCommand] = []
        self.result = result
        self.fail = fail
        self.closed = False

    async def execute(self, cmd):
        self.calls.append(cmd)
        if self.fail:
            raise ConnectionError("模拟断连")
        return self.result if self.result is not None else type(cmd).__name__

    async def close(self):
        self.closed = True


@pytest.fixture
def session():
    s = TdxSession(_FakeConn(), _FakeConn(), _FakeConn())
    return s


def test_registry_has_41_commands():
    assert len(COMMANDS) == 41
    assert len({spec.qualname for spec in COMMANDS.values()}) == 41
    assert set(COMMANDS) == {f.name for f in _raw_methods()}


def _raw_methods():
    src = pathlib.Path(__file__).resolve().parent.parent / "src" / "pytdxdata" / "raw" / "session.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "TdxSession":
            return [
                item for item in node.body
                if isinstance(item, ast.AsyncFunctionDef) and not item.name.startswith("_")
                and item.name not in ("execute", "close", "connect")
            ]
    raise AssertionError("找不到 TdxSession")


def test_every_raw_method_is_async_and_matches_registry_signature():
    for method in _raw_methods():
        fn = getattr(TdxSession, method.name)
        assert inspect.iscoroutinefunction(fn), method.name
        spec = COMMANDS[method.name]
        params = list(inspect.signature(fn).parameters)
        assert params[0] == "self"
        # 注册表签名里的参数名都出现在方法签名里
        sig_tree = ast.parse(f"def f{spec.signature}: pass").body[0]
        expected = [a.arg for a in sig_tree.args.posonlyargs + sig_tree.args.args + sig_tree.args.kwonlyargs]
        assert expected == params[1:], (method.name, expected, params[1:])


@pytest.mark.parametrize("method,args,channel", [
    ("get_security_quotes", ([(1, "600000")],), "std"),
    ("get_security_bars", (1, "600000", 4, 0, 100), "std"),
    ("mac_kline", (1, "600000", 4, 0, 0, 100, 1), "mac"),
    ("get_history_minute_time_data", (1, "600000", 20261126), "std"),
    ("get_ex_instrument_bars", (31, "00700", 0, 0, 100), "ex"),
    ("mac_board_list", (), "mac"),
    ("ex_setup", (), "ex"),
])
async def test_method_routes_to_channel(session, method, args, channel):
    result = await getattr(session, method)(*args)
    conns = {"std": session._std, "mac": session._mac, "ex": session._ex}
    assert len(conns[channel].calls) == 1
    assert type(conns[channel].calls[0]).__name__ == COMMANDS[method].qualname
    for other, conn in conns.items():
        if other != channel:
            assert not conn.calls
    assert result == COMMANDS[method].qualname


async def test_execute_accepts_arbitrary_command_and_explicit_channel(session):
    from pytdxdata.protocol.commands.security_list import GetSecurityCountCmd
    cmd = GetSecurityCountCmd(1)
    assert await session.execute(cmd) == "GetSecurityCountCmd"
    assert session._std.calls == [cmd]
    assert await session.execute(cmd, channel="mac") == "GetSecurityCountCmd"
    assert session._mac.calls == [cmd]


async def test_no_retry_on_failure(session):
    """raw 核心语义：失败就抛，不换连接重试。"""
    session._std.fail = True
    from pytdxdata.protocol.commands.security_list import GetSecurityCountCmd
    with pytest.raises(ConnectionError):
        await session.execute(GetSecurityCountCmd(1))
    assert len(session._std.calls) == 1  # 只调一次


async def test_close_all(session):
    await session.close()
    assert session._std.closed and session._mac.closed and session._ex.closed


async def test_unknown_command_requires_channel(session):
    class MyCmd(BaseCommand[int]):
        def build_request(self):
            return b""

        def parse_response(self, body):
            return 1

    with pytest.raises(ValueError, match="显式传 channel"):
        await session.execute(MyCmd())
    assert await session.execute(MyCmd(), channel="std") == "MyCmd"
