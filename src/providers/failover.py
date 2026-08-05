# =============================================================================
# Global Market Relay Pulse - 熔断器与健康状态 (Task 1.6)
# =============================================================================
"""熔断器（CircuitBreaker）与 Provider 健康状态管理。

规则（technologyArchitecture.md 第 3.4 节）：
- 同一 Provider 连续失败 failure_threshold 次（默认 3）标记为 UNHEALTHY
- UNHEALTHY 后进入冷却期（cooldown_seconds 默认 60 秒），should_skip 返回 True，
  ProviderChain 跳过该 Provider 直接走 fallback
- 冷却期结束后 should_skip 返回 False，允许再次尝试（自动恢复探测）；
  尝试成功由 ProviderChain 调用 record_success 恢复 HEALTHY
- 状态保存在内存全局注册表，供健康面板查询（get_all_provider_status），不落库

注意：本模块不依赖具体 Provider 实例，恢复探测（is_healthy 轻量请求）由
ProviderChain（registry.py）在冷却期后发起真实请求完成。
"""
import threading
import time
from enum import Enum


class ProviderHealthState(str, Enum):
    HEALTHY = "HEALTHY"
    UNHEALTHY = "UNHEALTHY"


class _ProviderState:
    __slots__ = ("failure_count", "state", "opened_at")

    def __init__(self):
        self.failure_count = 0
        self.state = ProviderHealthState.HEALTHY
        self.opened_at: float | None = None


class CircuitBreaker:
    """按 Provider 名的内存熔断状态机（线程安全）。"""

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 60.0,
    ):
        if failure_threshold < 1:
            raise ValueError("failure_threshold 必须 >= 1")
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._states: dict[str, _ProviderState] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # 状态记录
    # ------------------------------------------------------------------
    def record_success(self, provider_name: str) -> None:
        """请求成功：重置失败计数并恢复 HEALTHY。"""
        with self._lock:
            st = self._states.setdefault(provider_name, _ProviderState())
            st.failure_count = 0
            st.state = ProviderHealthState.HEALTHY
            st.opened_at = None

    def record_failure(self, provider_name: str) -> None:
        """请求失败：失败计数 +1，达到阈值后熔断打开（UNHEALTHY）。"""
        with self._lock:
            st = self._states.setdefault(provider_name, _ProviderState())
            st.failure_count += 1
            if st.failure_count >= self.failure_threshold:
                st.state = ProviderHealthState.UNHEALTHY
                st.opened_at = time.monotonic()

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def get_state(self, provider_name: str) -> ProviderHealthState:
        """当前状态；从未记录过的 Provider 视为 HEALTHY。"""
        with self._lock:
            st = self._states.get(provider_name)
            if st is None:
                return ProviderHealthState.HEALTHY
            return st.state

    def should_skip(self, provider_name: str) -> bool:
        """UNHEALTHY 且未到冷却期结束时返回 True（调用方跳过该 Provider）。"""
        with self._lock:
            st = self._states.get(provider_name)
            if st is None or st.state != ProviderHealthState.UNHEALTHY:
                return False
            if st.opened_at is None:
                return False
            return (time.monotonic() - st.opened_at) < self.cooldown_seconds

    def is_cooldown_expired(self, provider_name: str) -> bool:
        """UNHEALTHY 且冷却期已结束（允许恢复探测尝试）。"""
        with self._lock:
            st = self._states.get(provider_name)
            if st is None or st.state != ProviderHealthState.UNHEALTHY:
                return False
            if st.opened_at is None:
                return False
            return (time.monotonic() - st.opened_at) >= self.cooldown_seconds

    def get_all_provider_status(self) -> dict[str, ProviderHealthState]:
        """全部已注册 Provider 的当前状态（供健康面板）。"""
        with self._lock:
            return {name: st.state for name, st in self._states.items()}

    def reset(self) -> None:
        """清空全部状态（测试用）。"""
        with self._lock:
            self._states.clear()


# 全局熔断器单例（Registry 与健康面板共用）
_circuit_breaker: CircuitBreaker | None = None


def get_circuit_breaker() -> CircuitBreaker:
    global _circuit_breaker
    if _circuit_breaker is None:
        _circuit_breaker = CircuitBreaker()
    return _circuit_breaker


def get_all_provider_status() -> dict[str, ProviderHealthState]:
    """供健康面板调用（api.md 第 5 节）。"""
    return get_circuit_breaker().get_all_provider_status()
