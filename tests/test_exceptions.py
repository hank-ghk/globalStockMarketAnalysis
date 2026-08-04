"""Tests for src/exceptions.py - Task 0.2 acceptance criteria."""

import pytest
from src.exceptions import (
    MarketPulseError,
    ProviderError,
    AllProvidersFailedError,
    DataValidationError,
    ConfigError,
    CacheError,
    InsufficientDataError,
)


class TestMarketPulseError:
    """Test base exception class."""

    def test_initialization_with_message_only(self):
        """Exception with message only works correctly."""
        err = MarketPulseError("test message")
        assert err.message == "test message"
        assert err.context == {}
        assert "test message" in str(err)

    def test_initialization_with_context(self):
        """Exception includes context in string representation when provided."""
        ctx = {"key": "value", "num": 42}
        err = MarketPulseError("test message", context=ctx)
        assert err.message == "test message"
        assert err.context == ctx
        str_repr = str(err)
        assert "test message" in str_repr
        assert "key" in str_repr


class TestProviderError:
    """Test Provider error class."""

    def test_initialization(self):
        """ProviderError can be instantiated with provider_name and error_message."""
        err = ProviderError(
            "Connection timeout", context={"provider": "yfinance"}
        )
        assert err.message == "Connection timeout"
        assert err.context["provider"] == "yfinance"

    def test_str_output_contains_message(self):
        """str() output includes the error message."""
        err = ProviderError("API rate limited")
        assert "API rate limited" in str(err)


class TestAllProvidersFailedError:
    """Test AllProvidersFailedError class with failures list."""

    def test_initialization_with_failures(self):
        """Exception stores failure reasons from all providers."""
        failures = [
            {"provider": "akshare", "error": "timeout"},
            {"provider": "tushare", "error": "token invalid"}
        ]
        err = AllProvidersFailedError(
            message="All failed for CN.SH000001",
            failures=failures,
            context={"symbol": "CN.SH000001"}
        )
        assert len(err.context["failures"]) == 2

    def test_str_output_contains_message(self):
        """str() output includes the error message."""
        err = AllProvidersFailedError("All providers failed", failures=[])
        assert "All providers failed" in str(err)


class TestDataValidationError:
    """Test DataValidationError class for schema issues."""

    def test_initialization_with_schema_error(self):
        """Exception captures schema validation details."""
        ctx = {"field": "datetime", "reason": "must be UTC"}
        err = DataValidationError("Invalid datetime format", context=ctx)
        assert err.context["field"] == "datetime"

    def test_str_output_contains_message(self):
        """str() output includes the error message."""
        err = DataValidationError("Missing required field")
        assert "Missing required field" in str(err)


class TestConfigError:
    """Test ConfigError class for configuration issues with hint support."""

    def test_initialization_with_hint(self):
        """Exception stores user-friendly hint when provided."""
        err = ConfigError(
            message="data_sources.yaml not found",
            hint="Run `cp config.example data_sources.yaml`"
        )
        assert "hint" in str(err)

    def test_initialization_without_hint(self):
        """Exception works without providing a hint."""
        err = ConfigError("symbol_mapping.yaml missing")
        assert err.message == "symbol_mapping.yaml missing"

    def test_str_output_contains_message(self):
        """str() output includes the error message."""
        err = ConfigError("Missing config file")
        assert "Missing config file" in str(err)


class TestCacheError:
    """Test CacheError class for storage issues."""

    def test_initialization_with_duckdb_error(self):
        """Exception captures cache backend specific details."""
        ctx = {"backend": "duckdb", "table": "ohlcv"}
        err = CacheError("Table not found", context=ctx)
        assert err.context["backend"] == "duckdb"

    def test_str_output_contains_message(self):
        """str() output includes the error message."""
        err = CacheError("Cache file corrupted")
        assert "Cache file corrupted" in str(err)


class TestInsufficientDataError:
    """Test InsufficientDataError class for analysis input validation."""

    def test_initialization_with_row_counts(self):
        """Exception captures expected/actual row counts for diagnostics."""
        err = InsufficientDataError(
            "Not enough trading days for PCR model",
            expected_rows=60,
            actual_rows=25,
            context={"symbol": "CN.SH000001"},
        )
        assert err.context["expected_rows"] == 60
        assert err.context["actual_rows"] == 25
        assert err.context["symbol"] == "CN.SH000001"

    def test_str_output_contains_message(self):
        """str() output includes the error message."""
        err = InsufficientDataError("Not enough rows", expected_rows=60, actual_rows=10)
        assert "Not enough rows" in str(err)
        assert "expected_rows" in str(err)

    def test_initialization_without_row_counts(self):
        """Exception works without row count details."""
        err = InsufficientDataError("Not enough data")
        assert err.message == "Not enough data"


class TestExceptionHierarchy:
    """Test that all exceptions inherit from MarketPulseError correctly."""

    def test_all_exceptions_inherit_from_market_pulse_error(self):
        """All custom exceptions are subclasses of MarketPulseError."""
        err_types = [
            ProviderError, AllProvidersFailedError, DataValidationError,
            ConfigError, CacheError, InsufficientDataError
        ]
        for err_type in err_types:
            assert issubclass(err_type, MarketPulseError), f"{err_type.__name__} must inherit from MarketPulseError"

    def test_all_exceptions_catchable_as_market_pulse_error(self):
        """All exceptions can be caught as MarketPulseError."""
        for err_class in [ProviderError, AllProvidersFailedError, DataValidationError, ConfigError, CacheError, InsufficientDataError]:
            try:
                raise err_class("test")
            except MarketPulseError:
                pass  # Expected to catch all
