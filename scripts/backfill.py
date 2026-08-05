#!/usr/bin/env python3
# =============================================================================
# Global Market Relay Pulse - 历史数据回填脚本 (Task 3.1)
# =============================================================================
"""历史数据回填：拉取 symbol_mapping 中标的的近 N 天日线数据并写入 DuckDB。

用法：
    python scripts/backfill.py                     # 默认回填近 365 天全部标的
    python scripts/backfill.py --days 180          # 回填近 180 天
    python scripts/backfill.py --symbols HK.HSI FX.USDCNH   # 仅指定标的
    python scripts/backfill.py --db ./data/backfill.db

说明：
- 通过 repository.fetch_ohlcv（统一入口 + 缓存 + 故障转移），不直接触碰 Provider
- 写入走 UPSERT 语义（重复运行幂等，覆盖更新）
- 本脚本是唯一允许真实网络请求的一次性代码（test-plan.md 第 1 节）
"""
import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

# 允许从项目根目录直接运行（scripts/ 的上级是项目根）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.providers.base import Freq, load_symbol_mapping  # noqa: E402
from src.storage.duckdb_store import DuckDBStore  # noqa: E402
from src.sync.repository import DataStatus, fetch_ohlcv  # noqa: E402

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("backfill")


def backfill_all(
    symbols: list[str],
    start: datetime,
    end: datetime,
    db_path: str = "./data/cache.db",
    fetch_fn: Optional[Callable] = None,
) -> dict:
    """回填指定标的历史日线到 DuckDB。

    Args:
        symbols: 统一代码列表
        start / end: UTC 时间范围（闭区间）
        db_path: DuckDB 文件路径
        fetch_fn: 可注入的数据获取函数（测试用），默认 repository.fetch_ohlcv

    Returns:
        {symbol: (row_count, status)} 统计结果
    """
    fetch = fetch_fn or fetch_ohlcv
    store = DuckDBStore(db_path=db_path)
    results: dict = {}
    try:
        for symbol in symbols:
            try:
                df, status = fetch(symbol, start, end, Freq.DAILY)
                n = store.upsert_ohlcv_df(df) if not df.empty else 0
                results[symbol] = (n, status.value if hasattr(status, "value") else str(status))
                logger.info("%s: %d rows, status=%s", symbol, n, results[symbol][1])
            except Exception as e:
                results[symbol] = (0, f"ERROR: {e}")
                logger.warning("%s 回填失败: %s", symbol, e)
    finally:
        store.close()
    return results


def _all_symbols() -> list[str]:
    mapping = load_symbol_mapping()
    return [entry["unified_symbol"] for entry in mapping["symbols"]]


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="历史数据回填（近 N 天日线写入 DuckDB）")
    parser.add_argument("--days", type=int, default=365, help="回填天数（默认 365）")
    parser.add_argument("--symbols", nargs="*", help="指定统一代码（默认全部）")
    parser.add_argument("--db", default="./data/cache.db", help="DuckDB 路径（默认 ./data/cache.db）")
    args = parser.parse_args(argv)

    symbols = args.symbols or _all_symbols()
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)

    print(f"回填 {len(symbols)} 个标的：{start.date()} ~ {end.date()}")
    results = backfill_all(symbols, start, end, db_path=args.db)

    total = 0
    for symbol, (n, status) in results.items():
        print(f"  {symbol}: {n} 行 (status={status})")
        if isinstance(n, int):
            total += n
    print(f"合计写入 {total} 行 -> {args.db}")

    failed = [s for s, (n, st) in results.items() if n == 0]
    if failed:
        print(f"⚠️ {len(failed)} 个标的无数据: {failed}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
