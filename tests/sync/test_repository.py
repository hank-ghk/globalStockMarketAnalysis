"""Task 2.2: Repository 层测试。

验收标准：
- fetch_ohlcv 返回 (df, status) 元组，df 列名与 api.md 第 7 节完全一致（含 open_）
- 第二次调用命中缓存（结合 Task 1.5 cache_first 验证）
- 全链 Provider 失败时返回 (空df, DataStatus.MISSING) 而非抛出 AllProvidersFailedError
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src.exceptions import AllProvidersFailedError, ConfigError
from src.providers.base import Freq, OHLCVRecord, SentimentRecord
from src.storage.duckdb_store import DuckDBStore
from src.sync import repository as repo
from src.sync.repository import DataStatus, fetch_ohlcv, fetch_sentiment, to_local_time


def utc(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


def make_records(symbol="CN.SH000001", n=3, flag=None, source="akshare"):
    return [
        OHLCVRecord(
            symbol=symbol,
            dt=utc(2024, 1, 2) + timedelta(days=i),
            open_=100.0 + i, high=101.0 + i, low=99.0 + i, close=100.5 + i,
            close_adj=100.5 + i, volume=1e6, freq=Freq.DAILY,
            source=source, flag=flag,
        )
        for i in range(n)
    ]


class FakeChain:
    """模拟 ProviderChain（含 last_success_provider）。"""

    def __init__(self, records=None, fail=False, last_provider="akshare"):
        self.records = records if records is not None else make_records()
        self.fail = fail
        self.last_success_provider = last_provider
        self.calls = 0
        self.providers = [type("P", (), {"name": "akshare"})(), type("P", (), {"name": "tushare"})()]

    def get_ohlcv(self, symbol, start, end, freq):
        self.calls += 1
        if self.fail:
            raise AllProvidersFailedError(
                message=f"all failed for {symbol}",
                failures=[{"provider": "akshare", "error": "timeout"}],
            )
        return self.records

    def get_sentiment(self, indicator_name, start, end):
        self.calls += 1
        if self.fail:
            raise AllProvidersFailedError(
                message=f"all failed for {indicator_name}",
                failures=[{"provider": "akshare", "error": "timeout"}],
            )
        return [
            SentimentRecord(indicator_name=indicator_name, dt=utc(2024, 1, 2),
                            value=8e8, source="akshare")
        ]


@pytest.fixture
def isolated(monkeypatch):
    """注入内存 DuckDB store（避免污染 ./data/cache.db）。"""
    store = DuckDBStore(db_path=":memory:")
    monkeypatch.setattr("src.providers.middleware._get_store", lambda: store)
    yield
    store.close()


def patch_chain(monkeypatch, chain):
    monkeypatch.setattr("src.sync.repository.get_provider_chain", lambda cat: chain)
    return chain


class TestFetchOhlcv:
    def test_returns_df_with_standard_columns(self, isolated, monkeypatch):
        """验收：df 列名与 api.md 第 7 节完全一致（含 open_，dt 为 UTC）。"""
        chain = patch_chain(monkeypatch, FakeChain())
        df, status = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)

        assert list(df.columns) == ["symbol", "dt", "open_", "high", "low", "close",
                                    "close_adj", "volume", "freq", "source", "flag"]
        assert len(df) == 3
        assert status == DataStatus.OK
        assert df["dt"].iloc[0].tzinfo is not None
        assert df["dt"].is_monotonic_increasing

    def test_empty_records_keep_columns(self, isolated, monkeypatch):
        chain = patch_chain(monkeypatch, FakeChain(records=[]))
        df, status = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)
        assert df.empty
        assert list(df.columns) == ["symbol", "dt", "open_", "high", "low", "close",
                                    "close_adj", "volume", "freq", "source", "flag"]
        assert status == DataStatus.OK

    def test_second_call_hits_cache(self, isolated, monkeypatch):
        """验收：第二次调用命中缓存，底层 Provider 不被再次调用。"""
        chain = patch_chain(monkeypatch, FakeChain())
        fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)
        assert chain.calls == 1
        df, _ = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)
        assert chain.calls == 1  # 命中缓存
        assert len(df) == 3

    def test_different_range_misses_cache(self, isolated, monkeypatch):
        chain = patch_chain(monkeypatch, FakeChain())
        fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 10), Freq.DAILY)
        fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 20), Freq.DAILY)
        assert chain.calls == 2

    def test_all_providers_failed_returns_missing(self, isolated, monkeypatch):
        """验收：全链失败 -> (空df, MISSING)，不抛 AllProvidersFailedError。"""
        chain = patch_chain(monkeypatch, FakeChain(fail=True))
        df, status = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)
        assert df.empty
        assert list(df.columns) == ["symbol", "dt", "open_", "high", "low", "close",
                                    "close_adj", "volume", "freq", "source", "flag"]
        assert status == DataStatus.MISSING

    def test_exclude_suspended_filters_rows(self, isolated, monkeypatch):
        """exclude_suspended=True（默认）：剔除 SUSPENDED 行。"""
        records = make_records()
        records[1] = OHLCVRecord(
            symbol="CN.SH000001", dt=utc(2024, 1, 3),
            open_=None, high=None, low=None, close=None, close_adj=None,
            volume=None, freq=Freq.DAILY, source="akshare", flag="SUSPENDED",
        )
        chain = patch_chain(monkeypatch, FakeChain(records=records))

        df, _ = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)
        assert len(df) == 2
        assert "SUSPENDED" not in set(df["flag"])

    def test_exclude_suspended_false_keeps_rows(self, isolated, monkeypatch):
        records = make_records()
        records[1] = OHLCVRecord(
            symbol="CN.SH000001", dt=utc(2024, 1, 3),
            open_=None, high=None, low=None, close=None, close_adj=None,
            volume=None, freq=Freq.DAILY, source="akshare", flag="SUSPENDED",
        )
        chain = patch_chain(monkeypatch, FakeChain(records=records))
        df, _ = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY,
                            exclude_suspended=False)
        assert len(df) == 3

    def test_degraded_status_when_fallback_used(self, isolated, monkeypatch):
        """fallback 成功 -> DEGRADED（主源名 != providers[0].name）。"""
        chain = patch_chain(monkeypatch, FakeChain(last_provider="tushare"))
        df, status = fetch_ohlcv("CN.SH000001", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)
        assert not df.empty
        assert status == DataStatus.DEGRADED

    def test_unknown_symbol_raises_config_error(self, isolated, monkeypatch):
        patch_chain(monkeypatch, FakeChain())
        with pytest.raises(ConfigError):
            fetch_ohlcv("NONEXISTENT.X", utc(2024, 1, 1), utc(2024, 1, 31), Freq.DAILY)


class TestFetchSentiment:
    def test_returns_sentiment_df(self, isolated, monkeypatch):
        chain = patch_chain(monkeypatch, FakeChain())
        df, status = fetch_sentiment("northbound_funds", utc(2024, 1, 1), utc(2024, 1, 31))
        assert list(df.columns) == ["indicator_name", "dt", "value", "source"]
        assert len(df) == 1
        assert status == DataStatus.OK

    def test_missing_status(self, isolated, monkeypatch):
        chain = patch_chain(monkeypatch, FakeChain(fail=True))
        df, status = fetch_sentiment("northbound_funds", utc(2024, 1, 1), utc(2024, 1, 31))
        assert df.empty
        assert status == DataStatus.MISSING

    def test_unknown_indicator_raises(self, isolated, monkeypatch):
        patch_chain(monkeypatch, FakeChain())
        with pytest.raises(ConfigError):
            fetch_sentiment("unknown_indicator", utc(2024, 1, 1), utc(2024, 1, 31))


class TestToLocalTime:
    def test_converts_utc_to_shanghai(self):
        df = pd.DataFrame({"dt": [datetime(2024, 1, 15, 1, 30, tzinfo=timezone.utc)]})
        out = to_local_time(df, tz="Asia/Shanghai")
        assert out["dt"].iloc[0].hour == 9  # +8h
        # 原 df 未被修改
        assert df["dt"].iloc[0].hour == 1

    def test_empty_df_ok(self):
        out = to_local_time(pd.DataFrame(columns=["dt"]), tz="Asia/Shanghai")
        assert out.empty

    def test_missing_dt_col_noop(self):
        df = pd.DataFrame({"close": [1.0]})
        out = to_local_time(df, dt_col="dt")
        assert list(out.columns) == ["close"]
