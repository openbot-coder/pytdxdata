"""握手命令原始字节（连接建立后必须按序发送并丢弃响应）。

2026-12-22 实测：SETUP_CMD3（0x1899，GBK「招商证券金钻」伪登录）已被服务器
降级处理——发送后标准通道数据命令（0x05053E 五档报价 / 0x010C K线）返回空壳，
``get_market_stat()`` 静默全 0（见 issue #22 与 reports/fix-plan-setup3.md）。
因此握手只发 CMD1+CMD2；CMD3 常量保留备查，勿再加入 SETUP_COMMANDS。
"""
from __future__ import annotations

SETUP_CMD1 = bytes.fromhex("0c0218930001030003000d0001")
SETUP_CMD2 = bytes.fromhex("0c0218940001030003000d0002")
# 已废弃（服务器降级，勿启用）：伪登录「招商证券金钻」，会使 std 数据命令全灭。
SETUP_CMD3 = bytes.fromhex(
    "0c031899000120002000db0fd5d0c9ccd6a4a8af0000008fc22540130000d500c9ccbdf0d7ea00000002"
)
SETUP_COMMANDS: tuple[bytes, ...] = (SETUP_CMD1, SETUP_CMD2)
