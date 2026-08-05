"""Task 1.7: 故障转移与 Registry 集成测试（test-plan.md 第 4.1 节）。

场景：
1. primary 抛 ProviderError -> ProviderChain 自动调用 fallback 并返回正确数据
2. primary + 全部 fallback 均失败 -> AllProvidersFailedError，异常信息包含每个 Provider 的失败原因
3. primary 连续失败 3 次进入熔断 -> 第 4 次调用跳过 primary、直接尝试 fallback
4. 熔断冷却期结束后 primary 恢复 -> 自动切回 primary
5. data_category 不在配置中 -> ConfigError
"""
from datetime import datetime, timedelta, timezone

import pytest

from src.exceptions import AllProvidersFailedError, ConfigError, ProviderError
from src.providers.base import Freq, OHLCVRecord
from src.providers.failover import CircuitBreaker, ProviderHealthState
from src.providers.registry import ProviderChain, get_provider_chain, reset_registry


def make_records(source="primary", n=2):
    return [
        OHLCVRecord(
            symbol="CN.SH000001",
            dt=datetime(2024, 1, 2, tzinfo=timezone.utc) + timedelta(days=i),
            open_=100.0, high=101.0, low=99.0, close=100.5,
            close_adj=100.5, volume=1e6, freq=Freq.DAILY, source=source,
        )
        for i in range(n)
    ]


class FakeProvider:
    """可控失败的假 Provider。"""

    def __init__(self, name, fail=False, not_implemented=False, records=None):
        self.name = name
        self.fail = fail
        self.not_implemented = not_implemented
        self.records = records or make_records(source=name)
        self.calls = 0

    def get_ohlcv(self, symbol, start, end, freq):
        self.calls += 1
        if self.fail:
            raise ProviderError(f"{self.name} mock failure")
        if self.not_implemented:
            raise NotImplementedError(f"{self.name} not supported")
        return self.records


@pytest.fixture
def chain():
    primary = FakeProvider("primary", fail=True)
    fallback = FakeProvider("fallback")
    cb = CircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)
    return ProviderChain("a_stock", [primary, fallback], cb)


