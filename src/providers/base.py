# =============================================================================
# Global Market Relay Pulse - Unified Schema (Task 0.3)
# =============================================================================
"""统一数据模型定义。所有 Provider 输出必须符合以下 schema，确保跨模块传输时格式一致。

参考文档：doc/api.md 第 1 节 "统一数据模型"
约束：任何函数涉及跨模块行情数据传输必须使用 list[OHLCVRecord]或 pd.DataFrame（列名与上述字段完全一致）。
"""

import yaml as _yaml  # type: ignore

from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from pathlib import Path as _Path
from typing import Dict as _Dict, List, Optional, Protocol

from pydantic import BaseModel, field_validator

# Import exceptions for symbol mapping errors
from ..exceptions import ConfigError  # type: ignore


# =============================================================================
# Data Frequency Enumeration (数据粒度枚举)
# =============================================================================

class Freq(str, Enum):
    """Data frequency enumeration. 使用枚举而非字符串确保类型安全。

    取值与 doc/api.md 第1节完全一致：1d / 1m / 5m / tick。
    5m 与 tick 为预留粒度（当前场景仅使用 1d 与 1m），Provider 实现可暂不支持，但必须接受该枚举值。
    """
    DAILY = "1d"      # 日线
    MINUTE_1 = "1m"   # 1分钟线（用于伪实时/加速度模型）
    MINUTE_5 = "5m"   # 5分钟线（预留）
    TICK = "tick"     # tick级（预留，当前明确不做tick级实时）


# =============================================================================
# OHLCV Record (行情数据统一模型)
# =============================================================================

class OHLCVRecord(BaseModel):
    """Unified schema for OHLCV data. 所有 Provider 必须输出此格式。"""

    symbol: str              # 统一代码，如 "CN.SH000001"（非 provider native code）
    dt: datetime             # UTC 时间戳，必须有 tzinfo

    open_: Optional[float] = None   # Open price (使用 open_避免与关键字冲突)
    high: Optional[float] = None
    low: Optional[float] = None
    close: Optional[float] = None
    close_adj: Optional[float] = None  # Adjusted close（复权收盘价，用于收益率计算）
    volume: Optional[float] = None

    freq: Freq              # Data frequency (1d, 1m)
    source: str             # Provider name for traceability (如 "akshare", NOT used in calc logic)
    flag: Optional[str] = None  # Special status markers

    @field_validator("dt")
    @classmethod
    def dt_must_be_utc(cls, v: datetime) -> datetime:
        """Validate that timestamp is timezone-aware.
        Raises ValueError if tzinfo is missing."""
        if v.tzinfo is None:
            raise ValueError(
                f"datetime must be timezone-aware (UTC), got naive datetime: {v}"
            )
        return v


# =============================================================================
# Sentiment Record (情绪/资金指标统一模型)
class SentimentRecord(BaseModel):
    """Unified schema for sentiment indicator data. 用于北向资金、两融余额等非 OHLCV 数据。"""

    indicator_name: str      # 指标名称，如 "northbound_funds" / "financing_balance"
    dt: datetime             # UTC timestamp, must have tzinfo
    value: float             # Indicator numeric value (净流入等)
    source: str              # Provider name

    @field_validator("dt")
    @classmethod
    def dt_must_be_utc(cls, v: datetime) -> datetime:
        """Validate that sentiment record timestamps are UTC."""
        if v.tzinfo is None:
            raise ValueError(
                f"datetime must be timezone-aware (UTC), got naive datetime: {v}"
            )
        return v


# =============================================================================
# Standard Flag Values (标准状态标记常量)
SUSPENDED = "SUSPENDED"    # 停牌
LIMIT_UP = "LIMIT_UP"      # 涨停
LIMIT_DOWN = "LIMIT_DOWN"  # 跌停


# =============================================================================
# Symbol Mapping Functions (Task 1.2: Symbol 映射机制)
# =============================================================================

