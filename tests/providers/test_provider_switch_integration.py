"""Task 1.7: 数据源切换集成测试（test-plan.md 第 4.3 节）。

目标：验证"改配置不改代码"的核心架构承诺——修改 data_sources.yaml 后
Registry 重新加载，调用链发生变化（含热重载失败时保留旧链）。
"""
import os
import time
from datetime import datetime, timezone

import pytest

from src.exceptions import ConfigError
from src.providers.base import Freq, OHLCVRecord
from src.providers.failover import CircuitBreaker
from src.providers.registry import (
    ProviderChain,
    get_provider_chain,
    reset_registry,
)
from src.providers import registry as registry_module


def make_records(source="primary"):
    return [
        OHLCVRecord(
            symbol="CN.SH000001",
            dt=datetime(2024, 1, 2, tzinfo=timezone.utc),
            open_=100.0, high=101.0, low=99.0, close=100.5,
            close_adj=100.5, volume=1e6, freq=Freq.DAILY, source=source,
        )
    ]


class FakeProvider:
    def __init__(self, name, records=None):
        self.name = name
        self.records = records or make_records(source=name)

    def get_ohlcv(self, symbol, start, end, freq):
        return self.records

    def get_sentiment(self, indicator_name, start, end):
        return []

    def get_realtime_snapshot(self, symbols):
        return self.records


@pytest.fixture
def isolated_registry(monkeypatch, tmp_path):
    """将 Registry 指向临时配置文件，并跳过 60 秒检查间隔。"""
    cfg = tmp_path / "data_sources.yaml"
    monkeypatch.setattr("src.providers.registry._CONFIG_PATH", str(cfg))
    monkeypatch.setattr("src.providers.registry._CHECK_INTERVAL_SECONDS", 0.0)
    reset_registry()
    yield cfg
    reset_registry()


def write_config(cfg, content: str):
    cfg.write_text(content, encoding="utf-8")
    # 强制更新 mtime（亚秒精度不足时保证变化可检测）
    st = cfg.stat()
    os.utime(cfg, (st.st_atime, st.st_mtime + 1.5))


class TestProviderSwitch:
    def test_switch_primary_changes_chain(self, isolated_registry, monkeypatch):
        """修改 primary 配置后，调用链发生变化。"""
        cfg = isolated_registry
        write_config(cfg, "providers:\n  a_stock:\n    primary: yfinance\n    fallback: []\n")
        monkeypatch.setattr("src.providers.registry._provider_factory",
                            lambda name: FakeProvider(name))

        chain = get_provider_chain("a_stock")
        assert [p.name for p in chain.providers] == ["yfinance"]

        # 修改配置：primary 切换到 akshare
        write_config(cfg, "providers:\n  a_stock:\n    primary: akshare\n    fallback: []\n")
        chain2 = get_provider_chain("a_stock")
        assert [p.name for p in chain2.providers] == ["akshare"]
        assert chain2 is not chain  # 重建了新链

    def test_fallback_change_reflected(self, isolated_registry, monkeypatch):
        cfg = isolated_registry
        write_config(
            cfg,
            "providers:\n"
            "  hang_seng:\n"
            "    primary: yfinance\n"
            "    fallback: [akshare]\n",
        )
        monkeypatch.setattr("src.providers.registry._provider_factory",
                            lambda name: FakeProvider(name))
        chain = get_provider_chain("hang_seng")
        assert [p.name for p in chain.providers] == ["yfinance", "akshare"]

        write_config(
            cfg,
            "providers:\n"
            "  hang_seng:\n"
            "    primary: yfinance\n"
            "    fallback: []\n",
        )
        chain2 = get_provider_chain("hang_seng")
        assert [p.name for p in chain2.providers] == ["yfinance"]

    def test_reload_failure_keeps_old_chain(self, isolated_registry, monkeypatch):
        """热重载失败（配置语法错误）时保留旧链，不中断运行。"""
        cfg = isolated_registry
        write_config(cfg, "providers:\n  a_stock:\n    primary: yfinance\n    fallback: []\n")
        monkeypatch.setattr("src.providers.registry._provider_factory",
                            lambda name: FakeProvider(name))

        chain = get_provider_chain("a_stock")
        assert [p.name for p in chain.providers] == ["yfinance"]

        # 写入语法错误的配置
        write_config(cfg, "providers: [unclosed\n  bad: yaml: ::\n")
        chain2 = get_provider_chain("a_stock")
        assert chain2 is chain  # 旧链保留
        assert [p.name for p in chain2.providers] == ["yfinance"]

    def test_unknown_provider_name_keeps_old_chain(self, isolated_registry, monkeypatch):
        """配置引用了未实现的 Provider：保留旧链（不抛未捕获异常）。"""
        cfg = isolated_registry

        def factory(name):
            if name == "tushare":  # tushare 未实现（第三阶段）
                raise ConfigError(f"未知的 Provider 名称: '{name}'")
            return FakeProvider(name)

        write_config(cfg, "providers:\n  a_stock:\n    primary: yfinance\n    fallback: []\n")
        monkeypatch.setattr("src.providers.registry._provider_factory", factory)

        chain = get_provider_chain("a_stock")

        write_config(cfg, "providers:\n  a_stock:\n    primary: tushare\n    fallback: []\n")
        # tushare 未实现 -> _provider_factory 抛 ConfigError -> 保留旧链
        chain2 = get_provider_chain("a_stock")
        assert chain2 is chain


