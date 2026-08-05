"""
AkShare Provider 专用 fixture 工具。

所有测试必须使用这些 mock 数据，不依赖真实网络请求。
模拟 AkShare v1.x 常见 API 返回的 DataFrame 格式。

说明：
- 本文件提供 fixture *生成器*（函数），用于灵活构造任意尺寸的测试数据；
- 静态 JSON 静态样本位于 tests/fixtures/akshare/ 等子目录（见 doc/test-plan.md 第 2.1 节），
  两者数据口径一致，Provider 测试可按需选择使用方式。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd


def make_ohlcv_df(
    symbol: str = "sh000001",
    start: str = "2024-01-01",
    end: str = "2024-01-10",
) -> pd.DataFrame:
    """
    模拟 stock_zh_index_daily() / stock_hk_daily(series_type=1) / futures_main_svs_hist_uld()
    返回的日线行情 DataFrame。

    AkShare 常见列名约定：
      date, open, high, low, close, volume(或turnover), amplitude, pctChg, change, turnover...
    close_adj 为后复权收盘价（指数类标的与 close 相同；个股由复权接口提供，Provider 负责换算）。
    """
    dates = pd.date_range(start, end, freq="B")  # 交易日，跳过周末
    return pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [3000.0 + i * 1.5 for i in range(len(dates))],
            "high": [3010.0 + i * 1.2 for i in range(len(dates))],
            "low": [2990.0 + i * 1.8 for i in range(len(dates))],
            "close": [3005.0 + i * 1.6 for i in range(len(dates))],
            "close_adj": [3005.0 + i * 1.6 for i in range(len(dates))],
            "volume": [1.0e9 + i * 1e7 for i in range(len(dates))],
            "amount": [5.0e8 + i * 5e6 for i in range(len(dates))],
            "amplitude": [str(0.5 + i * 0.01) for i in range(len(dates))],
            "pctChg": [str(0.3 + i * 0.1) for i in range(len(dates))],
            "change": [str(9.0 + i * 0.5) for i in range(len(dates))],
            "turnover": [str(0.8 + i * 0.01) for i in range(len(dates))],
        }
    )


def make_hk_ohlcv_df(start: str = "2024-01-01", end: str = "2024-01-10") -> pd.DataFrame:
    """
    模拟 stock_hk_daily() 返回的港股行情 DataFrame。
    港股列名略有不同：date, open, high, low, close, adjustflag, volume, turnover, pctChange
    """
    dates = pd.date_range(start, end, freq="B")
    return pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [16000.0 + i * 50.0 for i in range(len(dates))],
            "high": [16200.0 + i * 48.0 for i in range(len(dates))],
            "low": [15800.0 + i * 52.0 for i in range(len(dates))],
            "close": [16100.0 + i * 51.0 for i in range(len(dates))],
            "close_adj": [16100.0 + i * 51.0 for i in range(len(dates))],
            "volume": [5e8 + i * 5e6 for i in range(len(dates))],
            "turnover": [2.5e8 + i * 2e6 for i in range(len(dates))],
        }
    )


def make_us_index_ohlcv_df(start: str = "2024-01-01", end: str = "2024-01-10") -> pd.DataFrame:
    """
    模拟 stock_us_index_daily() 返回的美股指数行情 DataFrame。
    列名：date, open, high, low, close, volume, turnover...
    """
    dates = pd.date_range(start, end, freq="B")
    return pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [4500.0 + i * 10.0 for i in range(len(dates))],
            "high": [4550.0 + i * 9.0 for i in range(len(dates))],
            "low": [4480.0 + i * 11.0 for i in range(len(dates))],
            "close": [4530.0 + i * 10.5 for i in range(len(dates))],
            "close_adj": [4530.0 + i * 10.5 for i in range(len(dates))],
            "volume": [2e9 + i * 2e7 for i in range(len(dates))],
        }
    )


def make_realtime_snapshot_df() -> pd.DataFrame:
    """
    模拟 stock_zh_index_spot_em() / stock_hk_spot_em() 返回的实时行情快照 DataFrame。

    A股指数 snapshot 列名：
      序号, 代码, 名称, 最新价, 涨跌幅, 涨跌额, 成交量, 成交额, 振幅, 最高, 最低,
      今开, 昨收, 量比, 5分钟涨跌, 换手率, 市盈率-动态, 市净率...

    港股 snapshot 列名类似但略有差异。
    """
    now = datetime.now()
    return pd.DataFrame(
        {
            "序号": [1, 2, 3],
            "代码": ["000001", "399006", "399005"],
            "名称": ["上证指数", "创业板指", "沪深300"],
            "最新价": [3050.0, 2100.0, 3800.0],
            "涨跌幅": [0.5, -0.3, 0.2],
            "涨跌额": [15.2, -6.3, 7.6],
            "成交量": [4.5e9, 3.2e9, 5.1e9],
            "成交额": [3.8e9, 2.7e9, 4.3e9],
            "振幅": [1.2, 1.5, 0.9],
            "最高": [3060.0, 2110.0, 3810.0],
            "最低": [3040.0, 2090.0, 3790.0],
            "今开": [3045.0, 2095.0, 3795.0],
            "昨收": [3034.8, 2106.3, 3792.4],
            "量比": [0.95, 1.02, 0.88],
            "5分钟涨跌": [0.1, -0.2, 0.05],
            "换手率": [0.12, 0.18, 0.1],
        }
    )


def make_northbound_flow_df() -> pd.DataFrame:
    """
    模拟 stock_hsgt_hist_em(symbol='北向资金') 返回的北向资金历史流向 DataFrame
    （akshare >= 1.16 的现行接口，旧 north_money_flow_em 已移除）。

    列名：日期, 当日成交净买额, 买入成交额, 卖出成交额, 历史累计净买额,
          当日资金流入, 当日余额, 持股市值, 领涨股, 领涨股-涨跌幅, 沪深300, 沪深300-涨跌幅, 领涨股-代码
    """
    dates = pd.date_range("2024-01-02", periods=5, freq="B")
    return pd.DataFrame(
        {
            "日期": [d.strftime("%Y-%m-%d") for d in dates],
            "当日成交净买额": [8e8, -2e8, 5e8, -6e8, 1e9],
            "买入成交额": [6e9 + i * 5e8 for i in range(5)],
            "卖出成交额": [5.2e9 + i * 7e8 for i in range(5)],
            "历史累计净买额": [1.7e10 + i * 2e8 for i in range(5)],
            "当日资金流入": [9e8 - i * 1e8 for i in range(5)],
            "当日余额": [0.0] * 5,
            "持股市值": [2.5e12 + i * 1e10 for i in range(5)],
            "领涨股": ["恒银科技", "利柏特", "大众交通", "赛力斯", "贵州茅台"],
            "领涨股-涨跌幅": [10.04, 10.00, 10.09, 9.98, 3.20],
            "沪深300": [3800.0 + i * 10.0 for i in range(5)],
            "沪深300-涨跌幅": [0.5 + i * 0.2 for i in range(5)],
            "领涨股-代码": ["603106.SH", "605167.SH", "600611.SH", "601127.SH", "600519.SH"],
        }
    )


def make_fx_ohlcv_df(start: str = "2024-01-01", end: str = "2024-01-10") -> pd.DataFrame:
    """
    模拟 currency_cftdm_uld() / fx_spot_quote() 返回的数据。

    外汇通常用日线 OHLCV 格式：
      date, open, high, low, close, volume(可选为turnover)
    """
    dates = pd.date_range(start, end, freq="B")
    return pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [7.10 + i * 0.005 for i in range(len(dates))],
            "high": [7.12 + i * 0.004 for i in range(len(dates))],
            "low": [7.08 + i * 0.006 for i in range(len(dates))],
            "close": [7.11 + i * 0.005 for i in range(len(dates))],
            "close_adj": [7.11 + i * 0.005 for i in range(len(dates))],
        }
    )


def make_error_df() -> pd.DataFrame:
    """模拟 AkShare 返回空 DataFrame（通常表示查询失败但无异常）"""
    return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
