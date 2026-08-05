# =============================================================================
# Global Market Relay Pulse - Repository（Sync 层对外统一入口）(Task 2.2)
# =============================================================================
"""Repository 层：分析层与可视化层获取数据的唯一入口。

规范：
- 分析层/可视化层禁止直接调用 Provider 或 Registry（AGENTS.md 数据源隔离）
- fetch_ohlcv / fetch_sentiment 返回 (df, DataStatus)，DataStatus.MISSING 时
  返回空 DataFrame（优雅降级，technologyArchitecture.md 第 7.1 节），不抛
  AllProvidersFailedError
- 缓存：走 Task 1.5 的 cache_first 装饰器（cache-first，TTL 按 freq 配置）
- data_category 由 symbol_mapping 的 market 字段推导（映射表见 _MARKET_TO_CATEGORY）
"""
import logging
from datetime import datetime
from enum import Enum

import pandas as pd

from ..exceptions import AllProvidersFailedError, ConfigError
from ..providers.base import Freq, load_symbol_mapping
from ..providers.middleware import cache_first
from ..providers.registry import get_provider_chain
from .time_utils import from_utc

logger = logging.getLogger("src.sync.repository")

# market 字段 -> data_sources.yaml 的 data_category（见 api.md 第 7 节）
_MARKET_TO_CATEGORY = {
    "A 股": "a_stock",
    "港股": "hang_seng",
    "美股": "overseas_index",
    "外汇": "fx",
}

# 情绪指标 -> data_category
_SENTIMENT_TO_CATEGORY = {
    "northbound_funds": "northbound_funds",
}

# fetch_ohlcv 返回的标准列名（api.md 第 7 节）
_OHLCV_COLUMNS = ["symbol", "dt", "open_", "high", "low", "close",
                  "close_adj", "volume", "freq", "source", "flag"]


class DataStatus(str, Enum):
    OK = "OK"                # 数据完整获取（主源成功）
    DEGRADED = "DEGRADED"    # 主源失败，经 fallback 获取成功
    MISSING = "MISSING"      # 主源+全部备源失败，返回空df


# =============================================================================
# 内部工具
# =============================================================================

def _get_data_category(symbol: str) -> str:
    """根据 symbol_mapping 的 market 字段推导 data_category。"""
    mapping = load_symbol_mapping()
    entry = mapping["_by_unified"].get(symbol)
    if entry is None:
        raise ConfigError(
            message=f"统一代码 '{symbol}' 不在 symbol_mapping.yaml 中",
            context={"symbol": symbol, "available": sorted(mapping["_by_unified"].keys())},
        )
    market = entry.get("market")
    category = _MARKET_TO_CATEGORY.get(market)
    if category is None:
        raise ConfigError(
            message=f"market='{market}' 没有对应的 data_category",
            context={"symbol": symbol, "market": market},
        )
    return category


def _records_to_df(records: list, columns: list[str]) -> pd.DataFrame:
    """OHLCVRecord/SentimentRecord 列表 -> 标准列名 DataFrame（空列表保持列名完整）。

    注意：freq 为 Freq 枚举，序列化时转 .value 字符串（"1d"），
    避免 str(Freq.DAILY) == "Freq.DAILY" 的枚举 repr 问题。
    """
    if not records:
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame([r.model_dump() for r in records])
    if "freq" in df.columns:
        df["freq"] = df["freq"].apply(lambda f: f.value if hasattr(f, "value") else f)
    return df[columns]


def _make_cached_fetch(category: str, freq: Freq):
    """为指定 data_category + freq 构造带 cache_first 缓存的链调用函数。

    cache_first 按类方法签名解析 (self, symbol, start, end)，因此包装为实例方法。
    """
    class _CachedChainFetcher:
        def __init__(self, cat: str, f: Freq):
            self.category = cat
            self.freq = f

        @cache_first(freq)
        def fetch(self, symbol: str, start: datetime, end: datetime):
            chain = get_provider_chain(self.category)
            return chain.get_ohlcv(symbol, start, end, self.freq)

    return _CachedChainFetcher(category, freq).fetch


# =============================================================================
# 对外接口
# =============================================================================

def fetch_ohlcv(
    unified_symbol: str,
    start: datetime,
    end: datetime,
    freq: Freq,
    exclude_suspended: bool = True,
) -> tuple[pd.DataFrame, DataStatus]:
    """获取行情数据（含缓存与优雅降级）。详见 api.md 第 7 节。"""
    category = _get_data_category(unified_symbol)
    fetcher = _make_cached_fetch(category, freq)

    try:
        result = fetcher(unified_symbol, start, end)
    except AllProvidersFailedError as e:
        logger.warning(
            "数据源全部失败，返回 MISSING: %s", e,
            extra={"symbol": unified_symbol, "category": category},
        )
        return _records_to_df([], _OHLCV_COLUMNS), DataStatus.MISSING

    if isinstance(result, pd.DataFrame):
        # 缓存命中路径（cache_first 返回标准列名 DataFrame）
        if exclude_suspended:
            result = result[result["flag"] != "SUSPENDED"]
        return result.reset_index(drop=True), DataStatus.OK

    records = result
    if exclude_suspended:
        records = [r for r in records if r.flag != "SUSPENDED"]

    df = _records_to_df(records, _OHLCV_COLUMNS)
    df = df.sort_values("dt").reset_index(drop=True)

    # 判定状态：主源成功 OK；fallback 成功 DEGRADED
    chain = get_provider_chain(category)
    if chain.last_success_provider is not None and chain.last_success_provider != chain.providers[0].name:
        status = DataStatus.DEGRADED
    else:
        status = DataStatus.OK
    return df, status


def fetch_sentiment(
    indicator_name: str,
    start: datetime,
    end: datetime,
) -> tuple[pd.DataFrame, DataStatus]:
    """获取情绪指标（北向资金等）。详见 api.md 第 7 节。"""
    category = _SENTIMENT_TO_CATEGORY.get(indicator_name)
    if category is None:
        raise ConfigError(
            message=f"未知的情绪指标 '{indicator_name}'",
            context={"indicator_name": indicator_name, "supported": sorted(_SENTIMENT_TO_CATEGORY.keys())},
        )
    chain = get_provider_chain(category)
    columns = ["indicator_name", "dt", "value", "source"]
    try:
        records = chain.get_sentiment(indicator_name, start, end)
    except AllProvidersFailedError as e:
        logger.warning(
            "数据源全部失败，返回 MISSING: %s", e,
            extra={"indicator_name": indicator_name, "category": category},
        )
        return _records_to_df([], columns), DataStatus.MISSING

    df = _records_to_df(records, columns)
    df = df.sort_values("dt").reset_index(drop=True)
    if chain.last_success_provider is not None and chain.last_success_provider != chain.providers[0].name:
        status = DataStatus.DEGRADED
    else:
        status = DataStatus.OK
    return df, status


def to_local_time(df: pd.DataFrame, dt_col: str = "dt", tz: str = "Asia/Shanghai") -> pd.DataFrame:
    """仅供 viz 层调用：UTC 列转指定时区，返回新 DataFrame（不修改原 df）。"""
    out = df.copy()
    if dt_col in out.columns and len(out) > 0:
        out[dt_col] = pd.to_datetime(out[dt_col]).apply(lambda x: from_utc(x, tz))
    return out