class TestConfigValidation:
    def test_missing_file_raises_config_error(self, tmp_path, monkeypatch):
        missing = tmp_path / "not_exist.yaml"
        monkeypatch.setattr("src.providers.registry._CONFIG_PATH", str(missing))
        monkeypatch.setattr("src.providers.registry._CHECK_INTERVAL_SECONDS", 0.0)
        reset_registry()
        with pytest.raises(ConfigError):
            get_provider_chain("a_stock")
        reset_registry()

    def test_missing_providers_section_keeps_old_chain(self, isolated_registry, monkeypatch):
        cfg = isolated_registry
        write_config(cfg, "providers:\n  a_stock:\n    primary: yfinance\n    fallback: []\n")
        monkeypatch.setattr("src.providers.registry._provider_factory",
                            lambda name: FakeProvider(name))
        chain = get_provider_chain("a_stock")

        write_config(cfg, "other_section:\n  foo: bar\n")
        chain2 = get_provider_chain("a_stock")
        assert chain2 is chain


class TestChainSentimentSnapshot:
    def test_get_sentiment_fallback(self):
        class SentProvider:
            def __init__(self, name, fail=False):
                self.name = name
                self.fail = fail

            def get_sentiment(self, indicator_name, start, end):
                if self.fail:
                    from src.exceptions import ProviderError
                    raise ProviderError("fail")
                return [("northbound_funds", start, 1.0, self.name)]

        primary = SentProvider("primary", fail=True)
        fallback = SentProvider("fallback")
        cb = CircuitBreaker()
        chain = ProviderChain("northbound_funds", [primary, fallback], cb)
        result = chain.get_sentiment("northbound_funds",
                                     datetime(2024, 1, 1, tzinfo=timezone.utc),
                                     datetime(2024, 1, 31, tzinfo=timezone.utc))
        assert result[0][3] == "fallback"

    def test_get_realtime_snapshot_fallback(self):
        class SnapshotProvider:
            def __init__(self, name, fail=False):
                self.name = name
                self.fail = fail

            def get_realtime_snapshot(self, symbols):
                if self.fail:
                    from src.exceptions import ProviderError
                    raise ProviderError("fail")
                return make_records(source=self.name)

        primary = SnapshotProvider("primary", fail=True)
        fallback = SnapshotProvider("fallback")
        cb = CircuitBreaker()
        chain = ProviderChain("a_stock", [primary, fallback], cb)
        result = chain.get_realtime_snapshot(["CN.SH000001"])
        assert result[0].source == "fallback"

    def test_get_sentiment_all_failed(self):
        from src.exceptions import AllProvidersFailedError

        class SentProvider:
            def __init__(self, name):
                self.name = name

            def get_sentiment(self, indicator_name, start, end):
                raise NotImplementedError("not supported")

        primary = SentProvider("akshare")
        fallback = SentProvider("yfinance")
        cb = CircuitBreaker()
        chain = ProviderChain("northbound_funds", [primary, fallback], cb)
        with pytest.raises(AllProvidersFailedError) as exc_info:
            chain.get_sentiment("northbound_funds",
                                datetime(2024, 1, 1, tzinfo=timezone.utc),
                                datetime(2024, 1, 31, tzinfo=timezone.utc))
        names = {f["provider"] for f in exc_info.value.context["failures"]}
        assert names == {"akshare", "yfinance"}
