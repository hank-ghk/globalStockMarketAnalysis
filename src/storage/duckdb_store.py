# =============================================================================
# Global Market Relay Pulse - DuckDB 存储层 (Task 1.5)
# =============================================================================
"""DuckDB 本地缓存存储。

表结构见 technologyArchitecture.md 第 4.1 节（ohlcv / sentiment_indicators /
provider_health_log / cache_meta）。所有写入采用 UPSERT 语义（INSERT OR REPLACE），
保证回填与实时采集重叠写入不报错（第 4.3 节）。

时区约定：TIMESTAMP 列统一存储 UTC naive（dt 的 UTC 值去掉 tzinfo）。
"""
import logging
from datetime import datetime, timezone
from typing import Iterable, Optional

import duckdb
import pandas as pd

from ..exceptions import CacheError
from ..providers.base import Freq, OHLCVRecord, SentimentRecord

logger = logging.getLogger("src.storage.duckdb_store")


def _utc_naive(dt: datetime) -> datetime:
    """任意 datetime -> UTC naive（DuckDB TIMESTAMP 存储格式）。"""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _utc_aware(dt: datetime) -> datetime:
    """UTC naive -> aware。"""
    return dt.replace(tzinfo=timezone.utc)


def _opt_float(value) -> Optional[float]:
    """DataFrame 单元格 -> float 或 None（NaN/NaT 处理）。"""
    if value is None or pd.isna(value):
        return None
    return float(value)


