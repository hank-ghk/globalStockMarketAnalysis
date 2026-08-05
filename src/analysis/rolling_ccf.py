# =============================================================================
# Global Market Relay Pulse - 滚动互相关模型 (Task 5.1)
# =============================================================================
"""滚动互相关函数（Rolling CCF）。

业务背景（design.md 第 7 节）：监测板块间传导速度的动态变化——
美股 ETF 与 A 股板块的 Lead-Lag 关系会随时间漂移（牛市传导快、熊市传导慢）。

符号约定（api.md 第 8 节，glossary 已落定）：
    best_lag 为正值代表 series_a 领先 series_b（a 在 k 期前的变化与 b 当前值相关）；
    负值反之。

实现：滑动窗口内对 lag ∈ [-max_lag, +max_lag] 计算 corr(a.shift(lag), b)，
取相关系数绝对值最大处的 lag 为 best_lag。窗口的 dt 取窗口结束时刻。
"""
import logging

import numpy as np
import pandas as pd

from ..exceptions import InsufficientDataError

logger = logging.getLogger("src.analysis.rolling_ccf")


def rolling_ccf(
    series_a: pd.Series,
    series_b: pd.Series,
    window: int,
    max_lag: int,
) -> pd.DataFrame:
    """滚动窗口互相关，输出动态 Lead-Lag 阶数序列。

    Args:
        series_a: 序列 A（如美股 ETF 收益率）
        series_b: 序列 B（如 A 股板块收益率）
        window: 滚动窗口大小（期数）
        max_lag: 最大滞后阶数（搜索范围 [-max_lag, +max_lag]）

    Returns:
        DataFrame 列 [dt, best_lag, max_corr]：
            dt        - 窗口结束时刻
            best_lag  - 相关系数绝对值最大处的 lag（正值 = a 领先 b）
            max_corr  - 该 lag 下的相关系数

    Raises:
        InsufficientDataError: 行数 < window + 2*max_lag
    """
    if window < 2:
        raise ValueError("window 必须 >= 2")
    if max_lag < 1:
        raise ValueError("max_lag 必须 >= 1")

    if series_a is None or series_b is None:
        raise InsufficientDataError(
            message="rolling_ccf 输入序列为空",
            expected_rows=window + 2 * max_lag,
            actual_rows=0,
        )

    df = pd.concat(
        [series_a.rename("a"), series_b.rename("b")], axis=1
    ).dropna()
    if len(df) < window + 2 * max_lag:
        raise InsufficientDataError(
            message="rolling_ccf 输入行数不足（对齐后）",
            expected_rows=window + 2 * max_lag,
            actual_rows=len(df),
            context={"window": window, "max_lag": max_lag},
        )

    results = []
    for start in range(len(df) - window + 1):
        end = start + window
        win = df.iloc[start:end]
        best_lag: int | None = None
        best_corr = 0.0
        for lag in range(-max_lag, max_lag + 1):
            corr = win["a"].shift(lag).corr(win["b"])
            if corr is not None and abs(corr) > abs(best_corr):
                best_corr = float(corr)
                best_lag = lag
        results.append(
            {
                "dt": df.index[end - 1],
                "best_lag": best_lag if best_lag is not None else 0,
                "max_corr": best_corr,
            }
        )

    return pd.DataFrame(results, columns=["dt", "best_lag", "max_corr"])
