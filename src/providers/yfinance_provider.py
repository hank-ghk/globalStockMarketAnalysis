# =============================================================================
# Global Market Relay Pulse - YFinanceProvider (Task 1.4)
# =============================================================================
"""YFinance 数据源适配器。

实现 DataProvider 抽象接口，接入 Yahoo Finance 免费数据源。
所有测试必须 mock 底层 yfinance 调用（tests/fixtures/），禁止真实网络请求。

时区约定：
- yf.download 返回 tz-aware 索引，本 Provider 统一转换为 UTC 后输出。
- 实时快照的 dt 为快照获取时刻的 UTC。
"""
import logging
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf  # noqa: N813

from ..exceptions import DataValidationError, ProviderError
from .base import DataProvider, Freq, OHLCVRecord, SentimentRecord, resolve_symbol

logger = logging.getLogger("src.providers.yfinance_provider")

# yf.download 单标的返回列名（auto_adjust=False 时含 Adj Close）
_COLUMN_ORDER = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]


class YFinanceProvider(DataProvider):
    name = "yfinance"
    priority = 2

    def __init__(self, timeout_seconds: float = 10.0):
        self.timeout_seconds = timeout_seconds

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    @staticmethod
    def _flatten_single_symbol(df: pd.DataFrame) -> pd.DataFrame:
        """yf.download 单标的返回 MultiIndex 列（如 ('Open', 'SPY')），
        平铺为普通列名 DataFrame。"""
        if isinstance(df.columns, pd.MultiIndex):
            df = df.copy()
            df.columns = [c[0] for c in df.columns]
        return df

    def _to_ohlcv_records(
        self,
        raw: "object",
        symbol: str,
        freq: Freq,
        start: datetime,
        end: datetime,
    ) -> list:
        if raw is None or len(raw) == 0:
            return []

        df = self._flatten_single_symbol(raw)
        missing = set(_COLUMN_ORDER) - set(df.columns)
        if missing:
            raise DataValidationError(
                message="YFinance 返回数据缺少必要列",
                context={"symbol": symbol, "missing_columns": sorted(missing)},
            )

        # index 统一转 UTC
        idx = df.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert("UTC")

        records = []
        for i, dt_utc in enumerate(idx):
            if start is not None and dt_utc.date() < start.date():
                continue
            if end is not None and dt_utc.date() > end.date():
                continue
            row = df.iloc[i]
            try:
                close = float(row["Close"])
                adj_close = _to_float(row["Adj Close"])
                records.append(
                    OHLCVRecord(
                        symbol=symbol,
                        dt=dt_utc,
                        open_=_to_float(row["Open"]),
                        high=_to_float(row["High"]),
                        low=_to_float(row["Low"]),
                        close=close,
                        close_adj=adj_close if adj_close is not None else close,
                        volume=_to_float(row["Volume"]),
                        freq=freq,
                        source=self.name,
                    )
                )
            except (ValueError, TypeError) as e:
                raise DataValidationError(
                    message="YFinance 返回数据存在无法转换为 float 的字段",
                    context={"symbol": symbol, "error": str(e)},
                )
        records.sort(key=lambda r: r.dt)
        return records

    # ------------------------------------------------------------------
    # DataProvider 接口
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
                f"YFinanceProvider 当前仅支持日线行情 (freq={freq.value})"
            )
        try:
            native_code = resolve_symbol(symbol, self.name)
            raw = yf.download(
                native_code,
                start=start,
                end=end,
                auto_adjust=False,
                progress=False,
                interval="1d",
            )
            return self._to_ohlcv_records(raw, symbol, freq, start, end)
        except (ProviderError, DataValidationError, NotImplementedError):
            raise
        except Exception as e:
            logger.warning("YFinance get_ohlcv failed: %s", e, extra={"symbol": symbol})
            raise ProviderError(
                message="YFinance 请求失败",
                context={"symbol": symbol, "error": str(e), "error_type": type(e).__name__},
            )

    def get_sentiment(
        self,
        indicator_name: str,
        start: datetime,
        end: datetime,
    ) -> list[SentimentRecord]:
        raise NotImplementedError(
            f"YFinanceProvider 不支持情绪类指标 '{indicator_name}'"
        )

    def get_realtime_snapshot(self, symbols: list[str]) -> list[OHLCVRecord]:
        now_utc = datetime.now(timezone.utc)
        records = []
        for s in symbols:
            try:
                native_code = resolve_symbol(s, self.name)
                info = yf.Ticker(native_code).fast_info
                close = _to_float(info["last_price"])
                if close is None:
                    continue
                records.append(
                    OHLCVRecord(
                        symbol=s,
                        dt=now_utc,
                        open_=_to_float(info["open"]),
                        high=_to_float(info["high"]),
                        low=_to_float(info["low"]),
                        close=close,
                        close_adj=close,
                        volume=_to_float(info["volume"]),
                        freq=Freq.DAILY,
                        source=self.name,
                    )
                )
            except ProviderError:
                raise
            except Exception as e:
                raise ProviderError(
                    message="YFinance 实时快照请求失败",
                    context={"symbol": s, "error": str(e)},
                )
        return records

    def is_healthy(self) -> bool:
        """轻量健康检查：请求 SPY 最近 1 天数据。"""
        try:
            raw = yf.download("SPY", period="1d", progress=False, auto_adjust=False)
            return raw is not None and len(raw) > 0
        except Exception:
            return False


# =============================================================================
# 模块级工具函数
# =============================================================================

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
