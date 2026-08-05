"""Task 1.6: CircuitBreaker 单元测试。

验收标准：
- 连续 3 次 record_failure 后 get_state 返回 UNHEALTHY
- should_skip 在冷却期内返回 True，冷却期后返回 False
"""
import time

import pytest

from src.providers.failover import (
    CircuitBreaker,
    ProviderHealthState,
    get_all_provider_status,
    get_circuit_breaker,
)


@pytest.fixture
def breaker():
    return CircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)


class TestBasic:
    def test_initial_state_healthy(self, breaker):
        assert breaker.get_state("akshare") == ProviderHealthState.HEALTHY

    def test_fewer_failures_stay_healthy(self, breaker):
        breaker.record_failure("akshare")
        breaker.record_failure("akshare")
        assert breaker.get_state("akshare") == ProviderHealthState.HEALTHY

    def test_three_failures_open_circuit(self, breaker):
        """验收：连续 3 次 record_failure 后 UNHEALTHY。"""
        breaker.record_failure("akshare")
        breaker.record_failure("akshare")
        breaker.record_failure("akshare")
        assert breaker.get_state("akshare") == ProviderHealthState.UNHEALTHY

    def test_success_resets_failure_count(self, breaker):
        """成功记录重置失败计数（连续失败被打断不熔断）。"""
        breaker.record_failure("akshare")
        breaker.record_failure("akshare")
        breaker.record_success("akshare")
        breaker.record_failure("akshare")
        breaker.record_failure("akshare")
        assert breaker.get_state("akshare") == ProviderHealthState.HEALTHY


class TestShouldSkip:
    def test_healthy_never_skipped(self, breaker):
        assert breaker.should_skip("akshare") is False

    def test_skip_during_cooldown(self, breaker):
        """验收：熔断后冷却期内 should_skip 返回 True。"""
        for _ in range(3):
            breaker.record_failure("akshare")
        assert breaker.should_skip("akshare") is True

    def test_no_skip_after_cooldown(self, breaker):
        """验收：冷却期结束后 should_skip 返回 False（允许恢复尝试）。"""
        for _ in range(3):
            breaker.record_failure("akshare")
        # 人为把熔断打开时刻推到冷却期之前
        with breaker._lock:
            st = breaker._states["akshare"]
            st.opened_at = time.monotonic() - breaker.cooldown_seconds - 1
        assert breaker.should_skip("akshare") is False

    def test_is_cooldown_expired(self, breaker):
        for _ in range(3):
            breaker.record_failure("akshare")
        assert breaker.is_cooldown_expired("akshare") is False
        with breaker._lock:
            st = breaker._states["akshare"]
            st.opened_at = time.monotonic() - breaker.cooldown_seconds - 1
        assert breaker.is_cooldown_expired("akshare") is True


class TestRecovery:
    def test_success_recovers_unhealthy(self, breaker):
        for _ in range(3):
            breaker.record_failure("akshare")
        assert breaker.get_state("akshare") == ProviderHealthState.UNHEALTHY
        breaker.record_success("akshare")
        assert breaker.get_state("akshare") == ProviderHealthState.HEALTHY
        assert breaker.should_skip("akshare") is False

    def test_failure_after_cooldown_reopens(self, breaker):
        """冷却期后再次失败：重新打开熔断（失败计数从 0 重新累计）。"""
        for _ in range(3):
            breaker.record_failure("akshare")
        # 冷却期结束（手动推进）
        with breaker._lock:
            st = breaker._states["akshare"]
            st.opened_at = time.monotonic() - breaker.cooldown_seconds - 1
        # 恢复探测失败 1 次 -> 计数 1，未到阈值不熔断
        breaker.record_failure("akshare")
        assert breaker.get_state("akshare") == ProviderHealthState.UNHEALTHY
        # 但 opened_at 已刷新为新时刻 -> 冷却期内再次跳过
        assert breaker.should_skip("akshare") is True


class TestGlobal:
    def test_get_all_provider_status(self):
        cb = CircuitBreaker()
        cb.record_failure("akshare")
        cb.record_failure("akshare")
        cb.record_failure("akshare")
        cb.record_success("yfinance")
        status = cb.get_all_provider_status()
        assert status["akshare"] == ProviderHealthState.UNHEALTHY
        assert status["yfinance"] == ProviderHealthState.HEALTHY

    def test_singleton_get_circuit_breaker(self):
        assert get_circuit_breaker() is get_circuit_breaker()

    def test_validation(self):
        with pytest.raises(ValueError):
            CircuitBreaker(failure_threshold=0)
