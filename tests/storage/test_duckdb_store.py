"""Task 1.5: DuckDBStore 单元测试（内存数据库，不落盘）。"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src.exceptions import CacheError
from src.providers.base import Freq, OHLCVRecord, SentimentRecord
from src.storage.duckdb_store import DuckDBStore


@pytest.fixture
def store():
    db = DuckDBStore(db_path=":memory:")
    yield db
    db.close()


def make_ohlcv_records(symbol="CN.SH000001", days=3, start_day=datetime(2024, 1, 2)):
    records = []
    for i in range(days):
        d = start_day + timedelta(days=i)
        records.append(
            OHLCVRecord(
                symbol=symbol,
                dt=d.replace(tzinfo=timezone.utc),
                open_=100.0 + i,
                high=101.0 + i,
                low=99.0 + i,
                close=100.5 + i,
                close_adj=100.5 + i,
                volume=1e6 + i,
                freq=Freq.DAILY,
                source="test",
            )
        )
    return records


class TestSchema:
    def test_init_schema_creates_four_tables(self, store):
        tables = store.conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='main'"
        ).fetchall()
        names = {t[0] for t in tables}
        assert {"ohlcv", "sentiment_indicators", "provider_health_log", "cache_meta"} <= names

    def test_duplicate_init_schema_is_idempotent(self, store):
        store.init_schema()
        store.init_schema()  # 不抛错


class TestOhlcvUpsert:
    def test_upsert_and_query(self, store):
        records = make_ohlcv_records()
        n = store.upsert_ohlcv(records)
        assert n == 3

        df = store.query_ohlcv(
            "CN.SH000001",
            Freq.DAILY,
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
        )
        assert len(df) == 3
        # 列名与 api.md 第 7 节一致
        assert list(df.columns) == ["symbol", "dt", "open_", "high", "low", "close",
                                    "close_adj", "volume", "freq", "source", "flag"]
        # dt 为 UTC aware
        assert df["dt"].iloc[0].tzinfo is not None
        assert df["dt"].iloc[0].tzname() == "UTC"

    def test_upsert_overwrites_duplicate_key(self, store):
        """UPSERT 语义：同 (symbol, dt, freq) 覆盖旧值而非报错。"""
        records = make_ohlcv_records(days=1)
        store.upsert_ohlcv(records)

        # 同 key 新值（close 变化）
        updated = make_ohlcv_records(days=1)
        updated[0].close = 999.0
        store.upsert_ohlcv(updated)

        df = store.query_ohlcv(
            "CN.SH000001", Freq.DAILY,
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
        )
        assert len(df) == 1
        assert df["close"].iloc[0] == pytest.approx(999.0)

    def test_upsert_empty_records(self, store):
        assert store.upsert_ohlcv([]) == 0

    def test_query_out_of_range(self, store):
        store.upsert_ohlcv(make_ohlcv_records())
        df = store.query_ohlcv(
            "CN.SH000001", Freq.DAILY,
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 1, 31, tzinfo=timezone.utc),
        )
        assert df.empty

    def test_query_returns_sorted_asc(self, store):
        # 乱序写入
        records = make_ohlcv_records(days=3)
        store.upsert_ohlcv(list(reversed(records)))
        df = store.query_ohlcv(
            "CN.SH000001", Freq.DAILY,
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
        )
        dts = pd.to_datetime(df["dt"])
        assert dts.is_monotonic_increasing


class TestSentimentUpsert:
    def test_upsert_and_query(self, store):
        records = [
            SentimentRecord(indicator_name="northbound_funds",
                            dt=datetime(2024, 1, 2, tzinfo=timezone.utc),
                            value=8e8, source="akshare"),
            SentimentRecord(indicator_name="northbound_funds",
                            dt=datetime(2024, 1, 3, tzinfo=timezone.utc),
                            value=-2e8, source="akshare"),
        ]
        store.upsert_sentiment(records)
        df = store.query_sentiment(
            "northbound_funds",
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
        )
        assert len(df) == 2
        assert list(df.columns) == ["indicator_name", "dt", "value", "source"]


class TestCacheMeta:
    def test_get_missing_key_returns_none(self, store):
        assert store.get_cache_timestamp("missing") is None

    def test_set_and_get(self, store):
        ts = datetime(2024, 1, 1, 8, 0, tzinfo=timezone.utc)
        store.set_cache_timestamp("CN.SH000001_1d_2024-01-01_2024-01-31", ts)
        got = store.get_cache_timestamp("CN.SH000001_1d_2024-01-01_2024-01-31")
        assert got == ts

    def test_set_overwrites(self, store):
        key = "k"
        store.set_cache_timestamp(key, datetime(2024, 1, 1, tzinfo=timezone.utc))
        store.set_cache_timestamp(key, datetime(2024, 1, 2, tzinfo=timezone.utc))
        assert store.get_cache_timestamp(key) == datetime(2024, 1, 2, tzinfo=timezone.utc)


class TestHealthLog:
    def test_record_health(self, store):
        store.record_health("akshare", "UNHEALTHY", "timeout")
        row = store.conn.execute(
            "SELECT provider_name, status, error_message FROM provider_health_log"
        ).fetchall()
        assert len(row) == 1
        assert row[0][0] == "akshare"
        assert row[0][1] == "UNHEALTHY"
        assert row[0][2] == "timeout"


class TestErrors:
    def test_invalid_db_path_raises_cache_error(self):
        with pytest.raises(CacheError):
            DuckDBStore(db_path="/nonexistent_dir_xyz/cache.db")