def load_symbol_mapping(path: str = None) -> _Dict[str, any]:
    """Load and validate symbol mapping from YAML configuration file.

    Args:
        path: Path to the YAML config file. If None, uses default
              "config/symbol_mapping.yaml" relative to project root.

    Returns:
        Dictionary containing:
            - symbols: List of symbol configurations with unified_symbol/name/market/codes
            - _by_unified: Dict mapping unified_symbol -> full config (for fast lookup)

    Raises:
        ConfigError: If file is missing, empty, or has invalid schema.
    """
    if path is None:
        # Default path relative to project root
        base_dir = _Path(__file__).parent.parent.parent  # src/ -> project_root
        default_path = base_dir / "config" / "symbol_mapping.yaml"
        path = str(default_path)

    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = _yaml.safe_load(f)
    except FileNotFoundError:
        raise ConfigError(
            message=f"Symbol mapping file not found",
            hint="Run `python setup.py` or check config/symbol_mapping.yaml exists.",
            context={"path": path}
        )

    # Validate schema using helper function
    _validate_symbol_mapping_schema(data, path)

    # Build lookup index for fast symbol resolution
    result = {
        "symbols": data["symbols"],
        "_by_unified": {}  # Internal cache: unified_symbol -> full config entry
    }

    for sym_entry in data.get("symbols", []):
        unified_sym = sym_entry.get("unified_symbol")
        if unified_sym:
            result["_by_unified"][unified_sym] = sym_entry

    return result


def _validate_symbol_mapping_schema(data: dict, file_path: str) -> None:
    """Validate symbol mapping YAML schema has required fields.

    Args:
        data: Parsed YAML content as dictionary
        file_path: Original file path (for error messages)

    Raises:
        ConfigError: If validation fails with specific details about missing/invalid fields.
    """
    if not isinstance(data, dict):
        raise ConfigError(
            message="Symbol mapping config must be a YAML object",
            hint="Check that the root element is a dictionary.",
            context={"file": file_path}
        )

    symbols = data.get("symbols")
    if symbols is None:
        raise ConfigError(
            message="'symbols' list not found in symbol mapping config",
            hint="Add 'symbols:' section with your stock/index entries under it.",
            context={"file": file_path}
        )

    if not isinstance(symbols, list):
        raise ConfigError(
            message="'symbols' must be a YAML array (list)",
            hint="Each symbol should start with '- unified_symbol: ...'",
            context={"file": file_path}
        )

    required_fields = {"unified_symbol", "name", "market", "codes"}

    for i, sym in enumerate(symbols):
        if not isinstance(sym, dict):
            raise ConfigError(
                message=f"Symbol entry #{i+1} is invalid (expected object)",
                hint="Each symbol must be a YAML dictionary with keys.",
                context={"file": file_path, "entry_index": i}
            )

        missing = required_fields - set(sym.keys())
        if missing:
            raise ConfigError(
                message=f"Symbol entry #{i+1} missing required fields",
                hint=f"Add these keys to your YAML: {', '.join(sorted(missing))}",
                context={"file": file_path, "entry_index": i, "missing_fields": list(missing)}
            )

        # Validate 'codes' has at least one provider mapping
        codes = sym.get("codes", {})
        if not isinstance(codes, dict) or len(codes) == 0:
            raise ConfigError(
                message=f"Symbol '{sym.get('unified_symbol', f'#{i+1}')}' missing 'codes' mappings.",
                hint="Under codes:, add at least one provider (e.g., akshare, yfinance).",
                context={"file": file_path, "entry_index": i}
            )


# Global cache for loaded symbol mapping (initialized on first access)
_SYMBOL_MAPPING_CACHE: Optional[dict] = None

