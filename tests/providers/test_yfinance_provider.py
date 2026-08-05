"""Task 1.4: YFinanceProvider 单元测试（全部 mock，不依赖真实网络）。"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from src.exceptions import DataValidationError, ProviderError
from src.providers.base import Freq, OHLCVRecord, SentimentRecord
from src.providers.yfinance_provider import YFinanceProvider

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "yfinance"


@pytest.fixture
def provider():
    return YFinanceProvider()


def load_fixture(name: str) -> pd.DataFrame:
    with open(FIXTURE_DIR / name, encoding="utf-8") as f:
        data = json.load(f)
    df = pd.DataFrame(data)
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.set_index("Date")
    df.index = df.index.tz_localize("Asia/Hong_Kong")
    df.columns = pd.MultiIndex.from_tuples(
        [(col, "^HSI") for col in df.columns], names=["Price", "Ticker"]
    )
    return df


# =============================================================================
# get_ohlcv
# =============================================================================

class TestGetOhlcv:
    def test_get_ohlcv_normal(self, provider, monkeypatch):
        """正常响应：MultiIndex 平铺、UTC 转换、Schema 校验。"""
        from tests.fixtures.yfinance.yfinance_fixtures import make_download_df

        monkeypatch.setattr("yfinance.download", lambda *a, **kw: make_download_df())
        records = provider.get_ohlcv(
            "HK.HSI",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert len(records) > 0
        for r in records:
            OHLCVRecord.model_validate(r.model_dump())
            assert r.dt.tzinfo is not None
            assert r.source == "yfinance"
        # 升序 + UTC
        dts = [r.dt for r in records]
        assert dts == sorted(dts)
        assert all(r.dt.tzname() == "UTC" for r in records)
        # 复权价与原始收盘价区分
        assert records[0].close_adj == pytest.approx(16090.0)
        assert records[0].close == pytest.approx(16100.0)

    def test_get_ohlcv_with_static_json_fixture(self, provider, monkeypatch):
        """JSON 静态样本（yfinance/ohlcv_daily_hsi.json）。"""
        monkeypatch.setattr("yfinance.download",
                            lambda *a, **kw: load_fixture("ohlcv_daily_hsi.json"))
        records = provider.get_ohlcv(
            "HK.HSI",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert len(records) == 5
        assert records[0].close == pytest.approx(16100.0)
        assert records[0].close_adj == pytest.approx(16100.0)

    def test_get_ohlcv_timezone_conversion(self, provider, monkeypatch):
        """索引从市场时区转换为 UTC。"""
        from tests.fixtures.yfinance.yfinance_fixtures import make_download_df

        monkeypatch.setattr("yfinance.download", lambda *a, **kw: make_download_df(tz="Asia/Hong_Kong"))
        records = provider.get_ohlcv(
            "HK.HSI",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        # 2024-01-01 00:00 Asia/Hong_Kong = 2023-12-31 16:00 UTC
        assert records[0].dt == datetime(2023, 12, 31, 16, 0, tzinfo=timezone.utc)

    def test_get_ohlcv_empty(self, provider, monkeypatch):
        """空数据：返回空列表。"""
        from tests.fixtures.yfinance.yfinance_fixtures import make_empty_download_df

        monkeypatch.setattr("yfinance.download", lambda *a, **kw: make_empty_download_df())
        records = provider.get_ohlcv(
            "HK.HSI",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert records == []

    def test_get_ohlcv_provider_error(self, provider, monkeypatch):
        """yfinance 抛异常 -> ProviderError（非原始异常泄漏）。"""
        def boom(*args, **kwargs):
            raise ConnectionError("yahoo api unreachable")

        monkeypatch.setattr("yfinance.download", boom)
        with pytest.raises(ProviderError) as exc_info:
            provider.get_ohlcv(
                "HK.HSI",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
                Freq.DAILY,
            )
        assert "unreachable" in str(exc_info.value)

    def test_get_ohlcv_invalid_schema(self, provider, monkeypatch):
        """缺少必要列 -> DataValidationError。"""
        bad = pd.DataFrame({"Close": [1.0]})
        monkeypatch.setattr("yfinance.download", lambda *a, **kw: bad)
        with pytest.raises(DataValidationError):
            provider.get_ohlcv(
                "HK.HSI",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
                Freq.DAILY,
            )

    def test_symbol_resolution(self, provider, monkeypatch):
        """统一代码 -> yfinance 原生代码传递正确（mock 捕获参数）。"""
        from tests.fixtures.yfinance.yfinance_fixtures import make_download_df

        captured = {}

        def fake_download(*args, **kwargs):
            captured["tickers"] = args[0] if args else kwargs.get("tickers")
            return make_download_df(symbol=captured["tickers"])

        monkeypatch.setattr("yfinance.download", fake_download)
        provider.get_ohlcv(
            "HK.HSI",
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 6, 1, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert captured.get("tickers") == "^HSI"

    def test_get_ohlcv_unsupported_freq(self, provider):
        """分钟线暂不支持：NotImplementedError。"""
        with pytest.raises(NotImplementedError):
            provider.get_ohlcv(
                "HK.HSI",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
                Freq.MINUTE_1,
            )


# =============================================================================
# get_sentiment / get_realtime_snapshot / is_healthy
# =============================================================================

class TestOtherInterfaces:
    def test_get_sentiment_not_implemented(self, provider):
        """yfinance 不支持情绪指标：NotImplementedError。"""
        with pytest.raises(NotImplementedError):
            provider.get_sentiment(
                "northbound_funds",
                datetime(2023, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 6, 1, tzinfo=timezone.utc),
            )

    def test_realtime_snapshot(self, provider, monkeypatch):
        """实时快照：fast_info 驱动，返回 OHLCVRecord。"""
        from tests.fixtures.yfinance.yfinance_fixtures import FakeTicker, FakeFastInfo

        monkeypatch.setattr(
            "yfinance.Ticker",
            lambda code: FakeTicker(code, FakeFastInfo(last_price=16500.0, open_=16400.0,
                                                        high=16600.0, low=16300.0, volume=6e8)),
        )
        records = provider.get_realtime_snapshot(["HK.HSI"])
        assert len(records) == 1
        r = records[0]
        assert r.symbol == "HK.HSI"
        assert r.close == pytest.approx(16500.0)
        assert r.dt.tzinfo is not None

    def test_realtime_snapshot_provider_error(self, provider, monkeypatch):
        """Ticker 访问失败 -> ProviderError。"""
        def bad_ticker(code):
            raise RuntimeError("rate limited")

        monkeypatch.setattr("yfinance.Ticker", bad_ticker)
        with pytest.raises(ProviderError):
            provider.get_realtime_snapshot(["HK.HSI"])

    def test_is_healthy_true(self, provider, monkeypatch):
        """健康检查成功返回 True。"""
        from tests.fixtures.yfinance.yfinance_fixtures import make_download_df

        monkeypatch.setattr("yfinance.download", lambda *a, **kw: make_download_df(symbol="SPY"))
        assert provider.is_healthy() is True

    def test_is_healthy_timeout(self, provider, monkeypatch):
        """健康检查异常返回 False（5 秒内，不抛异常）。"""
        def slow(*args, **kwargs):
            raise TimeoutError("timeout")

        monkeypatch.setattr("yfinance.download", slow)
        assert provider.is_healthy() is False
