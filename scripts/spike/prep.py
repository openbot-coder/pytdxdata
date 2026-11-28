"""M0 spike：生成基准数据（codes.txt + 原始响应 body.bin）。

用法：python scripts/spike/prep.py
输出：E:/tmp/pytdx-spike/codes.txt / body.bin / host.txt
"""
import asyncio
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

OUT = Path("E:/tmp/pytdx-spike")
OUT.mkdir(parents=True, exist_ok=True)


async def main() -> None:
    from pytdxdata import TdxData

    t0 = time.perf_counter()
    async with TdxData(cache_dir=None) as td:
        uni = await td.get_universe("all")
        stocks = [(s.market, s.code) for s in uni if s.market in (0, 1)]
        host = td._std_pool.servers[0] if td._std_pool.servers else ""
        print(f"universe={len(uni)} stocks={len(stocks)} in {time.perf_counter()-t0:.2f}s")
        print(f"host={host}")

    (OUT / "codes.txt").write_text(
        "\n".join(f"{m},{c}" for m, c in stocks), encoding="utf-8")
    (OUT / "host.txt").write_text(f"{host}\n7709\n", encoding="utf-8")
    print(f"codes.txt -> {len(stocks)} 行")

    # 抓一份原始响应 body（80 只）给两边做解析吞吐对照
    body = await fetch_raw_body(host, stocks[:80])
    (OUT / "body.bin").write_bytes(body)
    print(f"body.bin -> {len(body)} bytes")


async def fetch_raw_body(host: str, stocks: list[tuple[int, str]]):
    from pytdxdata.protocol.commands.base import BaseCommand  # noqa: F401
    from pytdxdata.protocol.commands.quotes import GetSecurityQuotesCmd
    from pytdxdata.protocol.commands.setup import SETUP_COMMANDS

    reader, writer = await asyncio.open_connection(host, 7709)
    try:
        for cmd in SETUP_COMMANDS:
            writer.write(cmd)
            await writer.drain()
            hdr = await reader.readexactly(16)
            zipsize = struct.unpack_from("<H", hdr, 12)[0]
            if zipsize:
                await reader.readexactly(zipsize)
        req = GetSecurityQuotesCmd(stocks).build_request()
        writer.write(req)
        await writer.drain()
        hdr = await reader.readexactly(16)
        zipsize, unzipsize = struct.unpack_from("<HH", hdr, 12)
        raw = await reader.readexactly(zipsize)
        if zipsize != unzipsize:
            import zlib
            raw = zlib.decompress(raw)
        return raw
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())
