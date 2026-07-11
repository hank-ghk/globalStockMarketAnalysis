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
