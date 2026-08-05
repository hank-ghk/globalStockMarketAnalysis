# =============================================================================
# Global Market Relay Pulse - 价格加速度模型 (Task 4.1)
# =============================================================================
"""价格动量与加速度模型。

业务背景（design.md 第 7 节）：09:00-09:30 分钟级价格序列上，用价格加速度
（动量的一阶差分）捕捉真实资金驱动的情绪爆发，过滤假突破。

公式：
    momentum(P, w)[t] = (P_t - P_t-w) / P_t-w
    acceleration(P, w)[t] = momentum[t] - momentum[t-1]
    direction：加速度序列最近 min_rows 个非空值的均值，按 threshold 判定
    BULLISH / BEARISH / NEUTRAL（DirectionSignal 枚举，禁止裸字符串）
"""
import logging
from enum import Enum

import numpy as np
import pandas as pd

from ..exceptions import InsufficientDataError

logger = logging.getLogger("src.analysis.acceleration_model")


class DirectionSignal(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


def calc_momentum(price_series: pd.Series, window: int = 5) -> pd.Series:
    """价格动量：(P_t - P_t-window) / P_t-window。

    Args:
        price_series: 价格序列（升序）
        window: 动量窗口

    Returns:
        与输入等长的 Series（前 window 个值为 NaN）

    Raises:
        InsufficientDataError: 行数 < window + 2
    """
    if window < 1:
        raise ValueError("window 必须 >= 1")
    _check_length(price_series, window + 2, "calc_momentum")
    return price_series.pct_change(periods=window)


def calc_acceleration(price_series: pd.Series, window: int = 5) -> pd.Series:
    """价格加速度：动量的一阶差分 momentum_t - momentum_t-1。

    Args:
        price_series: 价格序列（升序）
        window: 动量窗口

    Returns:
        与输入等长的 Series（前 window+1 个值为 NaN）

    Raises:
        InsufficientDataError: 行数 < window + 5（developPlan Task 4.1 验收标准）
    """
    if window < 1:
        raise ValueError("window 必须 >= 1")
    _check_length(price_series, window + 5, "calc_acceleration")
    momentum = calc_momentum(price_series, window=window)
    return momentum.diff()


def get_direction_signal(
    acceleration_series: pd.Series,
    threshold: float,
    min_rows: int = 5,
) -> DirectionSignal:
    """根据加速度序列判定方向信号。

    判定规则：取最近 min_rows 个非空值的均值
        mean > +threshold  -> BULLISH
        mean < -threshold  -> BEARISH
        否则               -> NEUTRAL

    Args:
        acceleration_series: 加速度序列（calc_acceleration 输出）
        threshold: 方向判定阈值（正数）
        min_rows: 参与判定的最近非空值数量下限

    Returns:
        DirectionSignal 枚举（禁止返回裸字符串）

    Raises:
        InsufficientDataError: 非空值数量 < min_rows
        ValueError: threshold <= 0
    """
    if threshold <= 0:
        raise ValueError("threshold 必须 > 0")
    values = acceleration_series.dropna().tail(min_rows)
    if len(values) < min_rows:
        raise InsufficientDataError(
            message="加速度序列非空值数量不足，无法判定方向",
            expected_rows=min_rows,
            actual_rows=len(values),
            context={"threshold": threshold},
        )
    mean = float(values.mean())
    if mean > threshold:
        return DirectionSignal.BULLISH
    if mean < -threshold:
        return DirectionSignal.BEARISH
    return DirectionSignal.NEUTRAL


def _check_length(series: pd.Series, min_required: int, func_name: str) -> None:
    if series is None or len(series) < min_required:
        raise InsufficientDataError(
            message=f"{func_name} 输入序列长度不足",
            expected_rows=min_required,
            actual_rows=len(series) if series is not None else 0,
        )
