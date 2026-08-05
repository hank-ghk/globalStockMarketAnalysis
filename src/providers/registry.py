# =============================================================================
# Global Market Relay Pulse - Registry / ProviderChain (Task 1.7)
# =============================================================================
"""Provider 注册表与故障转移调用链。

- ProviderChain：按优先级封装 primary + fallback Provider，对外表现为单一 Provider，
  依次尝试、任一成功即返回；全部失败抛 AllProvidersFailedError（含每个失败原因）。
- get_provider_chain(data_category)：唯一对外入口，按 data_sources.yaml 装配，
  支持配置热重载（mtime 惰性检测，technologyArchitecture.md 第 3.6 节）。

熔断集成：尝试前经 CircuitBreaker.should_skip 跳过冷却期内的 Provider；
成功/失败分别 record_success / record_failure。
"""
import logging
import time
from pathlib import Path
from typing import Optional

import yaml

from ..exceptions import (
    AllProvidersFailedError,
    ConfigError,
    DataValidationError,
    ProviderError,
)
from .base import DataProvider, Freq, OHLCVRecord, SentimentRecord
from .failover import CircuitBreaker, get_circuit_breaker

logger = logging.getLogger("src.providers.registry")

_CONFIG_PATH = "config/data_sources.yaml"
_CHECK_INTERVAL_SECONDS = 60.0  # 配置 mtime 检查最小间隔（热重载）

# 全局状态
_provider_instances: dict = {}
_chains: dict = {}
_config_mtime: Optional[float] = None
_last_check_at: float = 0.0


def _provider_factory(provider_name: str) -> DataProvider:
    """按配置中的 Provider 名实例化具体 Provider（可插拔扩展点）。"""
    if provider_name in _provider_instances:
        return _provider_instances[provider_name]
    if provider_name == "akshare":
        from .akshare_provider import AkShareProvider
        instance = AkShareProvider()
    elif provider_name == "yfinance":
        from .yfinance_provider import YFinanceProvider
        instance = YFinanceProvider()
    elif provider_name == "tushare":
        from .tushare_provider import TushareProvider
        instance = TushareProvider()  # 无 TUSHARE_TOKEN 时抛 ConfigError（配置问题，热重载保留旧链）
    else:
        raise ConfigError(
            message=f"未知的 Provider 名称: '{provider_name}'",
            hint="data_sources.yaml 只能引用已实现的 Provider（akshare/yfinance/tushare）",
            context={"provider_name": provider_name},
        )
    _provider_instances[provider_name] = instance
    return instance


def _load_config_file() -> dict:
    """加载 data_sources.yaml；文件缺失/格式错误抛 ConfigError。"""
    path = Path(_CONFIG_PATH)
    if not path.exists():
        raise ConfigError(
            message="data_sources.yaml 不存在",
            hint="请先创建 config/data_sources.yaml",
            context={"path": str(path)},
        )
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ConfigError(
            message="data_sources.yaml 解析失败",
            context={"path": str(path), "error": str(e)},
        )
    if not isinstance(data, dict) or "providers" not in data:
        raise ConfigError(
            message="data_sources.yaml 缺少 'providers' 段",
            context={"path": str(path)},
        )
    return data


# =============================================================================
# ProviderChain
# =============================================================================

