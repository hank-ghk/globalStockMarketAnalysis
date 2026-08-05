"""Task 3.2 / 3.3: PCR/VIF 模型单元测试。

用已知数学性质的构造数据验证（test-plan.md 第 5 节）：
- 独立随机变量 -> VIF ≈ 1
- x2 = x1*0.99 + noise 强共线性 -> VIF 显著偏高
- y = 2*x1 + 3*x2 + noise 已知线性关系 -> 系数方向正确
"""
import numpy as np
import pandas as pd
import pytest

from src.analysis.pcr_model import calc_vif, fit_pcr_model
from src.exceptions import InsufficientDataError


def make_df(n=200, seed=42):
    """生成独立特征 + 目标的基础数据。"""
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0, 1, n)
    x2 = rng.normal(0, 1, n)
    x3 = rng.normal(0, 1, n)
    y = 2.0 * x1 + 3.0 * x2 + 0.5 * x3 + rng.normal(0, 0.5, n)
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    return pd.DataFrame({"x1": x1, "x2": x2, "x3": x3, "y": y}, index=idx)


def make_collinear_df(n=200, seed=7):
    """x2 与 x1 强共线性（x2 = 0.99*x1 + tiny noise），x3 独立。"""
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0, 1, n)
    x2 = 0.99 * x1 + rng.normal(0, 0.01, n)
    x3 = rng.normal(0, 1, n)
    y = 2.0 * x1 + 0.5 * x3 + rng.normal(0, 0.3, n)
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    return pd.DataFrame({"x1": x1, "x2": x2, "x3": x3, "y": y}, index=idx)


# =============================================================================
# calc_vif
# =============================================================================

class TestCalcVif:
    def test_independent_features_vif_near_1(self):
        """验收：完全独立的随机变量 VIF 接近 1。"""
        vif = calc_vif(make_df(), ["x1", "x2", "x3"])
        assert list(vif.columns) == ["feature", "vif"]
        assert (vif["vif"] < 3.0).all(), f"VIF 过高: {vif}"

    def test_collinear_features_vif_high(self):
        """验收：x2 = 0.99*x1 + noise 时 VIF 显著偏高（>10）。"""
        vif = calc_vif(make_collinear_df(), ["x1", "x2", "x3"])
        by_feature = vif.set_index("feature")["vif"]
        assert by_feature["x1"] > 10, f"x1 VIF={by_feature['x1']} 应为高共线性"
        assert by_feature["x2"] > 10
        assert by_feature["x3"] < 5  # 独立变量 VIF 正常

    def test_vif_sorted_descending(self):
        vif = calc_vif(make_collinear_df(), ["x1", "x2", "x3"])
        assert list(vif["vif"]) == sorted(vif["vif"], reverse=True)

    def test_single_feature_vif_is_1(self):
        vif = calc_vif(make_df(), ["x1"])
        assert vif["vif"].iloc[0] == 1.0

    def test_insufficient_rows_raises(self):
        """验收：行数 < min_rows 抛 InsufficientDataError。"""
        df = make_df(n=20)
        with pytest.raises(InsufficientDataError) as exc:
            calc_vif(df, ["x1", "x2"], min_rows=30)
        assert exc.value.context["actual_rows"] == 20

    def test_missing_column_raises_key_error(self):
        with pytest.raises(KeyError):
            calc_vif(make_df(), ["x1", "x_not_exist"])

    def test_nan_rows_dropped(self):
        df = make_df()
        df.loc[df.index[:5], "x1"] = np.nan
        vif = calc_vif(df, ["x1", "x2", "x3"])
        assert not vif.empty


# =============================================================================
# fit_pcr_model
# =============================================================================

