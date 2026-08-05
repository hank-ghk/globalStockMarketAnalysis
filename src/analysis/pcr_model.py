# =============================================================================
# Global Market Relay Pulse - PCR/VIF 回归模型 (Task 3.2 / 3.3)
# =============================================================================
"""主成分回归（PCR）与方差膨胀因子（VIF）检验。

业务背景（design.md 第 7 节）：多个全球市场因子（美股涨跌幅、USD/CNH 变动、
恒指夜盘涨跌幅等）高度相关，直接 OLS 回归会因共线性失真。本模块：
1. VIF 检验：循环剔除 VIF > 阈值的变量，解决共线性
2. 主成分回归：标准化后 PCA（numpy SVD 实现，不引入 sklearn 依赖）降维，
   用主成分对目标（A 股开盘缺口）回归，输出风险因子得分与还原系数

输入约定：宽表 DataFrame（index = 交易日），列 = target + features。
要求已通过 trading_calendar.align_trading_days 对齐（不含 NaN）。
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from statsmodels.api import OLS, add_constant

from ..exceptions import InsufficientDataError

logger = logging.getLogger("src.analysis.pcr_model")

_DEFAULT_VIF_THRESHOLD = 10.0


# =============================================================================
# PCRResult
# =============================================================================

@dataclass
class PCRResult:
    """fit_pcr_model 返回值。risk_factor_scores 为全局风险因子得分序列（按dt）。"""

    risk_factor_scores: pd.Series
    coefficients: dict  # {feature: coeff}（标准化空间系数，符号表示影响方向）
    r_squared: float
    dropped_features: list[str]  # 被 VIF 剔除的高共线性变量
    trained_at: datetime  # 训练时间（UTC），供模型持久化 metadata 使用
    n_components: int = field(default=0)  # 实际保留的主成分数


# =============================================================================
# VIF 检验
# =============================================================================

def calc_vif(df: pd.DataFrame, feature_cols: list[str], min_rows: int = 30) -> pd.DataFrame:
    """计算方差膨胀因子（VIF）。

    对每个 feature 用其余 features 做 OLS（带截距），VIF = 1 / (1 - R²)。
    vif > 10 通常视为高共线性（_DEFAULT_VIF_THRESHOLD）。

    Args:
        df: 宽表 DataFrame（index=交易日）
        feature_cols: 参与检验的特征列
        min_rows: 最小行数，不足抛 InsufficientDataError

    Returns:
        DataFrame 列 [feature, vif]，按 vif 降序

    Raises:
        InsufficientDataError: 行数 < min_rows，或有效特征数 < 2（无共线性可检验）
        KeyError: feature_cols 存在缺失列
    """
    _validate_columns(df, feature_cols)
    data = df[feature_cols].dropna()
    if len(data) < min_rows:
        raise InsufficientDataError(
            message="VIF 检验数据行数不足",
            expected_rows=min_rows,
            actual_rows=len(data),
            context={"feature_cols": feature_cols},
        )
    if len(feature_cols) < 2:
        # 单特征无共线性可检验，VIF 定义为 1
        return pd.DataFrame({"feature": feature_cols, "vif": [1.0]})

    results = []
    for feature in feature_cols:
        others = [c for c in feature_cols if c != feature]
        y = data[feature].values
        X = data[others].values
        r_squared = _ols_r_squared(y, X)
        vif = 1.0 / (1.0 - r_squared) if r_squared < 1.0 else float("inf")
        results.append({"feature": feature, "vif": vif})

    out = pd.DataFrame(results).sort_values("vif", ascending=False).reset_index(drop=True)
    return out


# =============================================================================
# PCR
# =============================================================================

def fit_pcr_model(
    df: pd.DataFrame,
    target_col: str,
    feature_cols: list[str],
    vif_threshold: float = _DEFAULT_VIF_THRESHOLD,
    min_rows: int = 60,
) -> PCRResult:
    """主成分回归（PCR）。

    步骤：
        1. 剔除 target/features 含 NaN 的行（对齐后理论上无 NaN，防御处理）
        2. 行数 < min_rows 抛 InsufficientDataError
        3. VIF 循环剔除：每次剔除 VIF 最大的特征，直到全部 <= vif_threshold
        4. 剔除后无剩余特征抛 InsufficientDataError
        5. 标准化 + PCA（numpy SVD，保留解释方差 >= 95% 的主成分）
        6. OLS 回归 target ~ PCs；还原为标准化空间的特征系数

    Args:
        df: 宽表 DataFrame（index=交易日），必须已通过 align_trading_days 对齐
        target_col: 目标列（如 A 股开盘缺口收益率）
        feature_cols: 特征列（全球市场因子收益率）
        vif_threshold: VIF 阈值，默认 10.0
        min_rows: 最小行数（默认 60，约一个季度交易日）

    Returns:
        PCRResult

    Raises:
        InsufficientDataError: 行数不足 / 剔除后无剩余特征 / NaN 剔除后不足
        KeyError: 列缺失
    """
    _validate_columns(df, feature_cols + [target_col])

    # 1. NaN 剔除（防御；对齐后不应有 NaN）
    cols = feature_cols + [target_col]
    clean = df[cols].dropna()
    if len(clean) < min_rows:
        raise InsufficientDataError(
            message="PCR 训练数据行数不足（含 NaN 剔除后）",
            expected_rows=min_rows,
            actual_rows=len(clean),
            context={"target_col": target_col, "feature_cols": feature_cols},
        )

    # 2. VIF 循环剔除
    remaining = list(feature_cols)
    dropped: list[str] = []
    while len(remaining) >= 2:
        vif_df = calc_vif(clean, remaining, min_rows=1)  # 已校验过行数
        worst = vif_df.iloc[0]
        if worst["vif"] > vif_threshold:
            removed = worst["feature"]
            remaining.remove(removed)
            dropped.append(removed)
        else:
            break
    if not remaining:
        raise InsufficientDataError(
            message="全部特征因高共线性被 VIF 剔除，无剩余变量可回归",
            expected_rows=min_rows,
            actual_rows=len(clean),
            context={"dropped_features": dropped},
        )

    # 3. 标准化
    X = clean[remaining].values.astype(float)
    y = clean[target_col].values.astype(float)
    X_mean = X.mean(axis=0)
    X_std = X.std(axis=0)
    # 零方差的特征（常数列）无法标准化，防御剔除
    constant_cols = [i for i, s in enumerate(X_std) if s == 0]
    if constant_cols:
        removed_const = [remaining[i] for i in constant_cols]
        remaining = [c for i, c in enumerate(remaining) if i not in constant_cols]
        dropped.extend(removed_const)
        X = X[:, [i for i in range(X.shape[1]) if i not in constant_cols]]
        X_mean = X_mean[[i for i in range(len(X_mean)) if i not in constant_cols]]
        X_std = X_std[[i for i in range(len(X_std)) if i not in constant_cols]]
    if not remaining:
        raise InsufficientDataError(
            message="全部特征为零方差列，无法回归",
            expected_rows=min_rows,
            actual_rows=len(clean),
            context={"dropped_features": dropped},
        )
    X_std_arr = (X - X_mean) / X_std

    # 4. PCA（SVD），保留解释方差 >= 95% 的主成分（至少 1 个、最多 n_features 个）
    n_samples, n_features = X_std_arr.shape
    U, S, Vt = np.linalg.svd(X_std_arr, full_matrices=False)
    explained_var = (S**2) / (n_samples - 1)
    total_var = explained_var.sum()
    if total_var <= 0:
        n_components = 1
    else:
        ratio = np.cumsum(explained_var) / total_var
        n_components = min(n_features, max(1, int(np.searchsorted(ratio, 0.95)) + 1))
    scores = U[:, :n_components] * S[:n_components]  # 主成分得分 (n, k)

    # 5. OLS：y ~ PCs（带截距）
    X_pc = add_constant(scores, has_constant="add")
    model = OLS(y, X_pc).fit()
    r_squared = float(model.rsquared)
    pc_coeffs = model.params[1:]

    # 6. 还原标准化空间的特征系数：coeff = Vt.T @ pc_coeffs
    coeff_vec = Vt[:n_components].T @ pc_coeffs
    coefficients = {f: float(c) for f, c in zip(remaining, coeff_vec)}

    risk_scores = pd.Series(scores[:, 0], index=clean.index, name="risk_factor_score")

    return PCRResult(
        risk_factor_scores=risk_scores,
        coefficients=coefficients,
        r_squared=r_squared,
        dropped_features=dropped,
        trained_at=datetime.now(timezone.utc),
        n_components=n_components,
    )


# =============================================================================
# 内部工具
# =============================================================================

def _validate_columns(df: pd.DataFrame, cols: list[str]) -> None:
    if df is None or len(df) == 0:
        raise InsufficientDataError(
            message="输入 DataFrame 为空",
            expected_rows=1,
            actual_rows=0,
        )
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise KeyError(f"DataFrame 缺少列: {missing}")


def _ols_r_squared(y: np.ndarray, X: np.ndarray) -> float:
    """y 对 X（带截距）OLS 的 R²。"""
    X_c = add_constant(X, has_constant="add")
    try:
        return float(OLS(y, X_c).fit().rsquared)
    except Exception as e:
        logger.warning("OLS 计算失败，R² 视为 0: %s", e)
        return 0.0
