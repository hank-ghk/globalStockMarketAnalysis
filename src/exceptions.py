# =============================================================================
# Global Market Relay Pulse - Exception Hierarchy
# =============================================================================
"""统一异常定义。所有业务层异常都继承自 MarketPulseError，禁止裸用 `except Exception: pass`。

每个异常类携带 message 与 context 字段用于问题诊断。
参考文档：doc/api.md 第 10 节 "异常契约总表"、doc/technologyArchitecture.md 第 9 节
"""


class MarketPulseError(Exception):
    """Base exception for all Global Market Relay Pulse errors."""

    def __init__(self, message: str, context=None):
        if context is None:
            context = {}
        self.message = message
        self.context = context
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        """Format exception message with optional context info."""
        if self.context:
            return f"{self.message} | Context: {self.context}"
        return self.message


class ProviderError(MarketPulseError):
    """单个 Provider 请求失败（网络、超时、API 错误等）"""

    def __init__(self, message: str, context=None):
        if context is None:
            context = {}
        # Ensure provider_name is in context for debugging
        super().__init__(message, context)


class AllProvidersFailedError(MarketPulseError):
    """主源 + 全部备源均失败时抛出"""

    def __init__(self, message: str, failures=None, context=None):
        if failures is None:
            failures = []
        ctx = (context or {}).copy()
        ctx["failures"] = failures
        super().__init__(message, ctx)


class DataValidationError(MarketPulseError):
    """Schema 校验失败或数据异常跳变（如缺失必填字段、非 UTC 时间等）"""

    def __init__(self, message: str, context=None):
        super().__init__(message, context or {})


class ConfigError(MarketPulseError):
    """配置文件缺失/格式错误（.env / data_sources.yaml / symbol_mapping.yaml）"""

    def __init__(self, message: str, hint=None, context=None):
        ctx = (context or {}).copy()
        if hint:
            ctx["hint"] = hint
        super().__init__(message, ctx)


class CacheError(MarketPulseError):
    """缓存读写错误（DuckDB/Parquet 文件损坏、权限问题等）"""

    def __init__(self, message: str, context=None):
        super().__init__(message, context or {})


class InsufficientDataError(MarketPulseError):
    """分析输入数据不足（行数低于 min_rows）。

    在分析层入口抛出（api.md 第 8 节各模型入口），防止用不足数据产出统计上无意义的结论。
    与 DataValidationError 的区别：后者是数据格式问题，前者是数据量不足。
    """

    def __init__(self, message: str, expected_rows=None, actual_rows=None, context=None):
        ctx = (context or {}).copy()
        if expected_rows is not None:
            ctx["expected_rows"] = expected_rows
        if actual_rows is not None:
            ctx["actual_rows"] = actual_rows
        super().__init__(message, ctx)


# Alias for backward compatibility (if needed in future migration)
ModelError = DataValidationError  # Model-related validation errors use DataValidationError
