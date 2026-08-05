"""Task 2.1: 交易日对齐单元测试。

验收标准：
- 构造"A股休市、美股有数据"的日期序列，验证 align_trading_days 按目标市场交易日对齐
- ffill 填补缺失、仍缺失行被剔除
"""
from datetime import datetime, timezone

import pandas as pd
import pytest

from src.exceptions import ConfigError
from src.sync.trading_calendar import align_trading_days


def utc(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


def make_df():
    """构造 A 股 + 美股长表数据。

    A 股交易日：1/2, 1/3, 1/4（1/1 元旦休市）
    美股交易日：1/1, 1/2, 1/3, 1/4
    """
    rows = []
    a_days = [utc(2024, 1, 2), utc(2024, 1, 3), utc(2024, 1, 4)]
    us_days = [utc(2024, 1, 1), utc(2024, 1, 2), utc(2024, 1, 3), utc(2024, 1, 4)]
    for i, d in enumerate(a_days):
        rows.append({"symbol": "CN.SH000001", "dt": d, "close": 3000.0 + i, "open_": 2999.0 + i})
    for i, d in enumerate(us_days):
        rows.append({"symbol": "US.SPY", "dt": d, "close": 4500.0 + i, "open_": 4499.0 + i})
    return pd.DataFrame(rows)


class TestAlignBasics:
    def test_aligns_to_target_market_days(self):
        """以 A 股交易日为基准：输出只有 3 天（1/2, 1/3, 1/4），美股 1/1 行被剔除。"""
        df = make_df()
        aligned = align_trading_days(df, target_market="A 股")

        days = sorted(aligned["dt"].unique())
        assert days == [utc(2024, 1, 2), utc(2024, 1, 3), utc(2024, 1, 4)]

        # 每个 symbol 都有完整的 3 天（美股 1/1 缺失被剔除）
        counts = aligned.groupby("symbol").size()
        assert (counts == 3).all()

    def test_us_market_as_target(self):
        """以美股交易日为基准：输出 4 天；A 股 1/2 前向填充？——不，1/2 是 A 股首个交易日，1/1 无 A 股数据 -> 剔除。"""
        df = make_df()
        aligned = align_trading_days(df, target_market="美股")

        days = sorted(aligned["dt"].unique())
        assert len(days) == 4  # 1/1-1/4
        # A 股 1/1 无数据且无前置数据可 ffill -> 剔除该行
        a_rows = aligned[aligned["symbol"] == "CN.SH000001"]
        assert len(a_rows) == 3

    def test_ffill_fills_missing_values(self):
        """ffilled_cols 的列缺失值被前向填充（指数类序列场景）。"""
        df = make_df()
        # 构造：A 股 1/3 数据缺失（美股 1/3 正常）
        df.loc[(df["symbol"] == "CN.SH000001") & (df["dt"] == utc(2024, 1, 3)), "close"] = float("nan")
        aligned = align_trading_days(df, target_market="A 股")

        a = aligned[aligned["symbol"] == "CN.SH000001"].sort_values("dt")
        assert len(a) == 3
        # 1/3 的 close 由 1/2 前向填充（3000.0）
        day3 = a[a["dt"] == utc(2024, 1, 3)]
        assert day3["close"].iloc[0] == pytest.approx(3000.0)

    def test_still_missing_after_ffill_dropped(self):
        """填充后仍缺失的行被剔除（如 A 股 1/1 无前置数据）。"""
        df = make_df()
        aligned = align_trading_days(df, target_market="美股")
        a_rows = aligned[aligned["symbol"] == "CN.SH000001"]
        # 1/1 无 A 股数据且无前置 -> 剔除
        assert utc(2024, 1, 1) not in set(a_rows["dt"])

    def test_empty_input_returns_empty(self):
        assert align_trading_days(pd.DataFrame()).empty

    def test_output_sorted_by_dt(self):
        aligned = align_trading_days(make_df(), target_market="A 股")
        dts = list(aligned["dt"])
        assert dts == sorted(dts)


class TestValidation:
    def test_missing_symbol_column_raises(self):
        df = pd.DataFrame({"dt": [utc(2024, 1, 1)], "close": [1.0]})
        with pytest.raises(ConfigError):
            align_trading_days(df, target_market="A 股")

    def test_invalid_target_market_raises(self):
        with pytest.raises(ConfigError):
            align_trading_days(make_df(), target_market="不存在的市场")

    def test_no_symbol_of_target_market_raises(self):
        # df 只有美股 symbol，目标 A 股 -> ConfigError
        df = make_df()
        df = df[df["symbol"] == "US.SPY"]
        with pytest.raises(ConfigError):
            align_trading_days(df, target_market="A 股")


class TestFfilledCols:
    def test_ffilled_cols_limits_fill(self):
        """仅 ffilled_cols 中的列被填充；其它数值列缺失行被剔除。"""
        df = make_df()
        df.loc[(df["symbol"] == "CN.SH000001") & (df["dt"] == utc(2024, 1, 3)), "close"] = float("nan")
        df.loc[(df["symbol"] == "CN.SH000001") & (df["dt"] == utc(2024, 1, 3)), "open_"] = float("nan")

        # 只 ffill close，不 ffill open_ -> A 股 1/3 行 open_ 仍缺失 -> 整行剔除
        aligned = align_trading_days(df, target_market="A 股", ffilled_cols=["close"])
        a = aligned[aligned["symbol"] == "CN.SH000001"]
        assert len(a) == 2  # 1/3 行被剔除（open_ 未填充）
