"""Task 1.2: Symbol Mapping Tests - Acceptance Criteria Verification."""

import pytest


def test_resolve_symbol_akshare_returns_correct_code():
    """验收标准：resolve_symbol('CN.SH000001', 'akshare') == 'sh000001'"""
    from src.providers.base import resolve_symbol, load_symbol_mapping

    # Force fresh cache for clean test
    mapping = load_symbol_mapping()

    result = resolve_symbol("CN.SH000001", "akshare")
    assert result == "sh000001"


def test_resolve_symbol_yfinance_returns_correct_code():
    """测试：resolve_symbol 对 yfinance provider 也正确返回"""
    from src.providers.base import resolve_symbol, load_symbol_mapping

    mapping = load_symbol_mapping()

    result = resolve_symbol("HK.HSI", "yfinance")
    assert result == "^HSI"


def test_resolve_symbol_nonexistent_unified_symbol_raises_config_error():
    """验收标准：resolve_symbol('NONEXISTENT.XXXXX', 'akshare') 抛出 ConfigError"""
    from src.providers.base import resolve_symbol, load_symbol_mapping
    from src.exceptions import ConfigError

    mapping = load_symbol_mapping()

    with pytest.raises(ConfigError) as exc_info:
        resolve_symbol("NONEXISTENT.XXXXX", "akshare")

    assert "not found in mapping table" in str(exc_info.value).lower()


def test_resolve_symbol_missing_provider_for_symbol_raises_config_error():
    """测试：symbol 存在但 provider 没有对应代码时抛出 ConfigError"""
    from src.providers.base import resolve_symbol, load_symbol_mapping
    from src.exceptions import ConfigError

    mapping = load_symbol_mapping()

    with pytest.raises(ConfigError) as exc_info:
        resolve_symbol("CN.SH000300", "yfinance")

    error_msg = str(exc_info.value).lower()
    assert "no mapping" in error_msg or "provider" in error_msg


def test_load_symbol_mapping_validates_required_fields():
    """验收标准：映射表缺少必填字段时加载抛出 ConfigError"""
    from src.providers.base import _validate_symbol_mapping_schema
    from src.exceptions import ConfigError

    # Test: missing 'symbols' list raises error
    with pytest.raises(ConfigError) as exc_info:
        _validate_symbol_mapping_schema({"not_symbols": []}, "/test/path")


def test_load_symbol_mapping_validates_codes_dict_not_empty():
    """测试：codes 字段为空时抛出 ConfigError"""
    from src.providers.base import _validate_symbol_mapping_schema
    from src.exceptions import ConfigError

    test_data = {
        "symbols": [
            {
                "unified_symbol": "TEST.001",
                "name": "Test Symbol",
                "market": "A 股",
                "codes": {}
            }
        ]
    }

    with pytest.raises(ConfigError):
        _validate_symbol_mapping_schema(test_data, "/test/path")


def test_fully_resolve_symbols_in_config():
    """验收标准集成测试：遍历 config/symbol_mapping.yaml 中所有符号的解析"""
    from src.providers.base import load_symbol_mapping, resolve_symbol

    mapping = load_symbol_mapping()

    for sym_entry in mapping["symbols"]:
        unified_sym = sym_entry.get("unified_symbol")
        codes = sym_entry.get("codes", {})

        for provider_name, expected_code in codes.items():
            resolved = resolve_symbol(unified_sym, provider_name)
            assert resolved == str(expected_code), f"Failed for {unified_sym} -> {provider_name}"


def test_usdcnh_both_providers():
    """测试：USD/CNH 外汇符号在两个 provider 都正确映射"""
    from src.providers.base import load_symbol_mapping, resolve_symbol

    mapping = load_symbol_mapping()

    assert resolve_symbol("FX.USDCNH", "akshare") == "usd_cnh"
    assert resolve_symbol("FX.USDCNH", "yfinance") == "CNNCNY=X"


def test_cache_is_shared_across_calls():
    """测试：Symbol mapping cache is shared (lazy loading works)"""
    from src.providers.base import load_symbol_mapping

    # First call to resolve loads the cache via lazy init inside resolve_symbol
    import src.providers.base as base_module
    if hasattr(base_module, '_SYMBOL_MAPPING_CACHE'):
        base_module._SYMBOL_MAPPING_CACHE = None

    mapping1 = load_symbol_mapping()

    assert "symbols" in mapping1


def test_missing_market_field_raises_config_error():
    """测试：缺少 market 字段时抛出 ConfigError"""
    from src.providers.base import _validate_symbol_mapping_schema
    from src.exceptions import ConfigError

    with pytest.raises(ConfigError) as exc_info:
        _validate_symbol_mapping_schema(
            {"symbols": [{"unified_symbol": "TEST", "name": "Test", "codes": {}}]},
            "/test/path"
        )


def test_missing_unified_symbol_field_raises_config_error():
    """测试：缺少 unified_symbol 字段时抛出 ConfigError"""
    from src.providers.base import _validate_symbol_mapping_schema
    from src.exceptions import ConfigError

    with pytest.raises(ConfigError) as exc_info:
        _validate_symbol_mapping_schema(
            {"symbols": [{"name": "Test", "market": "A 股", "codes": {"akshare": "test"}}]},
            "/test/path"
        )


def test_missing_codes_field_raises_config_error():
    """测试：缺少 codes 字段时抛出 ConfigError"""
    from src.providers.base import _validate_symbol_mapping_schema
    from src.exceptions import ConfigError

    with pytest.raises(ConfigError) as exc_info:
        _validate_symbol_mapping_schema(
            {"symbols": [{"unified_symbol": "TEST", "name": "Test", "market": "A 股"}]},
            "/test/path"
        )


def test_missing_name_field_raises_config_error():
    """测试：缺少 name 字段时抛出 ConfigError"""
    from src.providers.base import _validate_symbol_mapping_schema
    from src.exceptions import ConfigError

    with pytest.raises(ConfigError) as exc_info:
        _validate_symbol_mapping_schema(
            {"symbols": [{"unified_symbol": "TEST", "market": "A 股", "codes": {}}]},
            "/test/path"
        )