class DuckDBStore:
    """DuckDB 存储封装：建表、UPSERT 写入、范围查询、缓存元数据。"""

    def __init__(self, db_path: str = "./data/cache.db"):
        try:
            self.conn = duckdb.connect(db_path)
        except Exception as e:
            raise CacheError(
                message="无法打开 DuckDB 数据库",
                context={"db_path": db_path, "error": str(e)},
            )
        self.db_path = db_path
        self.init_schema()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------
    def init_schema(self) -> None:
        """按 technologyArchitecture.md 第 4.1 节建表（幂等）。"""
        try:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ohlcv (
                    symbol VARCHAR NOT NULL,
                    dt TIMESTAMP NOT NULL,
                    open_ DOUBLE,
                    high DOUBLE,
                    low DOUBLE,
                    close DOUBLE,
                    close_adj DOUBLE,
                    volume DOUBLE,
                    freq VARCHAR NOT NULL,
                    source VARCHAR NOT NULL,
                    flag VARCHAR,
                    PRIMARY KEY (symbol, dt, freq)
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sentiment_indicators (
                    indicator_name VARCHAR NOT NULL,
                    dt TIMESTAMP NOT NULL,
                    value DOUBLE,
                    source VARCHAR NOT NULL,
                    PRIMARY KEY (indicator_name, dt)
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS provider_health_log (
                    provider_name VARCHAR NOT NULL,
                    checked_at TIMESTAMP NOT NULL,
                    status VARCHAR NOT NULL,
                    error_message VARCHAR
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache_meta (
                    key VARCHAR PRIMARY KEY,
                    cached_at TIMESTAMP NOT NULL
                )
                """
            )
        except Exception as e:
            raise CacheError(
                message="DuckDB 建表失败",
                context={"db_path": self.db_path, "error": str(e)},
            )

    # ------------------------------------------------------------------
    # ohlcv 读写（UPSERT 语义）
    # ------------------------------------------------------------------
    def upsert_ohlcv(self, records: Iterable[OHLCVRecord]) -> int:
        """批量写入行情记录，主键冲突时覆盖（INSERT OR REPLACE）。返回写入行数。"""
        rows = []
        for r in records:
            rows.append(
                (
                    r.symbol,
                    _utc_naive(r.dt),
                    r.open_,
                    r.high,
                    r.low,
                    r.close,
                    r.close_adj,
                    r.volume,
                    r.freq.value,
                    r.source,
                    r.flag,
                )
            )
        if not rows:
            return 0
        try:
            self.conn.executemany(
                """
                INSERT OR REPLACE INTO ohlcv
                (symbol, dt, open_, high, low, close, close_adj, volume, freq, source, flag)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            return len(rows)
        except Exception as e:
            raise CacheError(
                message="DuckDB 写入 ohlcv 失败",
                context={"db_path": self.db_path, "row_count": len(rows), "error": str(e)},
            )

    def upsert_ohlcv_df(self, df: pd.DataFrame) -> int:
        """从标准列名 DataFrame（api.md 第 7 节 fetch_ohlcv 输出）批量写入（UPSERT）。

        dt 列要求为 UTC aware；内部统一转 UTC naive 存储。
        返回写入行数。
        """
        if df is None or df.empty:
            return 0
        expected = {"symbol", "dt", "freq", "source"}
        missing = expected - set(df.columns)
        if missing:
            raise CacheError(
                message="upsert_ohlcv_df 缺少必要列",
                context={"missing_columns": sorted(missing)},
            )
        records = []
        for _, row in df.iterrows():
            dt = row["dt"]
            if isinstance(dt, pd.Timestamp):
                dt = dt.to_pydatetime()
            freq_value = row["freq"]
            # 兼容 Freq 枚举对象与 "1d" 字符串（str(Freq.DAILY) == "Freq.DAILY" 陷阱）
            if hasattr(freq_value, "value"):
                freq = freq_value
            else:
                freq = Freq(str(freq_value))
            records.append(
                OHLCVRecord(
                    symbol=str(row["symbol"]),
                    dt=dt,
                    open_=_opt_float(row.get("open_")),
                    high=_opt_float(row.get("high")),
                    low=_opt_float(row.get("low")),
                    close=_opt_float(row.get("close")),
                    close_adj=_opt_float(row.get("close_adj")),
                    volume=_opt_float(row.get("volume")),
                    freq=freq,
                    source=str(row["source"]),
                    flag=(str(row["flag"]) if pd.notna(row.get("flag")) else None),
                )
            )
        return self.upsert_ohlcv(records)

    def query_ohlcv(
        self,
        symbol: str,
        freq: Freq,
        start: datetime,
        end: datetime,
    ) -> pd.DataFrame:
        """范围查询，返回列与 api.md 第 7 节一致（dt 为 UTC aware）。"""
        try:
            df = self.conn.execute(
                """
                SELECT symbol, dt, open_, high, low, close, close_adj, volume, freq, source, flag
                FROM ohlcv
                WHERE symbol = ? AND freq = ? AND dt >= ? AND dt <= ?
                ORDER BY dt ASC
                """,
                [symbol, freq.value, _utc_naive(start), _utc_naive(end)],
            ).fetchdf()
        except Exception as e:
            raise CacheError(
                message="DuckDB 查询 ohlcv 失败",
                context={"symbol": symbol, "freq": freq.value, "error": str(e)},
            )
        if not df.empty:
            df["dt"] = pd.to_datetime(df["dt"]).dt.tz_localize("UTC")
        return df

    # ------------------------------------------------------------------
    # sentiment 读写（UPSERT 语义）
    # ------------------------------------------------------------------
    def upsert_sentiment(self, records: Iterable[SentimentRecord]) -> int:
        rows = [
            (r.indicator_name, _utc_naive(r.dt), r.value, r.source) for r in records
        ]
        if not rows:
            return 0
        try:
            self.conn.executemany(
                """
                INSERT OR REPLACE INTO sentiment_indicators
                (indicator_name, dt, value, source)
                VALUES (?, ?, ?, ?)
                """,
                rows,
            )
            return len(rows)
        except Exception as e:
            raise CacheError(
                message="DuckDB 写入 sentiment_indicators 失败",
                context={"db_path": self.db_path, "row_count": len(rows), "error": str(e)},
            )

    def query_sentiment(
        self,
        indicator_name: str,
        start: datetime,
        end: datetime,
    ) -> pd.DataFrame:
        try:
            df = self.conn.execute(
                """
                SELECT indicator_name, dt, value, source
                FROM sentiment_indicators
                WHERE indicator_name = ? AND dt >= ? AND dt <= ?
                ORDER BY dt ASC
                """,
                [indicator_name, _utc_naive(start), _utc_naive(end)],
            ).fetchdf()
        except Exception as e:
            raise CacheError(
                message="DuckDB 查询 sentiment_indicators 失败",
                context={"indicator_name": indicator_name, "error": str(e)},
            )
        if not df.empty:
            df["dt"] = pd.to_datetime(df["dt"]).dt.tz_localize("UTC")
        return df

    # ------------------------------------------------------------------
    # 缓存元数据（cache_first 中间件使用）
    # ------------------------------------------------------------------
    def get_cache_timestamp(self, key: str) -> Optional[datetime]:
        """返回缓存条目写入时刻（UTC aware）；不存在返回 None。"""
        try:
            row = self.conn.execute(
                "SELECT cached_at FROM cache_meta WHERE key = ?", [key]
            ).fetchone()
        except Exception as e:
            raise CacheError(
                message="DuckDB 查询 cache_meta 失败",
                context={"key": key, "error": str(e)},
            )
        if row is None:
            return None
        return _utc_aware(row[0])

    def set_cache_timestamp(self, key: str, cached_at: Optional[datetime] = None) -> None:
        """写入/更新缓存条目时间戳（UPSERT）。"""
        ts = _utc_naive(cached_at or datetime.now(timezone.utc))
        try:
            self.conn.execute(
                "INSERT OR REPLACE INTO cache_meta (key, cached_at) VALUES (?, ?)",
                [key, ts],
            )
        except Exception as e:
            raise CacheError(
                message="DuckDB 写入 cache_meta 失败",
                context={"key": key, "error": str(e)},
            )

    # ------------------------------------------------------------------
    # 运维
    # ------------------------------------------------------------------
    def record_health(self, provider_name: str, status: str, error_message: str | None = None) -> None:
        """写入 Provider 健康日志（provider_health_log）。"""
        try:
            self.conn.execute(
                """
                INSERT INTO provider_health_log (provider_name, checked_at, status, error_message)
                VALUES (?, ?, ?, ?)
                """,
                [provider_name, _utc_naive(datetime.now(timezone.utc)), status, error_message],
            )
        except Exception as e:
            raise CacheError(
                message="DuckDB 写入 provider_health_log 失败",
                context={"provider_name": provider_name, "error": str(e)},
            )

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
