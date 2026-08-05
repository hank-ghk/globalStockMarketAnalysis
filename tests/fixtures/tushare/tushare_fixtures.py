"""
Tushare Provider 专用 fixture 工具。

模拟 tushare pro_api 的常见接口返回：
- pro.index_daily(ts_code=...): A 股指数日线
- pro.trade_cal(...): 交易日历（健康检查用）
"""
from __future__ import annotations

import pandas as pd


def make_index_daily_df(
    ts_code: str = "000001.SH",
    start: str = "20240101",
    n: int = 5,
) -> pd.DataFrame:
    """
    模拟 pro.index_daily() 返回的 A 股指数日线。

    Tushare 列名：trade_date, ts_code, open, high, low, close, pre_close,
    change, pct_chg, vol, amount
    """
    dates = pd.date_range("2024-01-02", periods=n, freq="B")
    return pd.DataFrame(
        {
            "trade_date": [d.strftime("%Y%m%d") for d in dates],
            "ts_code": [ts_code] * n,
            "open": [3000.0 + i * 1.5 for i in range(n)],
            "high": [3010.0 + i * 1.2 for i in range(n)],
            "low": [2990.0 + i * 1.8 for i in range(n)],
            "close": [3005.0 + i * 1.6 for i in range(n)],
            "pre_close": [3000.0 + i * 1.6 for i in range(n)],
            "change": [5.0 + i * 1.6 for i in range(n)],
            "pct_chg": [0.17 + i * 0.05 for i in range(n)],
            "vol": [1.0e9 + i * 1e7 for i in range(n)],
            "amount": [5.0e8 + i * 5e6 for i in range(n)],
        }
    )


def make_empty_df() -> pd.DataFrame:
    """模拟无数据返回。"""
    return pd.DataFrame(columns=["trade_date", "ts_code", "open", "high", "low",
                                 "close", "pre_close", "change", "pct_chg", "vol", "amount"])


class FakePro:
    """模拟 tushare.pro_api(token) 返回的 Pro API 对象。"""

    def __init__(self, daily_df: pd.DataFrame | None = None, fail=False):
        self._daily_df = daily_df if daily_df is not None else make_index_daily_df()
        self.fail = fail
        self.calls = {"index_daily": 0, "trade_cal": 0}

    def index_daily(self, **kwargs):
        self.calls["index_daily"] += 1
        if self.fail:
            raise RuntimeError("tushare api error")
        return self._daily_df

    def trade_cal(self, **kwargs):
        self.calls["trade_cal"] += 1
        if self.fail:
            raise RuntimeError("tushare api error")
        return pd.DataFrame({"cal_date": ["20240101", "20240102"], "is_open": [1, 1]})
