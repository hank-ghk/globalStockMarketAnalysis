# =============================================================================
# Global Market Relay Pulse - TushareProvider (Task 5.3)
# =============================================================================
"""Tushare 数据源适配器（A 股备源，第三阶段启用）。

凭证（security.md 第 1 节）：token 从环境变量 TUSHARE_TOKEN 读取（.env 由
src/__init__.py 统一加载），缺失时构造抛 ConfigError。

能力范围：
- get_ohlcv：仅支持 A 股指数日线（pro.index_daily），作为 a_stock 的 fallback
- get_sentiment / get_realtime_snapshot：NotImplementedError（北向资金/实时接口
  需要更高积分权限，交由上层 fallback 机制处理）

时区约定：与 AkShareProvider 一致，日线统一为当日 00:00 UTC。
"""
import logging
import os
from datetime import datetime, timezone

from ..exceptions import ConfigError, DataValidationError, ProviderError
from .base import DataProvider, Freq, OHLCVRecord, SentimentRecord, resolve_symbol

logger = logging.getLogger("src.providers.tushare_provider")


class TushareProvider(DataProvider):
    name = "tushare"
    priority = 3

    def __init__(self, token: str | None = None):
        token = token if token is not None else os.getenv("TUSHARE_TOKEN")
        if not token:
            raise ConfigError(
                message="TushareProvider 需要 TUSHARE_TOKEN 环境变量",
                hint="Set TUSHARE_TOKEN in .env or environment variables",
                context={"provider": self.name},
            )
        try:
            import tushare as ts  # noqa: PLC0415

            self._pro = ts.pro_api(token)
        except ImportError as e:
            raise ConfigError(
                message="tushare 依赖未安装",
                hint="pip install tushare（requirements.txt 已包含）",
                context={"error": str(e)},
            )

    # ------------------------------------------------------------------
    def get_ohlcv(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        freq: Freq,
    ) -> list[OHLCVRecord]:
        if freq != Freq.DAILY:
            raise NotImplementedError(
                f"TushareProvider 当前仅支持日线行情 (freq={freq.value})"
            )
        # 符号解析在 try 外：ConfigError（配置问题）直接传播，不包装为 Provider 故障
        native_code = resolve_symbol(symbol, self.name)
        try:
            raw = self._pro.index_daily(
                ts_code=native_code,
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
            )
        except (ProviderError, DataValidationError, NotImplementedError):
            raise
        except Exception as e:
            logger.warning("Tushare get_ohlcv failed: %s", e, extra={"symbol": symbol})
            raise ProviderError(
                message="Tushare 请求失败",
                context={"symbol": symbol, "error": str(e), "error_type": type(e).__name__},
            )

        if raw is None or len(raw) == 0:
            return []
        required = {"trade_date", "open", "high", "low", "close"}
        missing = required - set(raw.columns)
        if missing:
            raise DataValidationError(
                message="Tushare 返回数据缺少必要列",
                context={"symbol": symbol, "missing_columns": sorted(missing)},
            )

        records = []
        for _, row in raw.iterrows():
            try:
                day = datetime.strptime(str(row["trade_date"]), "%Y%m%d")
            except (ValueError, TypeError):
                raise DataValidationError(
                    message="Tushare trade_date 列无法解析为 %Y%m%d",
                    context={"symbol": symbol, "raw_date": row.get("trade_date")},
                )
            dt_utc = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            if start is not None and dt_utc.date() < start.date():
                continue
            if end is not None and dt_utc.date() > end.date():
                continue
            try:
                close = float(row["close"])
                records.append(
                    OHLCVRecord(
                        symbol=symbol,
                        dt=dt_utc,
                        open_=_to_float(row.get("open")),
                        high=_to_float(row.get("high")),
                        low=_to_float(row.get("low")),
                        close=close,
                        close_adj=close,  # 指数无复权
                        volume=_to_float(row.get("vol")),
                        freq=freq,
                        source=self.name,
                    )
                )
            except (ValueError, TypeError) as e:
                raise DataValidationError(
                    message="Tushare 返回数据存在无法转换为 float 的字段",
                    context={"symbol": symbol, "error": str(e)},
                )
        records.sort(key=lambda r: r.dt)
        return records

    def get_sentiment(self, indicator_name: str, start, end) -> list[SentimentRecord]:
        raise NotImplementedError(
            f"TushareProvider 不支持情绪类指标 '{indicator_name}'（需更高积分权限）"
        )

    def get_realtime_snapshot(self, symbols: list[str]) -> list[OHLCVRecord]:
        raise NotImplementedError("TushareProvider 不支持实时快照（需更高积分权限）")

    def is_healthy(self) -> bool:
        """轻量健康检查：交易日历请求。"""
        try:
            df = self._pro.trade_cal(exchange="SSE", start_date="20240101", end_date="20240110")
            return df is not None and len(df) > 0
        except Exception:
            return False


def _to_float(value) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (ValueError, TypeError):
        return None
    if f != f:  # NaN
        return None
    return f
