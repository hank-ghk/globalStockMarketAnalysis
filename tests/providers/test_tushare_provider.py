"""Task 5.3: TushareProvider 单元测试（mock tushare API，不依赖真实网络/token）。"""
import os
from datetime import datetime, timezone

import pytest

from src.exceptions import ConfigError, DataValidationError, ProviderError
from src.providers.base import Freq, OHLCVRecord
from src.providers.tushare_provider import TushareProvider


@pytest.fixture
def fake_pro(monkeypatch):
    """mock tushare.pro_api -> FakePro。"""
    from tests.fixtures.tushare.tushare_fixtures import FakePro, make_index_daily_df

    pro = FakePro(daily_df=make_index_daily_df())

    def fake_pro_api(token):
        return pro

    monkeypatch.setenv("TUSHARE_TOKEN", "test_token")
    monkeypatch.setattr("tushare.pro_api", fake_pro_api)
    return pro


@pytest.fixture
def provider(fake_pro, monkeypatch):
    monkeypatch.setattr("tushare.pro_api", lambda token: fake_pro)
    return TushareProvider()


class TestInit:
    def test_missing_token_raises_config_error(self, monkeypatch):
        """无 TUSHARE_TOKEN -> ConfigError。"""
        monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
        with pytest.raises(ConfigError) as exc:
            TushareProvider()
        assert "TUSHARE_TOKEN" in str(exc.value)


class TestGetOhlcv:
    def test_normal(self, provider, fake_pro):
        """正常响应：Schema 校验、dt UTC、升序、值匹配。"""
        records = provider.get_ohlcv(
            "CN.SH000001",
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert len(records) == 5
        for r in records:
            OHLCVRecord.model_validate(r.model_dump())
            assert r.dt.tzinfo is not None
            assert r.source == "tushare"
            assert r.close_adj == r.close
        assert records[0].dt == datetime(2024, 1, 2, tzinfo=timezone.utc)
        assert records[0].close == pytest.approx(3005.0)
        dts = [r.dt for r in records]
        assert dts == sorted(dts)

    def test_symbol_resolution(self, provider, fake_pro):
        """统一代码 -> tushare 原生代码传递正确。"""
        captured = {}

        def fake_index_daily(**kwargs):
            captured.update(kwargs)
            return fake_pro._daily_df

        fake_pro.index_daily = fake_index_daily
        provider.get_ohlcv(
            "CN.SH000001",
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert captured.get("ts_code") == "000001.SH"

    def test_empty_returns_empty_list(self, provider, fake_pro):
        from tests.fixtures.tushare.tushare_fixtures import make_empty_df

        fake_pro._daily_df = make_empty_df()
        records = provider.get_ohlcv(
            "CN.SH000001",
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert records == []

    def test_provider_error(self, provider, fake_pro):
        fake_pro.fail = True
        with pytest.raises(ProviderError):
            provider.get_ohlcv(
                "CN.SH000001",
                datetime(2024, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 1, 31, tzinfo=timezone.utc),
                Freq.DAILY,
            )

    def test_invalid_schema(self, provider, fake_pro):
        import pandas as pd

        fake_pro._daily_df = pd.DataFrame({"trade_date": ["20240102"], "close": [3000.0]})
        with pytest.raises(DataValidationError):
            provider.get_ohlcv(
                "CN.SH000001",
                datetime(2024, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 1, 31, tzinfo=timezone.utc),
                Freq.DAILY,
            )

    def test_unsupported_freq(self, provider):
        with pytest.raises(NotImplementedError):
            provider.get_ohlcv(
                "CN.SH000001",
                datetime(2024, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 1, 31, tzinfo=timezone.utc),
                Freq.MINUTE_1,
            )

    def test_non_a_stock_symbol_raises_config_error(self, provider):
        """非 A 股标的（无 tushare 映射）-> ConfigError。"""
        with pytest.raises(ConfigError):
            provider.get_ohlcv(
                "HK.HSI",
                datetime(2024, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 1, 31, tzinfo=timezone.utc),
                Freq.DAILY,
            )


class TestOtherInterfaces:
    def test_sentiment_not_implemented(self, provider):
        with pytest.raises(NotImplementedError):
            provider.get_sentiment("northbound_funds",
                                   datetime(2024, 1, 1, tzinfo=timezone.utc),
                                   datetime(2024, 1, 31, tzinfo=timezone.utc))

    def test_realtime_not_implemented(self, provider):
        with pytest.raises(NotImplementedError):
            provider.get_realtime_snapshot(["CN.SH000001"])

    def test_is_healthy_true(self, provider, fake_pro):
        assert provider.is_healthy() is True

    def test_is_healthy_false_on_error(self, provider, fake_pro):
        fake_pro.fail = True
        assert provider.is_healthy() is False


class TestFailoverIntegration:
    def test_akshare_failure_switches_to_tushare(self, monkeypatch):
        """验收：手动关闭 AkShare（mock 失败），自动切换到 Tushare 并返回正确数据。"""
        from src.providers.failover import CircuitBreaker
        from src.providers.registry import ProviderChain
        from tests.fixtures.tushare.tushare_fixtures import FakePro, make_index_daily_df

        monkeypatch.setenv("TUSHARE_TOKEN", "test_token")

        class FailingAkshare:
            name = "akshare"

            def get_ohlcv(self, symbol, start, end, freq):
                raise ProviderError("akshare down")

        # 用 tushare Provider（token 已注入，pro_api mock 在 fixture 层）
        pro = FakePro(daily_df=make_index_daily_df())
        monkeypatch.setattr("tushare.pro_api", lambda token: pro)
        tushare = TushareProvider()

        cb = CircuitBreaker()
        chain = ProviderChain("a_stock", [FailingAkshare(), tushare], cb)
        records = chain.get_ohlcv(
            "CN.SH000001",
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 31, tzinfo=timezone.utc),
            Freq.DAILY,
        )
        assert records[0].source == "tushare"
        assert len(records) == 5
