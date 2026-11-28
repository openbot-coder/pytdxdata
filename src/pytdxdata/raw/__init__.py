"""基础协议层入口：41 Cmd 1:1 直通，无缓存/重试/聚合。"""
from .session import COMMANDS, CommandSpec, TdxSession

__all__ = ["TdxSession", "COMMANDS", "CommandSpec"]
