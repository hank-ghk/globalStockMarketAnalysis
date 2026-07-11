# =============================================================================
# Global Market Relay Pulse - Unified Schema (Task 0.3)
# =============================================================================
"""统一数据模型定义。所有 Provider 输出必须符合以下 schema，确保跨模块传输时格式一致。

参考文档：doc/api.md 第 1 节 "统一数据模型"
约束：任何函数涉及跨模块行情数据传输必须使用 list[OHLCVRecord]或 pd.DataFrame（列名与上述字段完全一致）。
"""

from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Protocol

from pydantic import BaseModel, field_validator


# =============================================================================
# Data Frequency Enumeration (数据粒度枚举)
# =============================================================================

class Freq(str, Enum):
    """Data frequency enumeration. 使用枚举而非字符串确保类型安全。"""
    DAILY = "1d"      # 日线
    MINUTE_1 = "1m"   # 分钟线（用于伪实时场景）


# =============================================================================
# OHLCV Record (行情数据统一模型)
# =============================================================================

class OHLCVRecord(BaseModel):
    """Unified schema for OHLCV data. 所有 Provider 必须输出此格式。"""

    symbol: str              # 统一代码，如 "CN.SH000001"（非 provider native code）
    dt: datetime             # UTC 时间戳，必须有 tzinfo

    open_: float | None = None   # Open price (使用 open_避免与关键字冲突)
    high: float | None = None
    low: float | None = None
    close: float | None = None
    close_adj: float | None = None  # Adjusted close（复权收盘价，用于收益率计算）
    volume: float | None = None

    freq: Freq              # Data frequency (1d, 1m)
    source: str             # Provider name for traceability (如 "akshare", NOT used in calc logic)
    flag: str | None = None  # Special status markers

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
