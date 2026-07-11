# Global Market Relay Pulse - 接口文档

> 文档定位：本项目为本地单体工具，无对外 HTTP API，"接口"指**模块间的函数/类契约**。因为是纯 AI 开发，本文档要求每个接口的参数、返回值、异常都精确到可直接生成代码的程度——AI agent 实现时不应需要猜测任何签名细节。

---

## 1. 统一数据模型 (Unified Schema)

用 pydantic model 定义，放在 `src/providers/base.py`：

```python
from pydantic import BaseModel, field_validator
from datetime import datetime
from enum import Enum

class Freq(str, Enum):
    DAILY = "1d"
    MIN1 = "1m"
    MIN5 = "5m"
    TICK = "tick"

class OHLCVRecord(BaseModel):
    symbol: str              # 统一代码，如 "CN.SH000001"
    dt: datetime              # 必须为UTC，tzinfo不可为None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    close_adj: float | None = None
    volume: float | None = None
    freq: Freq
    source: str               # Provider名称，如 "akshare"
    flag: str | None = None   # "SUSPENDED" / "LIMIT_UP" / "LIMIT_DOWN" / None

    @field_validator("dt")
    @classmethod
    def dt_must_be_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("dt must be timezone-aware (UTC)")
        return v

class SentimentRecord(BaseModel):
    indicator_name: str       # 如 "northbound_funds" / "financing_balance"
    dt: datetime
    value: float
    source: str
```

**约束**：任何函数只要涉及跨模块传输行情数据，参数/返回值类型必须是 `list[OHLCVRecord]` 或 `pd.DataFrame`（列名与上述字段完全一致），不允许自定义临时 dict 结构。

---

## 2. DataProvider 抽象接口

文件：`src/providers/base.py`

```python
from abc import ABC, abstractmethod
from datetime import datetime

class DataProvider(ABC):

    name: str          # 类属性，Provider唯一标识，如 "akshare"
    priority: int       # 类属性，数字越小优先级越高

    @abstractmethod
    def get_ohlcv(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        freq: Freq,
    ) -> list[OHLCVRecord]:
        """
        获取历史行情。
        参数:
            symbol: 统一代码（非Provider自身代码，内部自行查映射表转换）
            start, end: UTC时间范围，闭区间
            freq: 数据粒度
        返回:
            按dt升序排列的OHLCVRecord列表；无数据时返回空列表（不抛异常）
        异常:
            ProviderError: 网络请求失败、Provider接口报错
            DataValidationError: 返回数据无法通过Schema校验
        """
        ...

    @abstractmethod
    def get_sentiment(
        self,
        indicator_name: str,
        start: datetime,
        end: datetime,
    ) -> list[SentimentRecord]:
        """
        获取情绪类指标（北向资金/两融余额等），非所有Provider都支持。
        不支持时抛出 NotImplementedError，Registry层需捕获并跳过该Provider。
        """
        ...

    @abstractmethod
    def get_realtime_snapshot(self, symbols: list[str]) -> list[OHLCVRecord]:
        """
        获取最新快照，用于伪实时轮询。dt字段为快照获取时刻(UTC)。
        """
        ...

    @abstractmethod
    def is_healthy(self) -> bool:
        """
        健康检查，应为轻量请求（如请求1个已知稳定标的的最新价），
        超时时间不超过5秒，超时视为False，不允许阻塞主流程。
        """
        ...
```

---

## 3. Symbol 映射

文件：`config/symbol_mapping.yaml`，加载后提供以下函数（`src/providers/base.py` 或独立 `symbol_map.py`）：

```python
def resolve_symbol(unified_symbol: str, provider_name: str) -> str:
    """
    将统一代码转换为指定Provider所需的代码。
    异常:
        ConfigError: unified_symbol 不在映射表中，或该Provider无对应代码
    """
    ...

def load_symbol_mapping(path: str = "config/symbol_mapping.yaml") -> dict:
    """加载并校验映射表格式，缺少必填列（unified_symbol/market）时抛ConfigError"""
    ...
```

映射表 YAML 格式约定：

```yaml
symbols:
  - unified_symbol: "CN.SH000001"
    name: "上证综指"
    market: "A股"
    codes:
      akshare: "sh000001"
      yfinance: "000001.SS"
      tushare: "000001.SH"
  - unified_symbol: "HK.HSI"
    name: "恒生指数"
    market: "港股"
    codes:
      akshare: "HSI"
      yfinance: "^HSI"
```

---

## 4. Registry / ProviderChain

文件：`src/providers/registry.py`

```python
class ProviderChain:
    """按优先级封装 primary + fallback Provider，对外表现为单一Provider"""

    def get_ohlcv(self, symbol: str, start: datetime, end: datetime, freq: Freq) -> list[OHLCVRecord]:
        """
        依次尝试链上Provider，任一成功即返回。
        异常:
            AllProvidersFailedError: 链上全部Provider均失败时抛出，
            异常信息需包含每个Provider失败的具体原因（便于排查）
        """
        ...


def get_provider_chain(data_category: str) -> ProviderChain:
    """
    唯一对外入口。data_category 取值需与 config/data_sources.yaml 中的key一致，
    如 "a_stock" / "overseas_index" / "fx" / "northbound_funds"。
    异常:
        ConfigError: data_category 在配置文件中不存在
    """
    ...
```

`config/data_sources.yaml` 格式约定（供 Registry 解析）：

