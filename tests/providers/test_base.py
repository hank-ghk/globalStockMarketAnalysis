"""Tests for src/providers/base.py - Task 0.3 acceptance criteria."""

import pytest
from datetime import datetime, timezone


def test_ohlcv_record_with_naive_datetime_raises():
    """验收标准：OHLCVRecord(dt=naive_dt) must raise validation error (no tzinfo)."""
    from src.providers.base import OHLCVRecord, Freq
    
    naive_dt = datetime(2024, 1, 15, 9, 30)
    
    with pytest.raises(ValueError):
        OHLCVRecord(symbol="CN.SH000", dt=naive_dt, open_=1.0, close=2.0, freq=Freq.DAILY, source="akshare")


def test_ohlcv_record_with_utc_datetime_succeeds():
    """验收标准：OHLCVRecord(dt=utc_dt) creates successfully."""
    
    from src.providers.base import OHLCVRecord, Freq
    
    utc_dt = datetime(2024, 1, 15, 9, 30, tzinfo=timezone.utc)
    
    record = OHLCVRecord(symbol="CN.SH000", dt=utc_dt, open_=1.0, close=2.0, freq=Freq.DAILY, source="akshare")
    assert record.symbol == "CN.SH000"
    assert record.dt.tzinfo is not None
    assert record.source == "akshare"


class TestSentimentRecord:
    """Test SentimentRecord validation."""
    
    def test_naive_datetime_fails_sentiment_record(self):
        """Naive datetime raises error in SentimentRecord."""
        from src.providers.base import SentimentRecord
        
        naive_dt = datetime(2024, 1, 15)
        
        with pytest.raises(ValueError):
            SentimentRecord(indicator_name="northbound_funds", dt=naive_dt, value=1.5e9, source="akshare")

    def test_utc_datetime_succeeds_sentiment_record(self):
        """Valid UTC datetime succeeds in SentimentRecord."""
        from src.providers.base import SentimentRecord

        utc_dt = datetime(2024, 1, 15, tzinfo=timezone.utc)

        record = SentimentRecord(indicator_name="northbound_funds", dt=utc_dt, value=1.5e9, source="akshare")
        assert record.indicator_name == "northbound_funds"


# =============================================================================
# Task 1.1: DataProvider ABC Tests
# =============================================================================

class TestDataProviderABC:
    """Tests for DataProvider abstract base class - Task 1.1 acceptance criteria."""

    def test_instantiate_abstract_class_raises_type_error(self):
        """验收标准：直接实例化 DataProvider() must raise TypeError (ABC enforcement)."""
        from src.providers.base import DataProvider

        with pytest.raises(TypeError, match="Can't instantiate abstract class"):
            DataProvider()

    def test_abstract_methods_exist(self):
        """验证所有抽象方法都已定义。"""
        from src.providers.base import DataProvider

        # Check that the required abstract methods exist
        assert hasattr(DataProvider, 'get_ohlcv')
        assert hasattr(DataProvider, 'get_sentiment')
        assert hasattr(DataProvider, 'get_realtime_snapshot')
        assert hasattr(DataProvider, 'is_healthy')

    def test_concrete_implementation_must_implement_all_methods(self):
        """验证：不实现所有抽象方法的子类也无法实例化。"""
        from src.providers.base import DataProvider

        class IncompleteImplementation(DataProvider):
            name = "incomplete"

            def get_ohlcv(self, symbol, start, end, freq):
                return []

        with pytest.raises(TypeError, match="Can't instantiate abstract class"):
            IncompleteImplementation()

    def test_concrete_implementation_with_all_methods_succeeds(self):
        """验证：实现所有抽象方法的子类可以正常实例化。"""
        from src.providers.base import DataProvider

        class ConcreteProvider(DataProvider):
            name = "test_provider"

            def get_ohlcv(self, symbol, start, end, freq):
                return []

            def get_sentiment(self, indicator_name, start, end):
                return []

            def get_realtime_snapshot(self, symbols):
                return []

            def is_healthy(self):
                return True

        provider = ConcreteProvider()
        assert provider.name == "test_provider"
        assert provider.is_healthy() is True
