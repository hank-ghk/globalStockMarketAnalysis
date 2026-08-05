"""Task 1.5: 限流与缓存中间件单元测试。

验收标准：
- cache_first：同 symbol/时间范围连续两次调用，第二次不触发真实 Provider 调用（call_count 断言）
- 缓存过期（超过 TTL）后再次调用，触发真实调用
- rate_limited：超过 QPS 时抛可捕获异常，不导致请求风暴
- GlobalRateLimiter：不同 data_category 共用同一 Provider 时全局约束

注意：装饰器按"类方法定义"使用（类体内 @cache_first / @rate_limited），
测试通过工厂函数构造被装饰类实例来贴近真实用法。
"""
import time
from datetime import datetime, timedelta, timezone

import pytest

from src.exceptions import ProviderError
from src.providers.base import Freq, OHLCVRecord
from src.providers import middleware
from src.providers.middleware import (
    GlobalRateLimiter,
    cache_first,
    rate_limited,
    reset_middleware_state,
)
from src.storage.duckdb_store import DuckDBStore


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    """每个测试隔离全局状态，并注入内存 DuckDB 库（避免污染 ./data/cache.db）。"""
    reset_middleware_state()
    store = DuckDBStore(db_path=":memory:")
    monkeypatch.setattr("src.providers.middleware._get_store", lambda: store)
    yield
    reset_middleware_state()


def make_records(n=3):
    return [
        OHLCVRecord(
            symbol="CN.SH000001",
            dt=datetime(2024, 1, 2, tzinfo=timezone.utc) + timedelta(days=i),
            open_=100.0, high=101.0, low=99.0, close=100.5,
            close_adj=100.5, volume=1e6, freq=Freq.DAILY, source="test",
        )
        for i in range(n)
    ]


class FakeProvider:
    """无装饰的 Provider（rate_limited 手动包装测试用）。"""

    def __init__(self, records=None):
        self.calls = 0
        self.records = records or make_records()

    def get_ohlcv(self, symbol, start, end, freq):
        self.calls += 1
        return self.records


def make_cached_provider(records=None):
    """构造 get_ohlcv 被 @cache_first(Freq.DAILY) 装饰的 Provider。"""
    records = records or make_records()

    class CachedProvider:
        calls = 0

        @cache_first(Freq.DAILY)
        def get_ohlcv(self, symbol, start, end, freq):
            CachedProvider.calls += 1
            return records

    return CachedProvider()


def make_rate_limited_provider():
    """构造 get_ohlcv 被 @rate_limited("akshare") 装饰的 Provider。"""

    class RateLimitedProvider:
        calls = 0

        @rate_limited("akshare")
        def get_ohlcv(self, symbol, start, end, freq):
            RateLimitedProvider.calls += 1
            return make_records()

    return RateLimitedProvider()


def make_combined_provider():
    """@cache_first 在外、@rate_limited 在内（Registry 装配顺序）。"""

    class CombinedProvider:
        calls = 0

        @cache_first(Freq.DAILY)
        @rate_limited("akshare")
        def get_ohlcv(self, symbol, start, end, freq):
            CombinedProvider.calls += 1
            return make_records()

    return CombinedProvider()


START = datetime(2024, 1, 1, tzinfo=timezone.utc)
END = datetime(2024, 1, 31, tzinfo=timezone.utc)


# =============================================================================
# GlobalRateLimiter
# =============================================================================

class TestGlobalRateLimiter:
    def test_singleton(self):
        a = GlobalRateLimiter.get_instance()
        b = GlobalRateLimiter.get_instance()
        assert a is b

    def test_acquire_within_qps(self):
        limiter = GlobalRateLimiter()
        # qps 配置 1（data_sources.yaml），第一次获取成功
        assert limiter.acquire("akshare", timeout_seconds=0.1) is True

    def test_acquire_exceeds_qps_times_out(self):
        limiter = GlobalRateLimiter()
        limiter.acquire("akshare", timeout_seconds=0.0)  # 消耗令牌
        # 立即再取：qps=1 令牌未补充，且 timeout=0 -> False
        assert limiter.acquire("akshare", timeout_seconds=0.0) is False

    def test_acquire_after_cooldown_succeeds(self):
        limiter = GlobalRateLimiter()
        limiter.acquire("akshare", timeout_seconds=0.0)
        time.sleep(1.2)  # qps=1 -> 约 1 秒后补充令牌
        assert limiter.acquire("akshare", timeout_seconds=1.0) is True

    def test_shared_bucket_across_calls(self):
        """同一 provider_name 共享同一令牌桶（全局协调的语义）。"""
        limiter = GlobalRateLimiter()
        assert limiter.acquire("akshare", timeout_seconds=0.0) is True
        assert limiter.acquire("akshare", timeout_seconds=0.0) is False
        # 不同 provider 独立桶
        assert limiter.acquire("yfinance", timeout_seconds=0.0) is True


