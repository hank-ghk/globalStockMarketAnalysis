# =============================================================================
# Global Market Relay Pulse - 伪实时轮询调度器 (Task 4.2)
# =============================================================================
"""伪实时轮询调度器。

设计（technologyArchitecture.md 第 10 节）：
- 运行在 Dashboard 进程内的后台守护线程（单用户本地部署）
- 每个轮询周期：对 symbol_mapping 全部标的分组（按 data_category）调用
  ProviderChain.get_realtime_snapshot -> 写入 DuckDB（UPSERT）-> 更新内存快照
- 失败处理：单次轮询中单个 data_category 失败不中断本轮其余分组；不堆积重试
- Dashboard 通过 get_latest_snapshot(symbol) 读取最近一次成功轮询的结果
- 轮询线程异常必须记录日志，不允许静默退出
"""
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from ..providers.base import load_symbol_mapping
from ..providers.registry import get_provider_chain
from ..storage.duckdb_store import DuckDBStore

logger = logging.getLogger("src.sync.scheduler")

# market -> data_category（与 repository._MARKET_TO_CATEGORY 一致）
_MARKET_TO_CATEGORY = {
    "A 股": "a_stock",
    "港股": "hang_seng",
    "美股": "overseas_index",
    "外汇": "fx",
}

_poll_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_latest_snapshots: dict = {}
_snapshots_lock = threading.Lock()
_last_poll_at: Optional[datetime] = None


def start_polling(interval_seconds: int = 60) -> None:
    """启动后台轮询线程；已在运行时为幂等 no-op。

    Args:
        interval_seconds: 轮询间隔（秒），默认 60
    """
    global _poll_thread
    if _poll_thread is not None and _poll_thread.is_alive():
        return
    _stop_event.clear()
    _poll_thread = threading.Thread(
        target=_poll_loop,
        args=(interval_seconds,),
        daemon=True,
        name="relay-pulse-poller",
    )
    _poll_thread.start()
    logger.info("轮询调度器已启动，间隔 %ss", interval_seconds)


def stop_polling() -> None:
    """停止轮询线程；未启动时 no-op。"""
    global _poll_thread
    _stop_event.set()
    if _poll_thread is not None:
        _poll_thread.join(timeout=5.0)
        _poll_thread = None
    logger.info("轮询调度器已停止")


def get_latest_snapshot(symbol: str) -> Optional[pd.DataFrame]:
    """返回最近一次成功轮询的单行快照 df；从未成功轮询过返回 None。"""
    with _snapshots_lock:
        return _latest_snapshots.get(symbol)


def get_last_poll_at() -> Optional[datetime]:
    """最近一次轮询完成时刻（UTC）；从未轮询过返回 None。"""
    return _last_poll_at


# =============================================================================
# 内部实现
# =============================================================================

def _poll_loop(interval_seconds: float) -> None:
    while not _stop_event.is_set():
        cycle_start = time.monotonic()
        try:
            _poll_once()
        except Exception:
            logger.exception("轮询周期发生未预期异常（不中断后续周期）")
        elapsed = time.monotonic() - cycle_start
        _stop_event.wait(max(0.05, interval_seconds - elapsed))


def _poll_once() -> None:
    global _last_poll_at
    groups = _symbol_groups()
    store = DuckDBStore()
    try:
        for category, symbols in groups.items():
            try:
                chain = get_provider_chain(category)
                records = chain.get_realtime_snapshot(symbols)
                if records:
                    store.upsert_ohlcv(records)
                    with _snapshots_lock:
                        for r in records:
                            _latest_snapshots[r.symbol] = pd.DataFrame([r.model_dump()])
            except Exception as e:
                # 单个分组失败不中断本轮其余分组（technologyArchitecture 第 10 节）
                logger.warning(
                    "轮询分组 %s 失败: %s", category, e,
                    extra={"category": category, "symbols": symbols},
                )
        _last_poll_at = datetime.now(timezone.utc)
    finally:
        store.close()


def _symbol_groups() -> dict:
    """symbol_mapping 全部标的按 data_category 分组。"""
    mapping = load_symbol_mapping()
    groups: dict = {}
    for entry in mapping["symbols"]:
        market = entry.get("market")
        category = _MARKET_TO_CATEGORY.get(market)
        if category is None:
            continue
        groups.setdefault(category, []).append(entry["unified_symbol"])
    return groups


def reset_scheduler() -> None:
    """测试隔离：停止线程并清空状态。"""
    stop_polling()
    _stop_event.clear()
    with _snapshots_lock:
        _latest_snapshots.clear()
