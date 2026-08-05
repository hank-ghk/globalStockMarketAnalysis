# =============================================================================
# Global Market Relay Pulse - 交易日对齐 (Task 2.1)
# =============================================================================
"""跨市场交易日对齐。

背景（technologyArchitecture.md 第 5.1 节）：美股、港股、A 股假期不同，
同一自然日内可能"美股已收盘、A 股休市"，直接按自然日 join 会产生空值。

输入约定（长表格式，与 fetch_ohlcv 输出一致）：
    df 必须含 `symbol` 列与 `dt` 列；每个 symbol 的市场归属从
    config/symbol_mapping.yaml 的 market 字段推导。

算法：
    1. 目标市场交易日 = 属于 target_market 的所有 symbol 的 dt 去重集合（升序）
    2. 对每个 symbol 的序列按目标交易日 reindex（缺失行补 NaN）
    3. 对 ffilled_cols（默认全部数值列）做前向填充（仅限指数类序列，见 api.md）
    4. 填充后仍缺失的行剔除
    5. 输出按 dt 升序，仅含目标交易日
"""
import logging

import pandas as pd

from ..exceptions import ConfigError
from ..providers.base import load_symbol_mapping

logger = logging.getLogger("src.sync.trading_calendar")

# 非数值列（不参与 ffill / 缺失剔除）
_NON_VALUE_COLS = {"symbol", "dt", "freq", "source", "flag", "indicator_name"}


def align_trading_days(
    df: pd.DataFrame,
    on_col: str = "dt",
    target_market: str = "A 股",
    ffilled_cols: list[str] | None = None,
) -> pd.DataFrame:
    """以 target_market 的交易日为基准对齐多市场序列（长表格式）。

    Args:
        df: 长表 DataFrame，必须含 `symbol` 列与 `dt`（on_col）列
        on_col: 时间列名，默认 "dt"
        target_market: 目标市场（取值与 symbol_mapping.yaml 的 market 一致）
        ffilled_cols: 允许前向填充的列；None 时默认全部数值列

    Returns:
        按 dt 升序的对齐后长表（仅含目标交易日行）

    Raises:
        ConfigError: df 缺 symbol 列 / target_market 无对应 symbol /
                     target_market 不在 symbol_mapping 的 market 枚举中
    """
    if df is None or len(df) == 0:
        return df.copy() if df is not None else pd.DataFrame()

    if "symbol" not in df.columns:
        raise ConfigError(
            message="align_trading_days 输入必须为长表格式（含 symbol 列）",
            hint="先通过 repository.fetch_ohlcv 获取标准格式数据",
            context={"columns": list(df.columns)},
        )

    # 1. symbol -> market 推导
    mapping = load_symbol_mapping()
    market_by_symbol = {
        entry.get("unified_symbol"): entry.get("market") for entry in mapping["symbols"]
    }
    valid_markets = {m for m in market_by_symbol.values() if m}
    if target_market not in valid_markets:
        raise ConfigError(
            message=f"target_market='{target_market}' 不在 symbol_mapping 的 market 枚举中",
            context={"valid_markets": sorted(valid_markets)},
        )

    # 2. 目标市场交易日
    target_symbols = [
        s for s in df["symbol"].unique()
        if market_by_symbol.get(s) == target_market
    ]
    if not target_symbols:
        raise ConfigError(
            message=f"输入数据中不存在 market='{target_market}' 的 symbol",
            context={"symbols_in_df": sorted(df["symbol"].unique()), "target_market": target_market},
        )
    target_days = pd.DatetimeIndex(
        sorted(df.loc[df["symbol"].isin(target_symbols), on_col].unique())
    )

    # 3. 数值列：fill_cols 仅被 ffill；dropna 检查全部数值列（未填充列仍缺失则整行剔除）
    all_value_cols = [
        c for c in df.columns
        if c not in _NON_VALUE_COLS and pd.api.types.is_numeric_dtype(df[c])
    ]
    fill_cols = ffilled_cols or all_value_cols

    # 4. 按 symbol 分组：reindex 到目标交易日 + ffill + 剔除仍缺失
    pieces = []
    for sym, group in df.groupby("symbol", sort=False):
        g = group.set_index(on_col).reindex(target_days)
        for col in fill_cols:
            g[col] = g[col].ffill()
        g = g.dropna(subset=all_value_cols)
        g = g.reset_index(names=on_col)
        pieces.append(g)

    if not pieces:
        return pd.DataFrame(columns=df.columns)
    aligned = pd.concat(pieces, ignore_index=True)
    aligned = aligned.sort_values(on_col).reset_index(drop=True)
    return aligned
