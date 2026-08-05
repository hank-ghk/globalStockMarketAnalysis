"""Task 4.3 / 4.4: Dashboard 验收测试（streamlit AppTest 无头运行）。

验收标准：
- dashboard 本地可启动无报错（AppTest 自动化验证，替代人工 streamlit run）
- 情绪传导链展示四段状态
- 人为将 Provider 置为 UNHEALTHY，健康面板对应显示状态变化
"""
from datetime import datetime, timedelta, timezone

import numpy as np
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
    def test_resonance_degraded_with_insufficient_data(self):
        """数据不足时板块共振优雅降级（显示提示，不报错）。"""
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).parent.parent.parent / "src/viz/dashboard.py"), default_timeout=30)
        at.run()
        assert not at.exception
        headers = " ".join(h.value for h in at.header)
        assert "板块共振" in headers
        captions = " ".join(c.value for c in at.caption)
        assert "数据不足" in captions or "不可用" in captions

    def test_resonance_renders_line_chart(self, monkeypatch):
        """足够历史数据时渲染 Lead-Lag 曲线。"""
        import src.viz.resonance as resonance

        # 60 个交易日的随机游走
        rng = np.random.default_rng(5)
        n = 80
        closes_a = 100 + np.cumsum(rng.normal(0.01, 0.5, n))
        closes_b = 200 + np.cumsum(rng.normal(0.01, 0.5, n))
        rows_a = [{
            "symbol": "US.SPY", "dt": utc(2024, 1, 2) + timedelta(days=i),
            "open_": 0.0, "high": 0.0, "low": 0.0, "close": closes_a[i],
            "close_adj": closes_a[i], "volume": 1e6, "freq": "1d",
            "source": "fake", "flag": None,
        } for i in range(n)]
        rows_b = [{
            "symbol": "CN.SH000001", "dt": utc(2024, 1, 2) + timedelta(days=i),
            "open_": 0.0, "high": 0.0, "low": 0.0, "close": closes_b[i],
            "close_adj": closes_b[i], "volume": 1e6, "freq": "1d",
            "source": "fake", "flag": None,
        } for i in range(n)]

        def fake_fetch(symbol, start, end, freq, exclude_suspended=True):
            rows = rows_a if symbol == "US.SPY" else rows_b
            return pd.DataFrame(rows), "OK"

        monkeypatch.setattr("src.viz.resonance.fetch_ohlcv", fake_fetch)

        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(Path(__file__).parent.parent.parent / "src/viz/dashboard.py"), default_timeout=30)
        at.run()
        assert not at.exception
        # line_chart 渲染为 vega_lite_chart（AppTest 元素类型）
        charts = list(at.get("vega_lite_chart")) + list(at.get("unknown"))
        assert len(charts) > 0, "Lead-Lag 曲线未渲染"
        captions = " ".join(c.value for c in at.caption)
        assert "best_lag" in captions  # 最近窗口结论已输出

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
