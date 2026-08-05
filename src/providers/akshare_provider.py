# =============================================================================
# Global Market Relay Pulse - AkShareProvider (Task 1.3)
# =============================================================================
"""AkShare 数据源适配器。

实现 DataProvider 抽象接口，接入 AkShare 免费数据源。
所有测试必须 mock 底层 akshare 函数（tests/fixtures/），禁止真实网络请求。

时区约定：
- akshare 返回的 date 列是"市场交易日"（无时刻），本 Provider 统一转换为
  该日期的 00:00 UTC（确定性约定，跨市场按自然日对齐，见 api.md 第 7 节交易日对齐）。
- 实时快照的 dt 为快照获取时刻的 UTC。
"""
import logging
from datetime import datetime, timezone

import akshare as ak  # noqa: N813  (项目内统一短名约定)

from ..exceptions import DataValidationError, ProviderError
from .base import (
    DataProvider,
    Freq,
    OHLCVRecord,
    SentimentRecord,
    load_symbol_mapping,
    resolve_symbol,
)

logger = logging.getLogger("src.providers.akshare_provider")


class AkShareProvider(DataProvider):
    name = "akshare"
    priority = 1

    # market 字段取值 -> akshare 接口分派
    _INDEX_API_BY_MARKET = {
        "A 股": "stock_zh_index_daily",
        "港股": "stock_hk_daily",
        "美股": "stock_us_index_daily",
    }

    def __init__(self, timeout_seconds: float = 10.0):
        self.timeout_seconds = timeout_seconds

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    @staticmethod
    def _get_market(symbol: str) -> str:
        """从 symbol_mapping 中查 market 字段。"""
        mapping = load_symbol_mapping()
        entry = mapping["_by_unified"].get(symbol)
        if entry is None:
            # resolve_symbol 已保证存在，此处兜底防御
            from ..exceptions import ConfigError
            raise ConfigError(
                message=f"Unified symbol '{symbol}' not found in mapping table.",
                context={"symbol": symbol},
            )
        return entry.get("market", "")

    def _fetch_ohlcv_raw(self, native_code: str, market: str) -> "object":
        """调用 akshare 接口获取原始行情 DataFrame（全量历史，本地过滤）。"""
        if market in self._INDEX_API_BY_MARKET:
            api_name = self._INDEX_API_BY_MARKET[market]
            api_fn = getattr(ak, api_name)
            if api_name == "stock_hk_daily":
                return api_fn(symbol=native_code, adjustflag="")
            return api_fn(symbol=native_code)
        if market == "外汇":
            return ak.currency_cftdm_uld()
        raise NotImplementedError(
            f"AkShareProvider 不支持 market='{market}' 的日线行情"
        )

    def _to_ohlcv_records(
        self,
        raw: "object",
        symbol: str,
        freq: Freq,
        start: datetime,
        end: datetime,
    ) -> list:
        """原始 DataFrame -> OHLCVRecord 列表（UTC、升序、时间范围过滤）。"""
        if raw is None or len(raw) == 0:
            return []

        required = {"date", "open", "high", "low", "close", "volume"}
        missing = required - set(raw.columns)
        if missing:
            raise DataValidationError(
                message="AkShare 返回数据缺少必要列",
                context={"symbol": symbol, "missing_columns": sorted(missing)},
            )

        records = []
        for _, row in raw.iterrows():
            try:
                day = datetime.strptime(str(row["date"]), "%Y-%m-%d")
            except (ValueError, TypeError):
                raise DataValidationError(
                    message="AkShare date 列无法解析为 %Y-%m-%d",
                    context={"symbol": symbol, "raw_date": row.get("date")},
                )
            # 日线统一为当日 00:00 UTC（确定性约定，见模块 docstring）
            dt_utc = _date_to_utc(day)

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
                        close_adj=close,  # 指数/ETF 无复权，close_adj = close
                        volume=_to_float(row.get("volume")),
                        freq=freq,
                        source=self.name,
                    )
                )
            except (ValueError, TypeError) as e:
                raise DataValidationError(
                    message="AkShare 返回数据存在无法转换为 float 的数值字段",
                    context={"symbol": symbol, "raw_row": dict(row), "error": str(e)},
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
                f"AkShareProvider 当前仅支持日线行情 (freq={freq.value})"
            )
        try:
            native_code = resolve_symbol(symbol, self.name)
            market = self._get_market(symbol)
            raw = self._fetch_ohlcv_raw(native_code, market)
            return self._to_ohlcv_records(raw, symbol, freq, start, end)
        except (ProviderError, DataValidationError, NotImplementedError):
            raise
        except Exception as e:
            logger.warning("AkShare get_ohlcv failed: %s", e, extra={"symbol": symbol})
            raise ProviderError(
                message="AkShare 请求失败",
                context={"symbol": symbol, "error": str(e), "error_type": type(e).__name__},
            )

    def get_sentiment(
        self,
        indicator_name: str,
        start: datetime,
        end: datetime,
    ) -> list[SentimentRecord]:
        if indicator_name != "northbound_funds":
            raise NotImplementedError(
                f"AkShareProvider 不支持指标 '{indicator_name}'"
            )
        # akshare >= 1.16 起接口更名为 stock_hsgt_hist_em（旧 north_money_flow_em 已移除）
        try:
            raw = ak.stock_hsgt_hist_em(symbol="北向资金")
        except Exception as e:
            raise ProviderError(
                message="AkShare 北向资金请求失败",
                context={"indicator_name": indicator_name, "error": str(e)},
            )

        if raw is None or len(raw) == 0 or "当日成交净买额" not in raw.columns:
            raise DataValidationError(
                message="AkShare 北向资金返回数据缺少必要列或为空",
                context={"indicator_name": indicator_name, "columns": list(raw.columns) if raw is not None else None},
            )

        records = []
        for _, row in raw.iterrows():
            try:
                day = datetime.strptime(str(row["日期"]), "%Y-%m-%d")
            except (ValueError, TypeError):
                raise DataValidationError(
                    message="北向资金日期列无法解析",
                    context={"raw_date": row.get("日期")},
                )
            dt_utc = _date_to_utc(day)
            if start is not None and dt_utc.date() < start.date():
                continue
            if end is not None and dt_utc.date() > end.date():
                continue
            value = _to_float(row.get("当日成交净买额"))
            if value is None:
                # 数据源披露缺失（如 2024-08 后北向停止披露），跳过该行而非伪造数值
                logger.info(
                    "北向资金披露缺失，跳过 %s",
                    row.get("日期"),
                    extra={"indicator_name": indicator_name},
                )
                continue
            records.append(
                SentimentRecord(
                    indicator_name=indicator_name,
                    dt=dt_utc,
                    value=value,
                    source=self.name,
                )
            )
        records.sort(key=lambda r: r.dt)
        return records

    def get_realtime_snapshot(self, symbols: list[str]) -> list[OHLCVRecord]:
        """实时快照。仅支持 A 股指数（ak.stock_zh_index_spot_em），
        非 A 股标的抛 NotImplementedError 交由上层 fallback。"""
        a_stock_symbols = []
        for s in symbols:
            market = self._get_market(s)
            if market != "A 股":
                raise NotImplementedError(
                    f"AkShareProvider 实时快照仅支持 A 股指数 (symbol={s})"
                )
            a_stock_symbols.append(s)

        try:
            raw = ak.stock_zh_index_spot_em()
        except Exception as e:
            raise ProviderError(
                message="AkShare 实时快照请求失败",
                context={"symbols": symbols, "error": str(e)},
            )

        if raw is None or len(raw) == 0 or "代码" not in raw.columns:
            raise DataValidationError(
                message="AkShare 实时快照返回数据缺少必要列",
                context={"columns": list(raw.columns) if raw is not None else None},
            )

        now_utc = datetime.now(timezone.utc)
        records = []
        for s in a_stock_symbols:
            native_code = resolve_symbol(s, self.name)  # 如 "sh000001"
            # spot 表代码为纯数字（如 "000001"）
            digits = native_code[2:] if native_code[:2] in ("sh", "sz") else native_code
            match = raw[raw["代码"].astype(str) == digits]
            if match.empty:
                continue
            row = match.iloc[0]
            try:
                records.append(
                    OHLCVRecord(
                        symbol=s,
                        dt=now_utc,
                        open_=_to_float(row.get("今开")),
                        high=_to_float(row.get("最高")),
                        low=_to_float(row.get("最低")),
                        close=_to_float(row.get("最新价")),
                        close_adj=_to_float(row.get("最新价")),
                        volume=_to_float(row.get("成交量")),
                        freq=Freq.DAILY,
                        source=self.name,
                    )
                )
            except (ValueError, TypeError):
                raise DataValidationError(
                    message="AkShare 实时快照存在无法转换为 float 的字段",
                    context={"symbol": s, "raw_row": dict(row)},
                )
        return records

    def is_healthy(self) -> bool:
        """轻量健康检查：请求一个已知稳定标的的最新日线（本地仅取第一行）。"""
        try:
            raw = ak.stock_zh_index_daily(symbol="sh000001")
            return raw is not None and len(raw) > 0
        except Exception:
            return False


# =============================================================================
# 模块级工具函数
# =============================================================================

def _to_float(value) -> float | None:
    """akshare 常返回字符串型数字，统一转换；None/NaN 返回 None。"""
    if value is None:
        return None
    try:
        f = float(value)
    except (ValueError, TypeError):
        return None
    if f != f:  # NaN
        return None
    return f


def _date_to_utc(day: datetime) -> datetime:
    """市场日期（无时区）-> 当日 00:00 UTC。"""
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
