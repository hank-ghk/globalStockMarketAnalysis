# =============================================================================
# Global Market Relay Pulse - 板块共振展示组件 (Task 5.2)
# =============================================================================
"""板块共振可视化：展示美股 ETF 与 A 股板块的动态 Lead-Lag 曲线。

数据流：repository.fetch_ohlcv（日线 close_adj）-> 收益率 -> rolling_ccf
-> best_lag 序列 -> st.line_chart。

数据不足时优雅降级：捕获 InsufficientDataError 显示提示（不报错）。
"""
import logging
from datetime import datetime, timedelta, timezone

import streamlit as st

from ..analysis.rolling_ccf import rolling_ccf
from ..exceptions import InsufficientDataError
from ..providers.base import Freq
from ..sync.repository import DataStatus, fetch_ohlcv

logger = logging.getLogger("src.viz.resonance")

_LOOKBACK_DAYS = 180
_WINDOW = 30
_MAX_LAG = 10


def _returns_from_df(df) -> "object | None":
    """从标准列名 df 构造 close_adj 日收益率序列（索引为 dt）。"""
    if df is None or df.empty or "close_adj" not in df.columns:
        return None
    s = df.set_index("dt")["close_adj"].dropna()
    if len(s) < _WINDOW + 2 * _MAX_LAG + 1:
        return None
    return s.pct_change().dropna()


def render_resonance(series_a_symbol: str = "US.SPY", series_b_symbol: str = "CN.SH000001") -> None:
    """渲染动态 Lead-Lag 曲线（美股 ETF vs A 股板块）。"""
    st.header("板块共振（动态 Lead-Lag）")
    st.caption(f"{series_a_symbol}（美股） vs {series_b_symbol}（A 股）日线收益率互相关")

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=_LOOKBACK_DAYS)

    df_a, status_a = fetch_ohlcv(series_a_symbol, start, end, Freq.DAILY)
    df_b, status_b = fetch_ohlcv(series_b_symbol, start, end, Freq.DAILY)

    if status_a == DataStatus.MISSING or status_b == DataStatus.MISSING:
        st.warning("⚠️ 数据源不可用，无法计算板块共振（见侧边栏健康面板）")
        return

    ret_a = _returns_from_df(df_a)
    ret_b = _returns_from_df(df_b)
    if ret_a is None or ret_b is None or len(ret_a) < _WINDOW + 2 * _MAX_LAG:
        st.caption("历史数据不足，暂无法展示（需 ≥ 51 个对齐交易日）")
        return

    try:
        ccf = rolling_ccf(ret_a, ret_b, window=_WINDOW, max_lag=_MAX_LAG)
    except InsufficientDataError as e:
        st.caption(f"数据不足：{e.message}")
        return

    if ccf.empty:
        st.caption("无足够数据计算互相关")
        return

    st.line_chart(
        ccf.set_index("dt")["best_lag"],
        height=280,
    )
    latest_lag = int(ccf["best_lag"].iloc[-1])
    direction = "美股领先" if latest_lag > 0 else ("A 股领先" if latest_lag < 0 else "同步")
    st.caption(f"最近窗口 best_lag = {latest_lag}（正值 = {series_a_symbol} 领先；当前：{direction}）")