class ProviderChain:
    """按优先级封装 primary + fallback Provider，对外表现为单一 Provider。"""

    def __init__(
        self,
        data_category: str,
        providers: list[DataProvider],
        breaker: CircuitBreaker,
    ):
        if not providers:
            raise ConfigError(
                message=f"data_category '{data_category}' 未配置任何 Provider",
                context={"data_category": data_category},
            )
        self.data_category = data_category
        self.providers = providers
        self.breaker = breaker
        # 最近一次成功请求实际使用的 Provider 名（供 Repository 判定 DEGRADED，
        # 主源名 == providers[0].name 为 OK，否则为 DEGRADED）
        self.last_success_provider: str | None = None

    # ------------------------------------------------------------------
    def get_ohlcv(
        self,
        symbol: str,
        start,
        end,
        freq: Freq,
    ) -> list[OHLCVRecord]:
        failures = []
        for provider in self.providers:
            if self.breaker.should_skip(provider.name):
                failures.append(
                    {"provider": provider.name, "error": "circuit open (skipped)"}
                )
                continue
            try:
                records = provider.get_ohlcv(symbol, start, end, freq)
                self.breaker.record_success(provider.name)
                self.last_success_provider = provider.name
                return records
            except NotImplementedError as e:
                failures.append(
                    {"provider": provider.name, "error": str(e), "type": "not_implemented"}
                )
            except (ProviderError, DataValidationError) as e:
                self.breaker.record_failure(provider.name)
                failures.append(
                    {"provider": provider.name, "error": str(e), "type": type(e).__name__}
                )
        raise AllProvidersFailedError(
            message=f"data_category '{self.data_category}' 全部 Provider 获取行情失败: {symbol}",
            failures=failures,
            context={"symbol": symbol, "data_category": self.data_category, "freq": freq.value},
        )

    def get_sentiment(
        self,
        indicator_name: str,
        start,
        end,
    ) -> list[SentimentRecord]:
        failures = []
        for provider in self.providers:
            if self.breaker.should_skip(provider.name):
                failures.append(
                    {"provider": provider.name, "error": "circuit open (skipped)"}
                )
                continue
            try:
                records = provider.get_sentiment(indicator_name, start, end)
                self.breaker.record_success(provider.name)
                self.last_success_provider = provider.name
                return records
            except NotImplementedError as e:
                failures.append(
                    {"provider": provider.name, "error": str(e), "type": "not_implemented"}
                )
            except (ProviderError, DataValidationError) as e:
                self.breaker.record_failure(provider.name)
                failures.append(
                    {"provider": provider.name, "error": str(e), "type": type(e).__name__}
                )
        raise AllProvidersFailedError(
            message=f"data_category '{self.data_category}' 全部 Provider 获取情绪指标失败: {indicator_name}",
            failures=failures,
            context={"indicator_name": indicator_name, "data_category": self.data_category},
        )

    def get_realtime_snapshot(self, symbols: list[str]) -> list[OHLCVRecord]:
        failures = []
        for provider in self.providers:
            if self.breaker.should_skip(provider.name):
                failures.append(
                    {"provider": provider.name, "error": "circuit open (skipped)"}
                )
                continue
            try:
                records = provider.get_realtime_snapshot(symbols)
                self.breaker.record_success(provider.name)
                self.last_success_provider = provider.name
                return records
            except NotImplementedError as e:
                failures.append(
                    {"provider": provider.name, "error": str(e), "type": "not_implemented"}
                )
            except (ProviderError, DataValidationError) as e:
                self.breaker.record_failure(provider.name)
                failures.append(
                    {"provider": provider.name, "error": str(e), "type": type(e).__name__}
                )
        raise AllProvidersFailedError(
            message=f"data_category '{self.data_category}' 全部 Provider 实时快照失败: {symbols}",
            failures=failures,
            context={"symbols": symbols, "data_category": self.data_category},
        )


# =============================================================================
# Registry（配置装配 + 热重载）
# =============================================================================

def _build_chain(data_category: str, config: dict, breaker: CircuitBreaker) -> ProviderChain:
    """按配置为单个 data_category 装配 ProviderChain。"""
    entry = config["providers"].get(data_category)
    if entry is None:
        raise ConfigError(
            message=f"data_category '{data_category}' 不在 data_sources.yaml 中",
            context={"data_category": data_category, "available": list(config["providers"].keys())},
        )
    if not isinstance(entry, dict) or "primary" not in entry:
        raise ConfigError(
            message=f"data_category '{data_category}' 配置缺少 'primary' 字段",
            context={"data_category": data_category},
        )
    primary = _provider_factory(entry["primary"])
    fallbacks = []
    for name in entry.get("fallback", []):
        try:
            fallbacks.append(_provider_factory(name))
        except ConfigError as e:
            # 备源无法初始化（如 tushare 缺 TUSHARE_TOKEN）→ 降级跳过，不影响主源
            logger.warning("备源 %s 初始化失败，降级跳过: %s", name, e)
    return ProviderChain(data_category, [primary, *fallbacks], breaker)


def _rebuild_chains(breaker: CircuitBreaker) -> None:
    """重建全部 ProviderChain；重建失败保留旧链并记录日志（热重载安全）。"""
    global _chains, _config_mtime
    try:
        config = _load_config_file()
        new_chains = {}
        for category in config["providers"]:
            new_chains[category] = _build_chain(category, config, breaker)
    except ConfigError as e:
        logger.error("热重载配置失败，保留旧配置: %s", e)
        return
    _chains = new_chains
    try:
        _config_mtime = Path(_CONFIG_PATH).stat().st_mtime
    except OSError:
        pass


def get_provider_chain(data_category: str) -> ProviderChain:
    """唯一对外入口（api.md 第 4 节）。

    惰性检查配置文件 mtime（至少间隔 _CHECK_INTERVAL_SECONDS 一次），
    检测到变更后重建调用链；data_category 不存在时抛 ConfigError。
    """
    global _last_check_at
    breaker = get_circuit_breaker()

    now = time.monotonic()
    if now - _last_check_at >= _CHECK_INTERVAL_SECONDS:
        _last_check_at = now
        try:
            mtime = Path(_CONFIG_PATH).stat().st_mtime
        except OSError:
            mtime = None
        if mtime is not None and mtime != _config_mtime:
            _rebuild_chains(breaker)
        elif not _chains:
            _rebuild_chains(breaker)

    if data_category not in _chains:
        raise ConfigError(
            message=f"data_category '{data_category}' 不在 data_sources.yaml 中",
            context={"data_category": data_category, "available": list(_chains.keys())},
        )
    return _chains[data_category]


def reset_registry() -> None:
    """清空全局注册表（测试隔离用）。"""
    global _provider_instances, _chains, _config_mtime, _last_check_at
    _provider_instances = {}
    _chains = {}
    _config_mtime = None
    _last_check_at = 0.0