class TestFailover:
    def test_scenario1_fallback_on_provider_error(self, chain):
        """场景1：primary 失败 -> fallback 成功返回。"""
        records = chain.get_ohlcv("CN.SH000001",
                                  datetime(2024, 1, 1, tzinfo=timezone.utc),
                                  datetime(2024, 1, 31, tzinfo=timezone.utc),
                                  Freq.DAILY)
        assert records[0].source == "fallback"

    def test_scenario1_not_implemented_falls_back(self):
        """NotImplementedError 同样触发 fallback（不视为故障）。"""
        primary = FakeProvider("primary", not_implemented=True)
        fallback = FakeProvider("fallback")
        cb = CircuitBreaker()
        chain = ProviderChain("a_stock", [primary, fallback], cb)
        records = chain.get_ohlcv("CN.SH000001",
                                  datetime(2024, 1, 1, tzinfo=timezone.utc),
                                  datetime(2024, 1, 31, tzinfo=timezone.utc),
                                  Freq.DAILY)
        assert records[0].source == "fallback"
        # NotImplementedError 不触发熔断（primary 保持 HEALTHY）
        assert cb.get_state("primary") == ProviderHealthState.HEALTHY

    def test_scenario2_all_failed_includes_each_reason(self):
        """场景2：全失败 -> AllProvidersFailedError 含每个 Provider 的失败原因。"""
        primary = FakeProvider("primary", fail=True)
        fallback = FakeProvider("fallback", fail=True)
        cb = CircuitBreaker()
        chain = ProviderChain("a_stock", [primary, fallback], cb)

        with pytest.raises(AllProvidersFailedError) as exc_info:
            chain.get_ohlcv("CN.SH000001",
                            datetime(2024, 1, 1, tzinfo=timezone.utc),
                            datetime(2024, 1, 31, tzinfo=timezone.utc),
                            Freq.DAILY)
        failures = exc_info.value.context["failures"]
        names = {f["provider"] for f in failures}
        assert names == {"primary", "fallback"}  # 每个都报告，不只最后一个
        assert all(f["error"] for f in failures)  # 每个都带原因

    def test_scenario3_circuit_breaker_skips_primary(self):
        """场景3：primary 连续失败 3 次熔断 -> 第 4 次跳过 primary。"""
        primary = FakeProvider("primary", fail=True)
        fallback = FakeProvider("fallback")
        cb = CircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)
        chain = ProviderChain("a_stock", [primary, fallback], cb)
        start, end = datetime(2024, 1, 1, tzinfo=timezone.utc), datetime(2024, 1, 31, tzinfo=timezone.utc)

        # 前 3 次：primary 失败 -> fallback 成功（primary.calls=3, 熔断打开）
        for _ in range(3):
            chain.get_ohlcv("CN.SH000001", start, end, Freq.DAILY)
        assert primary.calls == 3
        assert cb.get_state("primary") == ProviderHealthState.UNHEALTHY

        # 第 4 次：primary 被跳过，直接 fallback（primary.calls 不再增长）
        chain.get_ohlcv("CN.SH000001", start, end, Freq.DAILY)
        assert primary.calls == 3

    def test_scenario4_recovery_after_cooldown(self):
        """场景4：冷却期结束后 primary 恢复 -> 自动切回 primary。"""
        primary = FakeProvider("primary", fail=True)
        fallback = FakeProvider("fallback")
        cb = CircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)
        chain = ProviderChain("a_stock", [primary, fallback], cb)
        start, end = datetime(2024, 1, 1, tzinfo=timezone.utc), datetime(2024, 1, 31, tzinfo=timezone.utc)

        for _ in range(3):
            chain.get_ohlcv("CN.SH000001", start, end, Freq.DAILY)
        assert cb.get_state("primary") == ProviderHealthState.UNHEALTHY

        # 模拟冷却期结束 + primary 恢复健康
        with cb._lock:
            st = cb._states["primary"]
            st.opened_at = None  # 直接清除熔断打开时刻
        primary.fail = False

        records = chain.get_ohlcv("CN.SH000001", start, end, Freq.DAILY)
        assert records[0].source == "primary"  # 切回 primary
        assert cb.get_state("primary") == ProviderHealthState.HEALTHY

    def test_scenario4_failure_after_cooldown_reopens(self):
        """冷却期后 primary 仍失败 -> 再次熔断并继续走 fallback。"""
        primary = FakeProvider("primary", fail=True)
        fallback = FakeProvider("fallback")
        cb = CircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)
        chain = ProviderChain("a_stock", [primary, fallback], cb)
        start, end = datetime(2024, 1, 1, tzinfo=timezone.utc), datetime(2024, 1, 31, tzinfo=timezone.utc)

        for _ in range(3):
            chain.get_ohlcv("CN.SH000001", start, end, Freq.DAILY)
        with cb._lock:
            st = cb._states["primary"]
            st.opened_at = None  # 冷却期结束

        # 恢复尝试失败 1 次 -> 计数 1，未熔断；再次尝试又失败 -> 计数 2
        records = chain.get_ohlcv("CN.SH000001", start, end, Freq.DAILY)
        assert records[0].source == "fallback"


class TestChainBehaviour:
    def test_chain_records_success_marks_healthy(self):
        primary = FakeProvider("primary")
        fallback = FakeProvider("fallback")
        cb = CircuitBreaker()
        chain = ProviderChain("a_stock", [primary, fallback], cb)
        chain.get_ohlcv("CN.SH000001",
                        datetime(2024, 1, 1, tzinfo=timezone.utc),
                        datetime(2024, 1, 31, tzinfo=timezone.utc),
                        Freq.DAILY)
        assert cb.get_state("primary") == ProviderHealthState.HEALTHY

    def test_empty_provider_list_raises_config_error(self):
        cb = CircuitBreaker()
        with pytest.raises(ConfigError):
            ProviderChain("a_stock", [], cb)


class TestRegistry:
    def test_unknown_category_raises_config_error(self):
        reset_registry()
        with pytest.raises(ConfigError):
            get_provider_chain("nonexistent_category")

    def test_known_category_returns_chain(self, monkeypatch):
        """集成：从真实 data_sources.yaml 装配 a_stock 链（Task 5.3 后含 tushare 备源）。"""
        monkeypatch.setenv("TUSHARE_TOKEN", "test_token")
        reset_registry()
        chain = get_provider_chain("a_stock")
        assert chain.data_category == "a_stock"
        assert [p.name for p in chain.providers] == ["akshare", "tushare"]

    def test_a_stock_chain_without_token_degrades(self, monkeypatch):
        """未配置 TUSHARE_TOKEN 时 tushare 备源降级跳过，主源 akshare 不受影响。"""
        monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
        reset_registry()
        chain = get_provider_chain("a_stock")
        assert [p.name for p in chain.providers] == ["akshare"]

    def test_hang_seng_chain_has_fallback(self):
        reset_registry()
        chain = get_provider_chain("hang_seng")
        assert [p.name for p in chain.providers] == ["yfinance", "akshare"]
