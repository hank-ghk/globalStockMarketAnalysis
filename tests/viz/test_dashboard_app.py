"""Task 4.3 / 4.4: Dashboard 验收测试（streamlit AppTest 无头运行）。

验收标准：
- dashboard 本地可启动无报错（AppTest 自动化验证，替代人工 streamlit run）
- 情绪传导链展示四段状态
- 人为将 Provider 置为 UNHEALTHY，健康面板对应显示状态变化
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from pathlib import Path

from src.providers.base import Freq
from src.providers.failover import CircuitBreaker


def utc(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


def make_ohlcv_df(symbol, base=100.0, n=5, trend=0.01):
    rows = []
    for i in range(n):
        rows.append({
            "symbol": symbol, "dt": utc(2024, 1, 2) + timedelta(days=i),
            "open_": base + i, "high": base + i + 1, "low": base + i - 1,
            "close": base + i * (1 + trend), "close_adj": base + i * (1 + trend),
            "volume": 1e6, "freq": "1d", "source": "fake", "flag": None,
        })
    return pd.DataFrame(rows)


def make_sentiment_df(n=3):
    return pd.DataFrame({
        "indicator_name": ["northbound_funds"] * n,
        "dt": [utc(2024, 1, 2) + timedelta(days=i) for i in range(n)],
        "value": [8e8, 5e8, -2e8],
        "source": ["akshare"] * n,
    })


@pytest.fixture(autouse=True)
def mock_data_sources(monkeypatch):
    """Mock repository 数据源，避免 AppTest 触发真实网络请求。"""
    import src.viz.relay_chain as rc

    def fake_fetch_ohlcv(symbol, start, end, freq, exclude_suspended=True):
        base = {"US.SPY": 4500.0, "HK.HSI": 16000.0, "CN.SH000001": 3000.0}[symbol]
        return make_ohlcv_df(symbol, base=base), "OK"

    def fake_fetch_sentiment(indicator, start, end):
        return make_sentiment_df(), "OK"

    monkeypatch.setattr("src.viz.relay_chain.fetch_ohlcv", fake_fetch_ohlcv)
    monkeypatch.setattr("src.viz.relay_chain.fetch_sentiment", fake_fetch_sentiment)


class TestDashboard:
    def test_dashboard_starts_without_exception(self):
        """验收：dashboard 可启动无报错。"""
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).parent.parent.parent / "src/viz/dashboard.py"), default_timeout=30)
        at.run()
        assert not at.exception, f"dashboard 运行异常: {at.exception}"

    def test_title_rendered(self):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).parent.parent.parent / "src/viz/dashboard.py"), default_timeout=30)
        at.run()
        titles = [t.value for t in at.title]
        assert any("Global Market Relay Pulse" in t for t in titles)

    def test_relay_chain_four_nodes(self):
        """验收：传导链渲染美股/恒指/北向/A股 四段。"""
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).parent.parent.parent / "src/viz/dashboard.py"), default_timeout=30)
        at.run()
        subs = [s.value for s in at.subheader]
        for expected in ["美股 SPY", "恒生指数", "北向资金", "A股 上证"]:
            assert expected in subs, f"缺少传导链节点 {expected}"

    def test_health_panel_shows_unhealthy(self):
        """验收：人为置 UNHEALTHY 后健康面板显示对应状态。"""
        from streamlit.testing.v1 import AppTest

        # 对全局熔断器单例触发熔断（连续 3 次失败）
        from src.providers.failover import get_circuit_breaker
        cb = get_circuit_breaker()
        cb.reset()
        cb.record_failure("akshare")
        cb.record_failure("akshare")
        cb.record_failure("akshare")
        assert cb.get_state("akshare").value == "UNHEALTHY"
        try:
            at = AppTest.from_file(str(Path(__file__).parent.parent.parent / "src/viz/dashboard.py"), default_timeout=30)
            at.run()
            assert not at.exception
            # 健康面板区域包含 UNHEALTHY 文本
            markdowns = " ".join(m.value for m in at.markdown)
            assert "UNHEALTHY" in markdowns
            assert "akshare" in markdowns
        finally:
            cb.reset()  # 清理全局状态，避免污染其他测试
