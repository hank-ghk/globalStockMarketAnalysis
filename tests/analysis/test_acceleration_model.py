"""Task 4.1: 价格加速度模型单元测试。

验收标准（developPlan Task 4.1）：
- 单调上涨价格序列验证 Acceleration 符号符合预期
- 震荡序列验证 get_direction_signal 返回 DirectionSignal.NEUTRAL（枚举，非裸字符串）
- 输入行数 < window+5 时抛出 InsufficientDataError
"""
import numpy as np
import pandas as pd
import pytest

from src.analysis.acceleration_model import (
    DirectionSignal,
    calc_acceleration,
    calc_momentum,
    get_direction_signal,
)
from src.exceptions import InsufficientDataError


def s(values):
    return pd.Series(values, dtype=float)


class TestCalcMomentum:
    def test_constant_price_momentum_zero(self):
        mom = calc_momentum(s([100.0] * 10))
        assert mom.iloc[-1] == pytest.approx(0.0)

    def test_linear_uptrend_momentum_positive(self):
        """单调上涨：动量恒为正。"""
        mom = calc_momentum(s([100.0 + i for i in range(20)]), window=5)
        tail = mom.dropna()
        assert (tail > 0).all()

    def test_momentum_formula(self):
        """(P_t - P_t-window) / P_t-window。"""
        prices = s([100.0, 110.0, 121.0, 133.1, 146.41, 161.051])  # +10% 每期（精确值）
        mom = calc_momentum(prices, window=1)
        assert mom.iloc[-1] == pytest.approx(0.10, rel=1e-6)

    def test_insufficient_rows_raises(self):
        """行数 < window + 2 抛 InsufficientDataError。"""
        with pytest.raises(InsufficientDataError):
            calc_momentum(s([1.0, 2.0, 3.0]), window=5)


class TestCalcAcceleration:
    def test_accelerating_uptrend_positive(self):
        """加速上涨：加速度为正（增长率递增：g_t = 0.05 + 0.01*t）。"""
        prices = [100.0]
        g = 0.05
        for _ in range(25):
            prices.append(prices[-1] * (1 + g))
            g += 0.01
        acc = calc_acceleration(s(prices), window=1)
        tail = acc.dropna()
        assert len(tail) > 0
        assert (tail > 0).all()  # 验收：符号符合预期

    def test_steady_uptrend_acceleration_near_zero(self):
        """匀速上涨（增长率恒定）：加速度趋近于 0。"""
        prices = [100.0]
        for _ in range(29):
            prices.append(prices[-1] * 1.01)  # 恒定 +1%/期
        acc = calc_acceleration(s(prices), window=1)
        tail = acc.dropna()
        assert np.allclose(tail.values, 0.0, atol=1e-6)

    def test_decelerating_uptrend_negative(self):
        """涨幅递减：加速度为负（尽管价格仍上涨）。"""
        prices = s([100.0, 110.0, 115.0, 118.0, 120.0, 121.0])  # 涨幅递减
        acc = calc_acceleration(prices, window=1)
        tail = acc.dropna()
        assert len(tail) > 0
        assert (tail < 0).all()

    def test_insufficient_rows_raises(self):
        """验收：输入行数 < window + 5 抛 InsufficientDataError。"""
        with pytest.raises(InsufficientDataError):
            calc_acceleration(s([1.0] * 9), window=5)  # 9 < 10

    def test_enough_rows_ok(self):
        acc = calc_acceleration(s([1.0] * 15), window=5)  # 15 >= 10
        assert len(acc) == 15


class TestGetDirectionSignal:
    def test_strong_positive_is_bullish(self):
        signal = get_direction_signal(s([1.0, 1.5, 2.0, 1.2, 1.8]), threshold=0.5)
        assert signal == DirectionSignal.BULLISH

    def test_strong_negative_is_bearish(self):
        signal = get_direction_signal(s([-1.0, -1.5, -2.0, -1.2, -1.8]), threshold=0.5)
        assert signal == DirectionSignal.BEARISH

    def test_oscillation_is_neutral(self):
        """验收：震荡序列 -> DirectionSignal.NEUTRAL（枚举，非裸字符串）。"""
        signal = get_direction_signal(s([0.3, -0.2, 0.1, -0.4, 0.2]), threshold=0.5)
        assert signal == DirectionSignal.NEUTRAL
        assert isinstance(signal, DirectionSignal)  # 枚举而非裸字符串

    def test_small_positive_below_threshold_neutral(self):
        signal = get_direction_signal(s([0.2, 0.3, 0.1, 0.4, 0.2]), threshold=0.5)
        assert signal == DirectionSignal.NEUTRAL

    def test_uses_most_recent_values(self):
        """只取最近 min_rows 个非空值。"""
        # 前 20 个大幅上涨，后 5 个中性 -> 判定只看最近 5 个 -> NEUTRAL
        series = s([10.0] * 20 + [0.2, 0.1, -0.1, 0.3, 0.0])
        assert get_direction_signal(series, threshold=0.5, min_rows=5) == DirectionSignal.NEUTRAL

    def test_nan_values_dropped(self):
        series = s([np.nan, 2.0, np.nan, 1.5, 2.2, 1.8, np.nan])
        signal = get_direction_signal(series, threshold=0.5, min_rows=4)
        assert signal == DirectionSignal.BULLISH

    def test_insufficient_rows_raises(self):
        """非空值不足 -> InsufficientDataError。"""
        with pytest.raises(InsufficientDataError):
            get_direction_signal(s([0.1, 0.2]), threshold=0.5, min_rows=5)

    def test_invalid_threshold_raises(self):
        with pytest.raises(ValueError):
            get_direction_signal(s([0.1] * 10), threshold=0.0)

    def test_empty_series_raises(self):
        with pytest.raises(InsufficientDataError):
            get_direction_signal(s([]), threshold=0.5)
