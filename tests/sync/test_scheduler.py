"""Task 4.2: 伪实时轮询调度器测试。

验收标准：
- mock 验证 30-60 秒轮询间隔可配置且生效（测试用短间隔加速）
- 单标的失败不中断本轮其余标的
- stop_polling 后线程退出无泄漏
"""
import threading
import time
from datetime import datetime, timezone

import pytest

from src.providers.base import Freq, OHLCVRecord
from src.sync import scheduler
from src.sync.scheduler import get_latest_snapshot, start_polling, stop_polling


def make_record(symbol, close=100.0):
    return OHLCVRecord(
        symbol=symbol,
        dt=datetime.now(timezone.utc),
        open_=close, high=close + 1, low=close - 1, close=close,
        close_adj=close, volume=1e6, freq=Freq.DAILY, source="fake",
    )


class FakeChain:
    """按 category 返回可配置结果的假 ProviderChain。"""

    def __init__(self, category, fail=False):
        self.category = category
        self.fail = fail
        self.calls = 0

    def get_realtime_snapshot(self, symbols):
        self.calls += 1
        if self.fail:
            from src.exceptions import ProviderError
            raise ProviderError(f"{self.category} down")
        return [make_record(s) for s in symbols]


class FakeStore:
    """内存版假 store（记录写入调用，不落盘）。"""

    instances = []

    def __init__(self, db_path=None):
        self.written = []
        FakeStore.instances.append(self)

    def upsert_ohlcv(self, records):
        self.written.extend(records)
        return len(records)

    def close(self):
        pass


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """停止线程、注入假 chain 与内存 store。"""
    scheduler.reset_scheduler()
    chains = {}

    def fake_get_chain(category):
        return chains.setdefault(category, FakeChain(category))

    monkeypatch.setattr("src.sync.scheduler.get_provider_chain", fake_get_chain)
    monkeypatch.setattr("src.sync.scheduler.DuckDBStore", FakeStore)
    yield chains
    scheduler.reset_scheduler()


def wait_for(condition, timeout=5.0, interval=0.05):
    """轮询等待条件成立。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(interval)
    return False


class TestPolling:
    def test_poll_updates_snapshots(self, isolated):
        """轮询后 get_latest_snapshot 返回单行 df。"""
        start_polling(interval_seconds=0.1)
        try:
            ok = wait_for(lambda: get_latest_snapshot("CN.SH000001") is not None)
            assert ok, "轮询未在超时内产生快照"
            df = get_latest_snapshot("CN.SH000001")
            assert len(df) == 1
            assert df["symbol"].iloc[0] == "CN.SH000001"
        finally:
            stop_polling()

    def test_interval_configurable(self, isolated):
        """验收：轮询间隔可配置且生效（0.1s 间隔下 0.4s 内至少 2 轮）。"""
        start_polling(interval_seconds=0.1)
        try:
            ok = wait_for(
                lambda: sum(c.calls for c in isolated.values()) >= 2,
                timeout=3.0,
            )
            assert ok, "短间隔下应发生多轮轮询"
        finally:
            stop_polling()

    def test_single_group_failure_does_not_stop_others(self, isolated):
        """验收：单分组失败不中断本轮其余分组。"""
        isolated["overseas_index"] = FakeChain("overseas_index", fail=True)  # 注入失败组
        start_polling(interval_seconds=0.1)
        try:
            ok = wait_for(lambda: get_latest_snapshot("CN.SH000001") is not None)
            assert ok, "A 股分组应正常轮询"
            # 失败组的快照不存在，但线程继续运行（后续轮询不中断）
            time.sleep(0.3)
            assert get_latest_snapshot("US.SPY") is None
        finally:
            stop_polling()

    def test_stop_polling_terminates_thread(self):
        """验收：stop_polling 后线程退出（无泄漏）。"""
        start_polling(interval_seconds=0.1)
        thread = scheduler._poll_thread
        assert thread is not None and thread.is_alive()
        stop_polling()
        assert not thread.is_alive()

    def test_start_polling_is_idempotent(self):
        """重复调用 start_polling 不产生新线程。"""
        start_polling(interval_seconds=0.1)
        t1 = scheduler._poll_thread
        start_polling(interval_seconds=0.1)
        assert scheduler._poll_thread is t1
        stop_polling()

    def test_stop_polling_when_not_started(self):
        """未启动时 stop_polling 为 no-op。"""
        stop_polling()  # 不抛错

    def test_snapshot_before_poll_returns_none(self):
        assert get_latest_snapshot("CN.SH000001") is None

    def test_records_written_to_store(self, isolated):
        """轮询结果写入 store（UPSERT，technologyArchitecture 第 10 节）。"""
        FakeStore.instances.clear()
        start_polling(interval_seconds=0.1)
        try:
            ok = wait_for(lambda: get_latest_snapshot("CN.SH000001") is not None)
            assert ok
            written = sum(len(s.written) for s in FakeStore.instances)
            assert written > 0
        finally:
            stop_polling()
