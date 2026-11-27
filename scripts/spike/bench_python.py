"""M0 spike：Python 侧基准（与 rust/tdxd-bench 对照）。

用法：
  python scripts/spike/bench_python.py parse  [iters]
  python scripts/spike/bench_python.py fetch  [conns]
"""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
SP = Path("E:/tmp/pytdx-spike")


def bench_parse(iters: int) -> None:
    from pytdxdata.protocol.commands.quotes import GetSecurityQuotesCmd

    body = (SP / "body.bin").read_bytes()
    cmd = GetSecurityQuotesCmd.__new__(GetSecurityQuotesCmd)  # 只用 parse_response
    rows = cmd.parse_response(body)
    print(f"rows_per_parse={len(rows)}")
    t0 = time.perf_counter()
    sink = 0
    for _ in range(iters):
        sink += len(cmd.parse_response(body))
    el = time.perf_counter() - t0
    print(f"iters={iters} total_rows={sink} elapsed_ms={el*1e3:.3f} "
          f"us_per_parse={el*1e6/iters:.2f} rows_per_sec={sink/el:.0f}")


async def bench_fetch(n_conns: int) -> None:
    from pytdxdata import TdxData

    lines = (SP / "codes.txt").read_text(encoding="utf-8").splitlines()
    stocks = [(int(l.split(",")[0]), l.split(",")[1]) for l in lines if l.strip()]
    host_line = (SP / "host.txt").read_text(encoding="utf-8").split()
    host = host_line[0]

    t_start = time.perf_counter()
    # 与 Rust 对齐：同一台主机、同样连接数、不做预热
    td = TdxData(cache_dir=None, standard_servers=[host], pool_min=0,
                 pool_max=n_conns, std_pool_cap=n_conns)
    await td.start()
    t_ready = time.perf_counter()
    qs = await td.get_quotes([f"{'sh' if m == 1 else 'sz'}{c}" for m, c in stocks])
    t_done = time.perf_counter()
    await td.close()
    print(f"host={host} rows={len(qs)} conns={n_conns} "
          f"ready_ms={(t_ready-t_start)*1e3:.1f} fetch_ms={(t_done-t_ready)*1e3:.1f} "
          f"total_ms={(t_done-t_start)*1e3:.1f} (含对象构造)")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "parse"
    if mode == "parse":
        bench_parse(int(sys.argv[2]) if len(sys.argv) > 2 else 1000)
    else:
        asyncio.run(bench_fetch(int(sys.argv[2]) if len(sys.argv) > 2 else 12))
