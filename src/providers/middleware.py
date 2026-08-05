# =============================================================================
# Global Market Relay Pulse - 限流与缓存中间件 (Task 1.5)
# =============================================================================
"""限流与缓存中间件。

- GlobalRateLimiter：以底层 SDK 名为粒度的全局共享令牌桶（单例），
  多个 data_category 的 ProviderChain 共用同一 Provider 时统一限流（technologyArchitecture 3.5 节）。
- rate_limited：装饰器，按 data_sources.yaml 的 rate_limit 配置节流。
- cache_first：装饰器，cache-first 策略（先查 DuckDB，命中且未过期直接返回）。

装饰器组合顺序（Registry 装配时使用）：
    @cache_first(freq)     # 外层：先查缓存
    @rate_limited(name)    # 内层：未命中才发起限流后的真实请求
"""
import functools
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import yaml

from ..exceptions import ProviderError
from ..storage.duckdb_store import DuckDBStore
from .base import Freq

logger = logging.getLogger("src.providers.middleware")

# 默认配置文件路径（相对项目根目录）
_CONFIG_PATH = "config/data_sources.yaml"

# 全局单例（避免重复加载配置与重复打开 DuckDB）
_store: Optional[DuckDBStore] = None
_limiter: Optional["GlobalRateLimiter"] = None
_qps_cache: dict = {}
_config_mtime: Optional[float] = None


def _load_config() -> dict:
    """加载 data_sources.yaml（带 mtime 缓存，支持热重载）。"""
    global _config_mtime
    import os
    from pathlib import Path

    path = Path(_CONFIG_PATH)
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return {}

    if _config_mtime != mtime:
        with open(path, encoding="utf-8") as f:
            _qps_cache.clear()
            config = yaml.safe_load(f) or {}
            _config_mtime = mtime
            return config
    return {}


def _get_qps(provider_name: str) -> float:
    """查询某 Provider 的 QPS 配置（默认 1）。"""
    if provider_name in _qps_cache:
        return _qps_cache[provider_name]
    config = _load_config()
    rate_limit = (config or {}).get("rate_limit", {})
    qps = float(rate_limit.get(provider_name, {}).get("qps", 1.0))
    _qps_cache[provider_name] = qps
    return qps


def _get_store() -> DuckDBStore:
    """全局 DuckDBStore 单例。"""
    global _store
    if _store is None:
        config = _load_config()
        cache_conf = (config or {}).get("cache", {})
        db_path = cache_conf.get("path", "./data/cache.db")
        _store = DuckDBStore(db_path=db_path)
    return _store


def _get_ttl(freq: Freq) -> int:
    """查询某粒度的缓存 TTL（默认 1 分钟）。"""
    config = _load_config()
    ttl = ((config or {}).get("cache", {}).get("ttl_seconds", {})).get(freq.value)
    return int(ttl) if ttl is not None else 60


# =============================================================================
# GlobalRateLimiter（令牌桶，线程安全）
# =============================================================================

class _TokenBucket:
    """简单令牌桶：每 1/qps 秒补充 1 个令牌，容量 1（不可突发）。"""

    def __init__(self, qps: float):
        self.qps = max(qps, 1e-9)
        self.capacity = 1
        self.tokens = 1.0
        self.last_refill = time.monotonic()

    def try_acquire(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.last_refill) * self.qps)
        self.last_refill = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False

    def wait_time(self) -> float:
        """距下次有令牌的等待秒数。"""
        return max(0.0, (1.0 - self.tokens) / self.qps)


class GlobalRateLimiter:
    """以 provider_name 为粒度的全局限流协调器（单例）。

    多个 ProviderChain 可能共享同一底层 SDK（如 akshare 同时是
    a_stock 主源与 fx 备源），实例级限流会在并发时叠加放大真实请求量，
    因此统一在此协调（technologyArchitecture.md 第 3.5 节）。
    """

    _instance: Optional["GlobalRateLimiter"] = None

    def __init__(self):
        self._buckets: dict = {}
        self._lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "GlobalRateLimiter":
        if cls._instance is None:
            cls._instance = GlobalRateLimiter()
        return cls._instance

    def acquire(self, provider_name: str, timeout_seconds: float = 5.0) -> bool:
        """尝试获取令牌；超时返回 False（调用方决定抛错或跳过）。"""
        qps = _get_qps(provider_name)
        with self._lock:
            bucket = self._buckets.get(provider_name)
            if bucket is None or abs(bucket.qps - qps) > 1e-9:
                bucket = _TokenBucket(qps)
                self._buckets[provider_name] = bucket
            if bucket.try_acquire():
                return True
            wait = bucket.wait_time()

        # 等待期间释放锁（允许其他线程检查）
        if wait <= timeout_seconds:
            time.sleep(wait)
            with self._lock:
                bucket = self._buckets[provider_name]
                return bucket.try_acquire()
        return False

    def release(self, provider_name: str) -> None:
        """令牌桶无需显式归还（时间驱动补充），保留为兼容占位。"""
        return

    def reset(self) -> None:
        """清空全部令牌桶（测试用）。"""
        with self._lock:
            self._buckets.clear()


def reset_middleware_state() -> None:
    """重置全局状态（测试隔离用）。"""
    global _store, _config_mtime, _qps_cache
    _store = None
    _config_mtime = None
    _qps_cache.clear()
    GlobalRateLimiter.get_instance().reset()


# =============================================================================
# rate_limited 装饰器
# =============================================================================

def rate_limited(provider_name: str):
    """按 data_sources.yaml 的 rate_limit 配置节流；超时抛 ProviderError。"""

    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            limiter = GlobalRateLimiter.get_instance()
            if not limiter.acquire(provider_name):
                raise ProviderError(
                    message="请求超出发送频率限制（rate limit 超时）",
                    context={"provider_name": provider_name, "qps": _get_qps(provider_name)},
                )
            return func(*args, **kwargs)

        return wrapper

    return decorator


# =============================================================================
# cache_first 装饰器
# =============================================================================

def cache_first(freq: Freq):
    """cache-first 策略装饰器，作用于 get_ohlcv 类方法。

    签名约定（api.md 第 7 节）：func(self, symbol, start, end, ...)
    缓存 key: f"{symbol}_{freq.value}_{start.date()}_{end.date()}"
    命中且未过期（TTL 按 freq 配置）时直接返回缓存 DataFrame，不调用被装饰函数。
    """

    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(self, symbol: str, start: datetime, end: datetime, *args, **kwargs):
            store = _get_store()
            key = f"{symbol}_{freq.value}_{start.date()}_{end.date()}"
            ttl = _get_ttl(freq)

            cached_at = store.get_cache_timestamp(key)
            if cached_at is not None and datetime.now(timezone.utc) - cached_at < timedelta(seconds=ttl):
                df = store.query_ohlcv(symbol, freq, start, end)
                if not df.empty:
                    logger.debug("cache hit: %s", key, extra={"key": key})
                    return df

            result = func(self, symbol, start, end, *args, **kwargs)

            if isinstance(result, list) and result and hasattr(result[0], "model_dump"):
                store.upsert_ohlcv(result)
                store.set_cache_timestamp(key)
            return result

        return wrapper

    return decorator
