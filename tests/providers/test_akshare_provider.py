"""Task 1.3: AkShareProvider 单元测试（全部 mock，不依赖真实网络）。

验收标准：
- 使用 tests/fixtures/ 下的 mock 响应做单测
- 返回数据全部通过 OHLCVRecord Schema 校验
- 人为构造异常响应，验证抛出 ProviderError 而非未捕获异常
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from src.exceptions import DataValidationError, ProviderError
from src.providers.akshare_provider import AkShareProvider
from src.providers.base import Freq, OHLCVRecord, SentimentRecord

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "akshare"


@pytest.fixture
def provider():
    return AkShareProvider()


def load_fixture(name: str) -> pd.DataFrame:
    """加载 JSON 静态样本（test-plan.md 第 2.1 节结构）。"""
    with open(FIXTURE_DIR / name, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"fixture {name} 应为列表结构")
    return pd.DataFrame(data)


# =============================================================================
# get_ohlcv
# =============================================================================

class TestGetOhlcv:
    def test_get_ohlcv_normal(self, provider, monkeypatch):
        """正常响应：字段与 fixture 一致、Schema 校验通过、dt 升序、UTC。"""
        from tests.fixtures.akshare_fixtures import make_ohlcv_df

        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: make_ohlcv_df())
        records = provider.get_ohlcv(
            "CN.SH000001",
            datetime(2023, 12, 31, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert len(records) > 0
        for r in records:
            OHLCVRecord.model_validate(r.model_dump())  # Schema 校验
            assert r.dt.tzinfo is not None
            assert r.source == "akshare"
            assert r.close_adj == r.close  # 指数无复权
        # 升序
        dts = [r.dt for r in records]
        assert dts == sorted(dts)
        # 值抽查
        assert records[0].close == pytest.approx(3005.0)

    def test_get_ohlcv_with_static_json_fixture(self, provider, monkeypatch):
        """使用 JSON 静态样本（test-plan §2.1 的 ohlcv_daily_sh000001.json）。"""
        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: load_fixture("ohlcv_daily_sh000001.json"))
        records = provider.get_ohlcv(
            "CN.SH000001",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert len(records) == 6
        assert records[0].dt == datetime(2024, 1, 2, tzinfo=timezone.utc)
        assert records[0].open_ == 3000.0
        assert records[0].close_adj == 3005.0

    def test_get_ohlcv_time_range_filter(self, provider, monkeypatch):
        """时间范围过滤：只返回 [start, end] 内的数据。"""
        from tests.fixtures.akshare_fixtures import make_ohlcv_df

        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: make_ohlcv_df())
        records = provider.get_ohlcv(
            "CN.SH000001",
            datetime(2024, 1, 3, tzinfo=timezone.utc),
            datetime(2024, 1, 5, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert len(records) == 3  # 1/3, 1/4, 1/5
        assert all(datetime(2024, 1, 3, tzinfo=timezone.utc) <= r.dt <= datetime(2024, 1, 5, tzinfo=timezone.utc) for r in records)

    def test_get_ohlcv_empty(self, provider, monkeypatch):
        """空数据：返回空列表，不抛异常。"""
        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: pd.DataFrame())
        records = provider.get_ohlcv(
            "CN.SH000001",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert records == []

    def test_get_ohlcv_provider_error(self, provider, monkeypatch):
        """异常响应：akshare 抛原始异常 -> ProviderError。"""
        def boom(**kwargs):
            raise ConnectionError("connection reset")

        monkeypatch.setattr("akshare.stock_zh_index_daily", boom)
        with pytest.raises(ProviderError) as exc_info:
            provider.get_ohlcv(
                "CN.SH000001",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
                Freq.DAILY,
            )
        assert "connection reset" in str(exc_info.value)

    def test_get_ohlcv_invalid_schema(self, provider, monkeypatch):
        """Schema 缺失必要列 -> DataValidationError。"""
        bad_df = pd.DataFrame({"date": ["2024-01-02"], "close": [3000.0]})
        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: bad_df)
        with pytest.raises(DataValidationError):
            provider.get_ohlcv(
                "CN.SH000001",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
                Freq.DAILY,
            )

    def test_symbol_resolution(self, provider, monkeypatch):
        """统一代码 -> akshare 原生代码传递正确（mock 捕获实际请求参数）。"""
        from tests.fixtures.akshare_fixtures import make_ohlcv_df

        captured = {}

        def fake_index_daily(**kwargs):
            captured.update(kwargs)
            return make_ohlcv_df()

        monkeypatch.setattr("akshare.stock_zh_index_daily", fake_index_daily)
        provider.get_ohlcv(
            "CN.SH000001",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert captured.get("symbol") == "sh000001"

    def test_get_ohlcv_unsupported_freq(self, provider, monkeypatch):
        """分钟线暂不支持：NotImplementedError。"""
        with pytest.raises(NotImplementedError):
            provider.get_ohlcv(
                "CN.SH000001",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
                Freq.MINUTE_1,
            )

    def test_get_ohlcv_hk_market(self, provider, monkeypatch):
        """港股市场分派到 stock_hk_daily。"""
        from tests.fixtures.akshare_fixtures import make_hk_ohlcv_df

        captured = {}
        monkeypatch.setattr(
            "akshare.stock_hk_daily",
            lambda **kwargs: (captured.update(kwargs), make_hk_ohlcv_df())[1],
        )
        records = provider.get_ohlcv(
            "HK.HSI",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert captured.get("symbol") == "HSI"
        assert len(records) > 0


# =============================================================================
# get_sentiment
# =============================================================================

class TestGetSentiment:
    def test_get_sentiment_northbound(self, provider, monkeypatch):
        """北向资金：正常返回 SentimentRecord（stock_hsgt_hist_em 现行接口）。"""
        from tests.fixtures.akshare_fixtures import make_northbound_flow_df

        monkeypatch.setattr("akshare.stock_hsgt_hist_em",
                            lambda **kwargs: make_northbound_flow_df())
        records = provider.get_sentiment(
            "northbound_funds",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
        )
        assert len(records) == 5
        for r in records:
            SentimentRecord.model_validate(r.model_dump())
            assert r.source == "akshare"
        assert records[0].value == pytest.approx(8e8)
        assert records[0].dt == datetime(2024, 1, 2, tzinfo=timezone.utc)

    def test_get_sentiment_missing_values_skipped(self, provider, monkeypatch):
        """披露缺失（NaN）的行被跳过，不进入结果。"""
        from tests.fixtures.akshare_fixtures import make_northbound_flow_df

        df = make_northbound_flow_df()
        df.loc[2, "当日成交净买额"] = float("nan")
        monkeypatch.setattr("akshare.stock_hsgt_hist_em", lambda **kwargs: df)
        records = provider.get_sentiment(
            "northbound_funds",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
        )
        assert len(records) == 4  # 第 3 行（NaN）被跳过

    def test_get_sentiment_unsupported(self, provider):
        """不支持的指标：NotImplementedError。"""
        with pytest.raises(NotImplementedError):
            provider.get_sentiment(
                "financing_balance",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
            )

    def test_get_sentiment_provider_error(self, provider, monkeypatch):
        """北向资金接口抛异常 -> ProviderError。"""
        monkeypatch.setattr("akshare.stock_hsgt_hist_em",
                            lambda **kwargs: (_ for _ in ()).throw(TimeoutError("timeout")))
        with pytest.raises(ProviderError):
            provider.get_sentiment(
                "northbound_funds",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
            )


# =============================================================================
# get_realtime_snapshot
# =============================================================================

class TestRealtimeSnapshot:
    def test_realtime_snapshot_a_stock(self, provider, monkeypatch):
        """A 股指数实时快照：过滤 symbols 并返回 OHLCVRecord。"""
        from tests.fixtures.akshare_fixtures import make_realtime_snapshot_df

        monkeypatch.setattr("akshare.stock_zh_index_spot_em",
                            lambda: make_realtime_snapshot_df())
        records = provider.get_realtime_snapshot(["CN.SH000001", "CN.SZ399006"])
        assert len(records) == 2
        for r in records:
            assert r.dt.tzinfo is not None
            assert r.freq == Freq.DAILY
        closes = {r.symbol: r.close for r in records}
        assert closes["CN.SH000001"] == pytest.approx(3050.0)
        assert closes["CN.SZ399006"] == pytest.approx(2100.0)

    def test_realtime_snapshot_unsupported_market(self, provider, monkeypatch):
        """非 A 股标的：NotImplementedError。"""
        with pytest.raises(NotImplementedError):
            provider.get_realtime_snapshot(["HK.HSI"])

    def test_realtime_snapshot_provider_error(self, provider, monkeypatch):
        """快照接口抛异常 -> ProviderError。"""
        monkeypatch.setattr("akshare.stock_zh_index_spot_em",
                            lambda: (_ for _ in ()).throw(ConnectionError("down")))
        with pytest.raises(ProviderError):
            provider.get_realtime_snapshot(["CN.SH000001"])


# =============================================================================
# is_healthy
# =============================================================================

class TestIsHealthy:
    def test_is_healthy_true(self, provider, monkeypatch):
        """健康：轻量请求成功返回 True。"""
        from tests.fixtures.akshare_fixtures import make_ohlcv_df

        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: make_ohlcv_df())
        assert provider.is_healthy() is True

    def test_is_healthy_timeout(self, provider, monkeypatch):
        """超时/异常：5 秒内返回 False（不抛异常）。"""
        def slow(**kwargs):
            raise TimeoutError("timed out")

        monkeypatch.setattr("akshare.stock_zh_index_daily", slow)
        assert provider.is_healthy() is False

    def test_is_healthy_empty_data(self, provider, monkeypatch):
        """返回空数据视为不健康。"""
        monkeypatch.setattr("akshare.stock_zh_index_daily",
                            lambda **kwargs: pd.DataFrame())
        assert provider.is_healthy() is False
