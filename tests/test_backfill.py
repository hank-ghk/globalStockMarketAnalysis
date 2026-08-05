"""Task 3.1: 回填脚本逻辑测试（mock 数据源，不依赖真实网络）。

验收标准：运行后 SELECT COUNT(*) FROM ohlcv 非零（由人工真实运行验证，
本测试验证脚本的遍历/写入/错误处理逻辑）。
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from scripts.backfill import backfill_all, main


def utc(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


def make_df(symbol, n=5, start_day=utc(2024, 1, 2)):
    rows = []
    for i in range(n):
        rows.append({
            "symbol": symbol, "dt": start_day + timedelta(days=i),
            "open_": 100.0 + i, "high": 101.0 + i, "low": 99.0 + i,
            "close": 100.5 + i, "close_adj": 100.5 + i,
            "volume": 1e6, "freq": "1d", "source": "test", "flag": None,
        })
    return pd.DataFrame(rows)


def test_backfill_writes_rows(tmp_path):
    """验收：回填后 DuckDB 中 ohlcv 表行数非零。"""
    db = str(tmp_path / "backfill.db")

    def fake_fetch(symbol, start, end, freq):
        return make_df(symbol), "OK"

    results = backfill_all(
        ["CN.SH000001", "HK.HSI"],
        utc(2024, 1, 1), utc(2024, 1, 31),
        db_path=db, fetch_fn=fake_fetch,
    )
    assert results["CN.SH000001"][0] == 5
    assert results["HK.HSI"][0] == 5

    # 验收标准：SELECT COUNT(*) 非零
    from src.storage.duckdb_store import DuckDBStore
    store = DuckDBStore(db_path=db)
    count = store.conn.execute("SELECT COUNT(*) FROM ohlcv").fetchone()[0]
    store.close()
    assert count == 10


def test_backfill_is_idempotent(tmp_path):
    """UPSERT 语义：重复回填不产生重复行。"""
    db = str(tmp_path / "backfill.db")

    def fake_fetch(symbol, start, end, freq):
        return make_df(symbol), "OK"

    backfill_all(["CN.SH000001"], utc(2024, 1, 1), utc(2024, 1, 31), db_path=db, fetch_fn=fake_fetch)
    backfill_all(["CN.SH000001"], utc(2024, 1, 1), utc(2024, 1, 31), db_path=db, fetch_fn=fake_fetch)

    from src.storage.duckdb_store import DuckDBStore
    store = DuckDBStore(db_path=db)
    count = store.conn.execute("SELECT COUNT(*) FROM ohlcv").fetchone()[0]
    store.close()
    assert count == 5


def test_backfill_records_failure_per_symbol(tmp_path):
    """单个标的失败不中断其余标的。"""
    db = str(tmp_path / "backfill.db")

    def fake_fetch(symbol, start, end, freq):
        if symbol == "FAIL.X":
            raise RuntimeError("boom")
        return make_df(symbol), "OK"

    results = backfill_all(
        ["CN.SH000001", "FAIL.X", "HK.HSI"],
        utc(2024, 1, 1), utc(2024, 1, 31),
        db_path=db, fetch_fn=fake_fetch,
    )
    assert results["CN.SH000001"][0] == 5
    assert "ERROR" in results["FAIL.X"][1]
    assert results["HK.HSI"][0] == 5


def test_backfill_empty_df_writes_zero(tmp_path):
    db = str(tmp_path / "backfill.db")

    def fake_fetch(symbol, start, end, freq):
        return pd.DataFrame(columns=["symbol", "dt", "open_", "high", "low", "close",
                                     "close_adj", "volume", "freq", "source", "flag"]), "OK"

    results = backfill_all(["CN.SH000001"], utc(2024, 1, 1), utc(2024, 1, 31),
                           db_path=db, fetch_fn=fake_fetch)
    assert results["CN.SH000001"][0] == 0


def test_main_returns_zero_on_success(monkeypatch, tmp_path):
    monkeypatch.setattr("scripts.backfill.backfill_all",
                        lambda symbols, start, end, db_path="./data/cache.db",
                        fetch_fn=None: {"CN.SH000001": (5, "OK")})
    rc = main(["--symbols", "CN.SH000001", "--db", str(tmp_path / "x.db")])
    assert rc == 0


def test_main_returns_one_on_failure(monkeypatch, tmp_path):
    monkeypatch.setattr("scripts.backfill.backfill_all",
                        lambda symbols, start, end, db_path="./data/cache.db",
                        fetch_fn=None: {"CN.SH000001": (0, "ERROR: boom")})
    rc = main(["--symbols", "CN.SH000001", "--db", str(tmp_path / "x.db")])
    assert rc == 1
