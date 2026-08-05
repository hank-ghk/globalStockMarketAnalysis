"""
YFinance Provider 专用 fixture 工具。

所有测试必须使用这些 mock 数据，不依赖真实网络请求。
模拟 yfinance 1.x 常见 API 的返回结构：
- yf.download(): MultiIndex 列的 DataFrame（单标的），index 为 tz-aware DatetimeIndex
- yf.Ticker().fast_info: dict-like 对象
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd


def make_download_df(
    symbol: str = "^HSI",
    start: str = "2024-01-01",
    end: str = "2024-01-10",
    tz: str = "Asia/Hong_Kong",
) -> pd.DataFrame:
    """
    模拟 yf.download(symbol, start, end, auto_adjust=False) 单标的返回。

    结构：MultiIndex 列 [Open, High, Low, Close, Adj Close, Volume] x [symbol]，
    索引为 tz-aware DatetimeIndex（默认 Asia/Hong_Kong）。
    """
    dates = pd.date_range(start, end, freq="B", tz=tz)
    n = len(dates)
    data = {
        "Open": [16000.0 + i * 50.0 for i in range(n)],
        "High": [16200.0 + i * 48.0 for i in range(n)],
        "Low": [15800.0 + i * 52.0 for i in range(n)],
        "Close": [16100.0 + i * 51.0 for i in range(n)],
        "Adj Close": [16090.0 + i * 51.0 for i in range(n)],
        "Volume": [5e8 + i * 5e6 for i in range(n)],
    }
    df = pd.DataFrame(data, index=dates)
    df.columns = pd.MultiIndex.from_tuples(
        [(col, symbol) for col in df.columns], names=["Price", "Ticker"]
    )
    return df


def make_empty_download_df() -> pd.DataFrame:
    """模拟 yf.download 无数据返回（空 DataFrame，含 MultiIndex 列）。"""
    cols = pd.MultiIndex.from_product(
        [["Open", "High", "Low", "Close", "Adj Close", "Volume"], ["^HSI"]],
        names=["Price", "Ticker"],
    )
    return pd.DataFrame(columns=cols)


class FakeFastInfo(dict):
    """模拟 yf.Ticker(...).fast_info 的 dict-like 行为。"""

    def __init__(self, last_price=16100.0, open_=16000.0, high=16200.0,
                 low=15800.0, volume=5e8):
        super().__init__(
            {
                "last_price": last_price,
                "open": open_,
                "high": high,
                "low": low,
                "volume": volume,
            }
        )


class FakeTicker:
    """模拟 yf.Ticker 对象（仅实现测试用到的 fast_info）。"""

    def __init__(self, symbol: str = "^HSI", fast_info: FakeFastInfo | None = None):
        self._symbol = symbol
        self._fast_info = fast_info or FakeFastInfo()

    @property
    def fast_info(self):
        return self._fast_info