```yaml
providers:
  a_stock:
    primary: akshare
    fallback: [tushare]
  overseas_index:
    primary: yfinance
    fallback: []
  fx:
    primary: yfinance
    fallback: [akshare]
  northbound_funds:
    primary: akshare
    fallback: []

retry:
  max_attempts: 3
  backoff_seconds: 2

rate_limit:
  akshare: { qps: 1 }
  yfinance: { qps: 2 }
  tushare: { qps: 2 }

cache:
  backend: duckdb
  ttl_seconds:
    "1d": 3600
    "1m": 60
```

---

## 5. Failover / 健康检查

文件：`src/providers/failover.py`

```python
class ProviderHealthState(str, Enum):
    HEALTHY = "HEALTHY"
    UNHEALTHY = "UNHEALTHY"

class CircuitBreaker:
    def record_success(self, provider_name: str) -> None: ...
    def record_failure(self, provider_name: str) -> None: ...
    def get_state(self, provider_name: str) -> ProviderHealthState: ...
    def should_skip(self, provider_name: str) -> bool:
        """UNHEALTHY且未到重试冷却时间时返回True，调用方应跳过该Provider直接走fallback"""
        ...

def get_all_provider_status() -> dict[str, ProviderHealthState]:
    """供健康面板调用，返回全部已注册Provider的当前状态"""
    ...
```

---

## 6. 限流与缓存中间件

文件：`src/providers/middleware.py`

```python
def rate_limited(provider_name: str):
    """装饰器，按 data_sources.yaml 中 rate_limit 配置节流"""
    ...

def cache_first(freq: Freq):
    """
    装饰器，作用于 get_ohlcv 类方法。
    查询DuckDB缓存 -> 命中且未过期直接返回 -> 未命中调用被装饰函数并写入缓存。
    缓存key格式: f"{symbol}_{freq.value}_{start.date()}_{end.date()}"
    """
    ...
```

---

## 7. Repository（Sync层对外统一入口）

文件：`src/sync/repository.py`——**分析层与可视化层只允许调用这一层，不允许直接调用 Provider 或 Registry**

```python
def fetch_ohlcv(
    unified_symbol: str,
    start: datetime,
    end: datetime,
    freq: Freq,
) -> pd.DataFrame:
    """
    返回列: [symbol, dt, open, high, low, close, close_adj, volume, freq, source, flag]
    dt列为UTC，index为dt升序排列的RangeIndex（不设为DataFrame index）。
    内部自动判断data_category（依据symbol_mapping中的market字段）并调用对应ProviderChain。
    """
    ...

def fetch_sentiment(indicator_name: str, start: datetime, end: datetime) -> pd.DataFrame:
    """返回列: [indicator_name, dt, value, source]"""
    ...

def to_local_time(df: pd.DataFrame, dt_col: str = "dt", tz: str = "Asia/Shanghai") -> pd.DataFrame:
    """仅供viz层调用，将UTC列转换为指定时区，返回新DataFrame（不修改原df）"""
    ...
```

---

## 8. 分析层接口

文件：`src/analysis/pcr_model.py`

```python
def calc_vif(df: pd.DataFrame, feature_cols: list[str]) -> pd.DataFrame:
    """返回列 [feature, vif]，vif>10通常视为高共线性"""
    ...

def fit_pcr_model(
    df: pd.DataFrame,
    target_col: str,
    feature_cols: list[str],
    vif_threshold: float = 10.0,
) -> "PCRResult":
    """
    先对feature_cols做VIF检验剔除高共线性变量，再做主成分回归。
    返回 PCRResult(risk_factor_scores: pd.Series, coefficients: dict, r_squared: float, dropped_features: list[str])
    """
    ...
```

文件：`src/analysis/acceleration_model.py`

```python
def calc_momentum(price_series: pd.Series, window: int = 5) -> pd.Series:
    """(P_t - P_t-window) / P_t-window"""
    ...

def calc_acceleration(price_series: pd.Series, window: int = 5) -> pd.Series:
    """momentum_t - momentum_t-1"""
    ...

def get_direction_signal(acceleration_series: pd.Series, threshold: float) -> str:
    """返回 "BULLISH" / "BEARISH" / "NEUTRAL" """
    ...
```

文件：`src/analysis/rolling_ccf.py`

```python
def rolling_ccf(
    series_a: pd.Series,
    series_b: pd.Series,
    window: int,
    max_lag: int,
) -> pd.DataFrame:
    """
    返回列 [dt, best_lag, max_corr]，滚动窗口内计算-max_lag到+max_lag的互相关，
    取相关系数绝对值最大处的lag作为best_lag。
    """
    ...
```

---

## 9. 可视化层接口

文件：`src/viz/dashboard.py` 为 Streamlit 入口，无需暴露给其他模块调用（不写函数签名）。

文件：`src/viz/health_panel.py`

```python
def render_health_panel() -> None:
    """调用 providers.failover.get_all_provider_status()，渲染状态列表"""
    ...
```

---

## 10. 异常契约总表

| 异常类型 | 抛出层级 | 调用方处理方式 |
| :--- | :--- | :--- |
| `ProviderError` | Provider内部 | Registry捕获，触发fallback |
| `AllProvidersFailedError` | Registry | 上抛至Repository，Repository记录日志后继续上抛（不静默吞掉） |
| `DataValidationError` | Provider数据校验 | 视为该次请求失败，等同ProviderError处理，触发fallback |
| `ConfigError` | 启动时/Registry初始化 | 直接中断程序启动，不允许运行时静默忽略配置错误 |

所有异常必须携带可读的 `message` 与原始上下文（如 provider名称、symbol、时间范围），便于日志排查。
