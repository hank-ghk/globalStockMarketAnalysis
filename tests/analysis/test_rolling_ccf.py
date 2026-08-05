"""Task 5.1: 滚动互相关（Rolling CCF）单元测试。

验收标准（developPlan Task 5.1）：
- 构造已知固定 lag 的两个序列（series_b = series_a 平移 5 期），验证输出 best_lag ≈ 5
- 滚动窗口边界处的少量误差需在测试中说明容差（test-plan.md 第 5 节）
"""
import numpy as np
import pandas as pd
import pytest

from src.analysis.rolling_ccf import rolling_ccf
from src.exceptions import InsufficientDataError


def make_series(n=120, seed=0):
    """生成随机游走序列（含趋势），作为序列 A。"""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    returns = rng.normal(0.005, 0.02, n)
    return pd.Series(np.cumsum(returns), index=idx, name="a")


class TestRollingCcf:
    def test_fixed_lag_positive(self):
        """验收：b = a.shift(5) 时 best_lag ≈ +5（a 领先 b）。"""
        a = make_series()
        b = a.shift(5).dropna()
        # 对齐索引
        common = a.index.intersection(b.index)
        a_aligned, b_aligned = a.loc[common], b.loc[common]

        result = rolling_ccf(a_aligned, b_aligned, window=30, max_lag=10)
        assert list(result.columns) == ["dt", "best_lag", "max_corr"]
        assert len(result) > 0
        # 窗口边界允许 ±1 容差（test-plan 第 5 节）
        median_lag = float(result["best_lag"].median())
        assert abs(median_lag - 5) <= 1, f"median best_lag={median_lag} 应接近 +5"

    def test_fixed_lag_negative(self):
        """b 领先 a（b = a.shift(-5) 即 b 提前 5 期）-> best_lag ≈ -5。"""
        a = make_series(seed=1)
        b = a.shift(-5).dropna()
        common = a.index.intersection(b.index)
        a_aligned, b_aligned = a.loc[common], b.loc[common]

        result = rolling_ccf(a_aligned, b_aligned, window=30, max_lag=10)
        median_lag = float(result["best_lag"].median())
        assert abs(median_lag - (-5)) <= 1, f"median best_lag={median_lag} 应接近 -5"

    def test_zero_lag_when_synchronous(self):
        """完全同步序列：best_lag ≈ 0。"""
        a = make_series(seed=2)
        b = a + np.random.default_rng(3).normal(0, 0.01, len(a))
        result = rolling_ccf(a, b, window=30, max_lag=10)
        median_lag = float(result["best_lag"].median())
        assert abs(median_lag) <= 1

    def test_max_corr_in_range(self):
        a = make_series()
        b = a.shift(3).dropna()
        common = a.index.intersection(b.index)
        result = rolling_ccf(a.loc[common], b.loc[common], window=30, max_lag=8)
        assert ((result["max_corr"].abs() <= 1.0)).all()

    def test_insufficient_rows_raises(self):
        """验收：行数 < window + 2*max_lag 抛 InsufficientDataError。"""
        a = make_series(n=30)
        with pytest.raises(InsufficientDataError):
            rolling_ccf(a, a, window=30, max_lag=10)  # 需 50 行

    def test_enough_rows_ok(self):
        a = make_series(n=120)
        result = rolling_ccf(a, a, window=30, max_lag=10)  # 需 50，120 OK
        assert len(result) == 120 - 30 + 1  # 91 个窗口

    def test_output_sorted_by_dt(self):
        a = make_series()
        b = a.shift(4).dropna()
        common = a.index.intersection(b.index)
        result = rolling_ccf(a.loc[common], b.loc[common], window=30, max_lag=10)
        dts = list(result["dt"])
        assert dts == sorted(dts)

    def test_nan_rows_dropped(self):
        a = make_series()
        b = a.shift(2)
        b.iloc[10:15] = np.nan  # 中间缺口
        result = rolling_ccf(a, b, window=30, max_lag=10)
        assert not result.empty
        assert result["best_lag"].notna().all()

    def test_invalid_params(self):
        a = make_series()
        with pytest.raises(ValueError):
            rolling_ccf(a, a, window=1, max_lag=5)
        with pytest.raises(ValueError):
            rolling_ccf(a, a, window=30, max_lag=0)

    def test_sign_convention_documented_behavior(self):
        """符号约定：+k 表示 a 领先 b（api.md 第 8 节）。"""
        a = make_series(seed=4)
        b = a.shift(7).dropna()
        common = a.index.intersection(b.index)
        result = rolling_ccf(a.loc[common], b.loc[common], window=40, max_lag=12)
        # 大多数窗口应检出正 lag（a 领先）
        positive_share = (result["best_lag"] > 0).mean()
        assert positive_share > 0.8, f"正 lag 占比 {positive_share} 应大于 0.8"
