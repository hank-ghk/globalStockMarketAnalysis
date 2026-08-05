# =============================================================================
# Global Market Relay Pulse - 数据源健康面板 (Task 4.4)
# =============================================================================
"""数据源健康面板组件。

数据来源：providers.failover.get_all_provider_status()（内存熔断注册表）。
注：api.md 第 9 节明确允许 viz 层调用 failover 状态查询（状态注册表，
非数据源访问，不违反依赖隔离铁律）。
"""
import streamlit as st

from ..providers.failover import ProviderHealthState, get_all_provider_status


def render_health_panel() -> None:
    """渲染各 Provider 当前状态（🟢/🔴）。"""
    statuses = get_all_provider_status()
    if not statuses:
        st.caption("暂无状态记录（尚未发起数据请求）")
        st.caption("单点风险数据：北向资金 / A股分钟线 无免费备源")
        return

    for name, state in sorted(statuses.items()):
        if state == ProviderHealthState.HEALTHY:
            st.markdown(f"🟢 **{name}**: HEALTHY")
        else:
            st.markdown(f"🔴 **{name}**: UNHEALTHY")

    st.divider()
    st.caption("⚠️ 单点风险数据（无免费备源）：北向资金 / A股分钟线")
