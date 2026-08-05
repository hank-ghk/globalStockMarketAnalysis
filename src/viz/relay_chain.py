# =============================================================================
# Global Market Relay Pulse - 情绪传导链组件 (Task 4.3)
# =============================================================================
"""情绪传导链组件：渲染"美股 → 恒指 → 北向资金 → A股"四段状态。

数据获取唯一途径：repository（fetch_ohlcv / fetch_sentiment），不直接触碰 Provider。
展示状态（technologyArchitecture.md 第 7.1 节优雅降级）：
- 数据可用：显示最新收盘价与涨跌幅
- DEGRADED：黄色徽章（fallback 源）
- MISSING：灰色虚线节点 + 警告
"""
import logging
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from ..providers.base import Freq
from ..sync.repository import DataStatus, fetch_ohlcv, fetch_sentiment, to_local_time

logger = logging.getLogger("src.viz.relay_chain")

_RECENT_DAYS = 10


def _recent_window(days: int = _RECENT_DAYS):
    end = datetime.now(timezone.utc)
    return end - timedelta(days=days), end


def _latest_change(df: pd.DataFrame, price_col: str = "close") -> tuple[float | None, float | None]:
    """最新值与最近一日变化率（%）。(None, None) 表示数据不足。

    price_col: OHLCV 用 "close"；情绪指标（北向资金）用 "value"。
    """
    if df is None or df.empty or price_col not in df.columns:
        return None, None
    values = df.sort_values("dt")[price_col].dropna()
    if len(values) < 2:
        return float(values.iloc[-1]), None
    latest = float(values.iloc[-1])
    prev = float(values.iloc[-2])
    return latest, (latest - prev) / prev * 100.0


def _render_node(column, label: str, df: pd.DataFrame, status: DataStatus,
                 price_col: str = "close") -> None:
    """渲染传导链单个节点。"""
    price, change = _latest_change(df, price_col=price_col)
    with column:
        st.subheader(label)
        if status == DataStatus.MISSING:
            st.markdown("**数据不可用**")
            st.caption("⚠️ 主源与备源均失败")
            return
        if price is None:
            st.markdown("—")
        else:
            st.markdown(f"### {price:,.2f}")
        if change is None:
            st.caption("涨跌幅：数据不足")
        else:
            arrow = "🔼" if change >= 0 else "🔽"
            st.markdown(f"{arrow} {change:+.2f}%")
        if status == DataStatus.DEGRADED:
            st.caption("🟡 fallback 源")
        elif status == DataStatus.OK:
            st.caption("🟢 主源")


def _render_divergence(us_df: pd.DataFrame, cn_df: pd.DataFrame) -> None:
    """背离预警（基础版）：美股近 5 日涨跌 vs A 股方向相反。"""
    _, us_change = _latest_change(us_df)
    _, cn_change = _latest_change(cn_df)
    if us_change is None or cn_change is None:
        return
    if us_change >= 1.0 and cn_change < 0:
        st.error(f"⚠️ 背离预警：美股 {us_change:+.2f}% 但 A 股 {cn_change:+.2f}%（全球普涨、A 股预期低开）")
    elif us_change <= -1.0 and cn_change > 0:
        st.error(f"⚠️ 背离预警：美股 {us_change:+.2f}% 但 A 股 {cn_change:+.2f}%（全球普跌、A 股逆势）")


def render_relay_chain() -> None:
    """渲染美股 → 恒指 → 北向资金 → A股 传导链。"""
    st.header("情绪传导链")
    start, end = _recent_window()

    us_df, us_status = fetch_ohlcv("US.SPY", start, end, Freq.DAILY)
    hk_df, hk_status = fetch_ohlcv("HK.HSI", start, end, Freq.DAILY)
    cn_df, cn_status = fetch_ohlcv("CN.SH000001", start, end, Freq.DAILY)
    nb_df, nb_status = fetch_sentiment("northbound_funds", start, end)

    us_df = to_local_time(us_df) if not us_df.empty else us_df
    hk_df = to_local_time(hk_df) if not hk_df.empty else hk_df
    cn_df = to_local_time(cn_df) if not cn_df.empty else cn_df

    c1, c2, c3, c4 = st.columns(4)
    _render_node(c1, "美股 SPY", us_df, us_status)
    _render_node(c2, "恒生指数", hk_df, hk_status)
    _render_node(c3, "北向资金", nb_df, nb_status, price_col="value")
    _render_node(c4, "A股 上证", cn_df, cn_status)

    _render_divergence(us_df, cn_df)