class TestFitPcr:
    def test_linear_relationship_coefficients_direction(self):
        """验收：y = 2*x1 + 3*x2 + noise，系数方向正确。"""
        df = make_df()
        result = fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2", "x3"])
        assert result.coefficients["x1"] > 0
        assert result.coefficients["x2"] > 0
        assert 0.0 < result.r_squared <= 1.0
        assert result.dropped_features == []

    def test_risk_factor_scores_is_series(self):
        df = make_df()
        result = fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2", "x3"])
        assert isinstance(result.risk_factor_scores, pd.Series)
        assert len(result.risk_factor_scores) == len(df)
        assert result.trained_at.tzinfo is not None  # UTC

    def test_collinear_feature_dropped(self):
        """验收：强共线性变量被 VIF 剔除。"""
        df = make_collinear_df()
        result = fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2", "x3"])
        assert "x2" in result.dropped_features or "x1" in result.dropped_features
        # 被剔除的变量不出现在系数中
        assert not set(result.dropped_features) & set(result.coefficients.keys())
        assert 0.0 < result.r_squared <= 1.0

    def test_all_collinear_keeps_one_feature(self):
        """共线性剔除最多保留 1 个变量（VIF 循环保证 >= 1），不抛错且可回归。"""
        rng = np.random.default_rng(1)
        n = 100
        x1 = rng.normal(0, 1, n)
        x2 = 1.0001 * x1  # 精确共线（零噪声）
        y = x1 + rng.normal(0, 0.1, n)
        idx = pd.date_range("2024-01-01", periods=n, freq="B")
        df = pd.DataFrame({"x1": x1, "x2": x2, "y": y}, index=idx)
        result = fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2"])
        assert len(result.coefficients) == 1  # 只剩 1 个变量
        assert len(result.dropped_features) == 1
        assert result.r_squared > 0.5  # x1 仍解释 y

    def test_all_zero_variance_raises(self):
        """验收：全部特征零方差（标准化不可行）-> InsufficientDataError。"""
        n = 100
        idx = pd.date_range("2024-01-01", periods=n, freq="B")
        df = pd.DataFrame(
            {"x1": np.full(n, 1.0), "x2": np.full(n, 2.0), "y": np.random.default_rng(0).normal(0, 1, n)},
            index=idx,
        )
        with pytest.raises(InsufficientDataError):
            fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2"])

    def test_insufficient_rows_raises(self):
        """验收：行数 < min_rows（默认 60）抛 InsufficientDataError。"""
        df = make_df(n=40)
        with pytest.raises(InsufficientDataError):
            fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2"])

    def test_nan_rows_dropped_then_insufficient(self):
        """验收：含 NaN 剔除后仍不足 -> InsufficientDataError。"""
        df = make_df(n=80)
        df.loc[df.index[:50], "x1"] = np.nan  # 剔除后剩 30 行 < 60
        with pytest.raises(InsufficientDataError) as exc:
            fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2", "x3"])
        assert exc.value.context["actual_rows"] == 30

    def test_nan_rows_dropped_still_works(self):
        """含少量 NaN 剔除后行数足够 -> 正常训练。"""
        df = make_df(n=200)
        df.loc[df.index[:5], "x1"] = np.nan
        result = fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2", "x3"])
        assert len(result.risk_factor_scores) == 195

    def test_missing_column_raises_key_error(self):
        with pytest.raises(KeyError):
            fit_pcr_model(make_df(), target_col="y", feature_cols=["x1", "nope"])

    def test_empty_df_raises(self):
        with pytest.raises(InsufficientDataError):
            fit_pcr_model(pd.DataFrame(), target_col="y", feature_cols=["x1"])

    def test_r_squared_reasonable_on_collinear(self):
        """共线性数据上 PCR 仍产出合理 R²（非 NaN）。"""
        df = make_collinear_df()
        result = fit_pcr_model(df, target_col="y", feature_cols=["x1", "x2", "x3"])
        assert result.r_squared == result.r_squared  # 非 NaN
        assert 0.5 < result.r_squared <= 1.0  # x1+x3 解释大部分方差
