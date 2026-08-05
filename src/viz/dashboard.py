# =============================================================================
# Global Market Relay Pulse - Streamlit Dashboard 主入口 (Task 4.3)
# =============================================================================
"""Streamlit Dashboard 主入口。

职责（technologyArchitecture.md 第 7 节）：
- 唯一入口，编排页面布局
- 不写业务逻辑，只调用 analysis/ 与 repository/ 暴露的函数
- 不直接触碰数据源（无 akshare/yfinance import）

启动：streamlit run src/viz/dashboard.py
"""
import streamlit as st

# 注：入口脚本使用绝对导入（streamlit AppTest 以 exec 方式执行，相对导入不可用）
from src.sync.scheduler import get_last_poll_at, start_polling, stop_polling  # noqa: E402
from src.viz.health_panel import render_health_panel  # noqa: E402
from src.viz.relay_chain import render_relay_chain  # noqa: E402
from src.viz.resonance import render_resonance  # noqa: E402

st.set_page_config(
    page_title="Global Market Relay Pulse",
    page_icon="🌏",
    layout="wide",
)

st.title("🌏 Global Market Relay Pulse（全球股市接力脉搏）")
st.caption("免费公开数据源的情绪传导监测（伪实时 30-60 秒轮询）")

# ---------------------------------------------------------------------------
# 侧边栏：轮询控制 + 数据源健康面板
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ 伪实时轮询")
    if st.toggle("启动轮询", key="polling_toggle", help="后台线程 60 秒间隔轮询最新快照"):
        start_polling(interval_seconds=60)
        last = get_last_poll_at()
        if last:
            st.caption(f"轮询运行中 · 上次更新 {last.strftime('%H:%M:%S')} UTC")
        else:
            st.caption("轮询运行中 · 等待首轮完成…")
    else:
        stop_polling()
        st.caption("轮询已停止")

    st.divider()
    st.header("🩺 数据源健康")
    render_health_panel()

# ---------------------------------------------------------------------------
# 主区域：情绪传导链
# ---------------------------------------------------------------------------
render_relay_chain()

st.divider()
render_resonance()

st.divider()
st.caption("数据来源：AkShare / Yahoo Finance / Tushare（免费源，可能延迟）。分析结论仅供研究参考，不构成投资建议。")