# =============================================================================
# rate_limited
# =============================================================================

class TestRateLimited:
    def test_rate_limited_allows_first_call(self):
        provider = FakeProvider()
        wrapped = rate_limited("akshare")(provider.get_ohlcv)

        result = wrapped("CN.SH000001", START, END, Freq.DAILY)
        assert result == provider.records
        assert provider.calls == 1

    def test_rate_limited_raises_when_over_limit(self, monkeypatch):
        """限流等待超过超时阈值（默认 5s）时抛 ProviderError，不发起请求。"""
        # 注入极低 QPS（0.1 -> 等待 10s > 超时 5s），避免真实等待
        monkeypatch.setattr("src.providers.middleware._get_qps", lambda name: 0.1)

        provider = make_rate_limited_provider()
        records = provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)  # 第一发成功
        assert len(records) == 3
        assert provider.calls == 1
        with pytest.raises(ProviderError):
            provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)  # 第二发超时
        assert provider.calls == 1  # 未发起真实请求

    def test_rate_limited_in_class_usage(self):
        """类体内 @rate_limited 用法（Registry 装配场景）。"""
        provider = make_rate_limited_provider()
        records = provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert len(records) == 3
        assert provider.calls == 1


# =============================================================================
# cache_first
# =============================================================================

class TestCacheFirst:
    def test_second_call_hits_cache(self):
        """同范围第二次调用不触发真实 Provider（call_count 断言）。"""
        provider = make_cached_provider()

        first = provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert provider.calls == 1
        assert len(first) == 3

        second = provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert provider.calls == 1  # 第二次命中缓存，未调用底层
        assert len(second) == 3

    def test_different_symbol_misses_cache(self):
        provider = make_cached_provider()
        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        provider.get_ohlcv("HK.HSI", START, END, Freq.DAILY)
        assert provider.calls == 2

    def test_partial_overlap_misses_cache(self):
        """部分重叠的时间范围 key 不同 -> 未命中（test-plan §4.2 明确行为）。"""
        provider = make_cached_provider()
        end2 = datetime(2024, 1, 20, tzinfo=timezone.utc)

        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        provider.get_ohlcv("CN.SH000001", START, end2, Freq.DAILY)
        assert provider.calls == 2

    def test_cache_hit_returns_df_from_cache(self):
        """命中时返回 DuckDB 缓存 DataFrame（含标准列名）。"""
        provider = make_cached_provider()
        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        df = provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert list(df.columns) == ["symbol", "dt", "open_", "high", "low", "close",
                                    "close_adj", "volume", "freq", "source", "flag"]
        assert len(df) == 3

    def test_cache_expiry_triggers_provider(self):
        """缓存过期（TTL 60s 默认）后再次调用触发真实 Provider。"""
        provider = make_cached_provider()
        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert provider.calls == 1

        # 人为把缓存时间戳改旧（超过 TTL）
        store = middleware._get_store()
        key = f"CN.SH000001_{Freq.DAILY.value}_{START.date()}_{END.date()}"
        store.set_cache_timestamp(key, datetime.now(timezone.utc) - timedelta(seconds=120))

        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert provider.calls == 2

    def test_cache_first_with_combined_decorators(self):
        """@cache_first 在外、@rate_limited 在内：命中时不消耗限流令牌。"""
        provider = make_combined_provider()
        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)  # 命中缓存
        assert provider.calls == 1

    def test_cache_first_after_provider_failure_does_not_cache(self):
        """Provider 抛异常时不写入缓存（下次调用仍会请求底层）。"""
        class FailingProvider:
            calls = 0

            @cache_first(Freq.DAILY)
            def get_ohlcv(self, symbol, start, end, freq):
                FailingProvider.calls += 1
                raise ProviderError("boom")

        provider = FailingProvider()
        with pytest.raises(ProviderError):
            provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        with pytest.raises(ProviderError):
            provider.get_ohlcv("CN.SH000001", START, END, Freq.DAILY)
        assert provider.calls == 2  # 异常未写入缓存，两次都请求底层