def resolve_symbol(unified_symbol: str, provider_name: str) -> str:
    """Resolve unified symbol to provider-specific code.

    Args:
        unified_symbol: Unified symbol code like "CN.SH000001" or "HK.HSI".
        provider_name: Target provider identifier (e.g., "akshare", "yfinance").

    Returns:
        Provider-native symbol string (e.g., "sh000001", "^HSI").

    Raises:
        ConfigError: If unified_symbol not found or no mapping exists for given provider.
    """
    global _SYMBOL_MAPPING_CACHE

    # Lazy initialization of cache if needed
    if _SYMBOL_MAPPING_CACHE is None:
        _SYMBOL_MAPPING_CACHE = load_symbol_mapping()

    lookup_dict = _SYMBOL_MAPPING_CACHE["_by_unified"]

    sym_entry = lookup_dict.get(unified_symbol)
    if not sym_entry:
        raise ConfigError(
            message=f"Unified symbol '{unified_symbol}' not found in mapping table.",
            hint="Check config/symbol_mapping.yaml for correct unified_symbol value.",
            context={"requested_symbol": unified_symbol, "available_symbols": list(lookup_dict.keys())}
        )

    codes = sym_entry.get("codes", {})

    provider_code = codes.get(provider_name)
    if not provider_code:
        raise ConfigError(
            message=f"Provider '{provider_name}' has no mapping for symbol '{unified_symbol}'.",
            hint="Available providers for this symbol:",
            context={"symbol": unified_symbol, "available_providers": list(codes.keys())}
        )

    return str(provider_code)  # Ensure string type (YAML can parse numbers as int/float


# =============================================================================
# DataProvider Abstract Base Class (数据提供者抽象接口)
# =============================================================================

class DataProvider(ABC):
    """Abstract base class for all data providers.

    All concrete provider implementations must implement this interface to ensure
    consistent behavior across different data sources (AkShare, yFinance, Tushare).

    类属性:
        name: Provider 唯一标识，如 "akshare", "yfinance"
        priority: 优先级数字，越小优先级越高（用于 failover 机制）
    """

    name: str = "base"      # Provider unique identifier
    priority: int = 999     # Lower number = higher priority

    @abstractmethod
    def get_ohlcv(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        freq: Freq,
    ) -> List[OHLCVRecord]:
        """获取历史行情数据。

        Args:
            symbol: 统一代码（如 "CN.SH000001"），内部自行查映射表转换为本 provider 所需格式
            start: UTC 时间范围起始，闭区间
            end: UTC 时间范围结束，闭区间
            freq: 数据粒度 (Freq.DAILY="1d", Freq.MINUTE_1="1m")

        Returns:
            按 dt 升序排列的 OHLCVRecord 列表；无数据时返回空列表（不抛异常）

        Raises:
            ProviderError: 网络请求失败、Provider API 报错
            DataValidationError: 返回数据无法通过 Schema 校验
        """
        pass

    @abstractmethod
    def get_sentiment(
        self,
        indicator_name: str,
        start: datetime,
        end: datetime,
    ) -> List[SentimentRecord]:
        """获取情绪类指标数据（北向资金、两融余额等）。

        并非所有 Provider 都支持此功能。若不支持，应抛出 NotImplementedError，
        Registry 层会捕获并跳过该 Provider 尝试 fallback。

        Args:
            indicator_name: 指标名称，如 "northbound_funds" / "financing_balance"
            start: UTC 时间范围起始，闭区间
            end: UTC 时间范围结束，闭区间

        Returns:
            SentimentRecord 列表

        Raises:
            NotImplementedError: Provider 不支持该类型指标查询
            ProviderError: 网络请求失败、API 报错
        """
        pass

    @abstractmethod
    def get_realtime_snapshot(self, symbols: List[str]) -> List[OHLCVRecord]:
        """获取最新行情快照，用于伪实时轮询场景。

        Args:
            symbols: 统一代码列表（如 ["CN.SH000001", "HK.HSI"]）

        Returns:
            OHLCVRecord 列表，dt 字段为快照获取时刻的 UTC 时间戳

        Raises:
            ProviderError: 网络请求失败、API 报错
        """
        pass

    @abstractmethod
    def is_healthy(self) -> bool:
        """健康检查。

        应为轻量级请求（如查询一个已知稳定标的的最新价），超时时间不超过 5 秒。
        超时或任何异常应返回 False，不允许阻塞主流程。

        Returns:
            True if provider is healthy and ready to serve requests, False otherwise.
        """
        pass
