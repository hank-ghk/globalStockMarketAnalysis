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
    open_: float | None = None  # 开盘价（命名为open_避免与内置函数open冲突）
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
    market: "A 股"          # market 枚举取值：A 股 / 港股 / 美股 / 外汇（与 config/symbol_mapping.yaml 一致）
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
class GlobalRateLimiter:
    """全局限流协调器（单例）。以底层 SDK 名为粒度共享令牌桶，
    确保多个 data_category 共用同一 Provider 时请求总量不超过其 QPS 阈值。"""

    def acquire(self, provider_name: str, timeout_seconds: float = 5.0) -> bool:
        """
        尝试获取令牌；超时返回 False（调用方抛 ProviderError 或跳过本轮请求）。
        不允许无限等待导致请求风暴。
        """

    def release(self, provider_name: str) -> None:
        """归还令牌（令牌桶实现无需显式释放时保留为兼容占位）"""


def rate_limited(provider_name: str):
    """
    装饰器，按 data_sources.yaml 中 rate_limit 配置节流。
    内部必须经过 GlobalRateLimiter（全局共享），而非 Provider 实例私有限流。
    超时抛 ProviderError（context 含 provider_name 与 qps 配置）。
    """
    ...

def cache_first(freq: Freq):
    """
    装饰器，作用于 get_ohlcv 类方法。
    查询DuckDB缓存 -> 命中且未过期直接返回 -> 未命中调用被装饰函数并写入缓存（UPSERT语义）。
    缓存key格式: f"{symbol}_{freq.value}_{start.date()}_{end.date()}"
    """
    ...
```

---

## 7. Repository（Sync层对外统一入口）

文件：`src/sync/repository.py`——**分析层与可视化层只允许调用这一层，不允许直接调用 Provider 或 Registry**

```python
class DataStatus(str, Enum):
    OK = "OK"                # 数据完整获取（主源成功）
    DEGRADED = "DEGRADED"    # 主源失败，经 fallback 获取成功
    MISSING = "MISSING"      # 主源+全部备源失败，返回空df

def fetch_ohlcv(
    unified_symbol: str,
    start: datetime,
    end: datetime,
    freq: Freq,
    exclude_suspended: bool = True,
) -> tuple[pd.DataFrame, DataStatus]:
    """
    返回 (df, status)：
        df 列: [symbol, dt, open_, high, low, close, close_adj, volume, freq, source, flag]
        dt列为UTC，index为dt升序排列的RangeIndex（不设为DataFrame index）。
    内部自动判断data_category（依据symbol_mapping中的market字段，映射表如下）并调用对应ProviderChain。
    exclude_suspended=True 时剔除 flag == "SUSPENDED" 的行（默认行为）；
    LIMIT_UP/LIMIT_DOWN 行保留（价格数据有效，极端涨跌本身是信号）。
    status 供 viz 层优雅降级展示：MISSING 时 df 为空 DataFrame（列名保持完整）。
    缓存命中时（cache_first，见第 6 节）直接返回缓存 DataFrame，status 视为 OK。
    异常:
        ConfigError: symbol 映射缺失等配置问题（与数据源故障区分，直接上抛）
    """
    ...

def fetch_sentiment(indicator_name: str, start: datetime, end: datetime) -> tuple[pd.DataFrame, DataStatus]:
    """返回 (df, status)；df 列: [indicator_name, dt, value, source]
    目前支持的 indicator_name: northbound_funds（映射到 data_category=northbound_funds）。"""
    ...

def to_local_time(df: pd.DataFrame, dt_col: str = "dt", tz: str = "Asia/Shanghai") -> pd.DataFrame:
    """仅供viz层调用，将UTC列转换为指定时区，返回新DataFrame（不修改原df）"""
    ...
```

**market → data_category 映射**（`fetch_ohlcv` 内部使用，与 `config/data_sources.yaml` 的 key 一致）：

| market（symbol_mapping.yaml） | data_category |
| :--- | :--- |
| `A 股` | `a_stock` |
| `港股` | `hang_seng` |
| `美股` | `overseas_index` |
| `外汇` | `fx` |

**DEGRADED 判定**：`ProviderChain` 每次成功调用后更新 `last_success_provider` 属性；Repository 依据「`last_success_provider != providers[0].name`（即主源）」判定为 `DEGRADED`，否则 `OK`。

文件：`src/sync/trading_calendar.py`（跨市场交易日对齐）

```python
def align_trading_days(
    df: pd.DataFrame,
    on_col: str = "dt",
    target_market: str = "A 股",
    ffilled_cols: list[str] | None = None,
) -> pd.DataFrame:
    """
    以 target_market 的交易日为基准对齐多市场序列。

    输入约定（长表格式，与 fetch_ohlcv 输出一致）：
        - df 必须含 `symbol` 列与 `dt`（on_col）列
        - 每个 symbol 的市场归属从 config/symbol_mapping.yaml 的 market 字段推导
        - 目标市场交易日 = 属于 target_market 的所有 symbol 的 dt 去重集合

    算法：
        1. 按目标市场交易日对每个 symbol 的序列 reindex（缺失补 NaN）
        2. 对 ffilled_cols（默认全部数值列）做前向填充（仅限指数类序列）
        3. 填充后仍缺失的行剔除（未在 ffilled_cols 中的数值列缺失同样导致整行剔除）

    返回按 dt 升序的对齐后长表（仅含目标交易日行）；行数不足时由分析层入口抛 InsufficientDataError。
    target_market 取值必须与 symbol_mapping.yaml 的 market 字段一致：A 股 / 港股 / 美股 / 外汇。
    异常:
        ConfigError: df 缺 symbol 列 / target_market 不在 market 枚举中 / 输入无目标市场 symbol
    """
    ...
```

文件：`src/sync/scheduler.py`（伪实时轮询调度器，阶段4实现）

```python
def start_polling(interval_seconds: int = 60) -> None:
    """启动后台轮询线程。interval 从 data_sources.yaml 读取，热重载后自动应用新间隔。
    重复调用（已在运行）为幂等 no-op。"""
    ...

def stop_polling() -> None:
    """停止轮询线程；未启动时 no-op。"""

def get_latest_snapshot(symbol: str) -> pd.DataFrame | None:
    """返回最近一次成功轮询的快照（单行df）；从未成功轮询过该symbol时返回None。"""
    ...
```

---

## 8. 分析层接口

文件：`src/analysis/pcr_model.py`

```python
class PCRResult:
    """fit_pcr_model 返回值。risk_factor_scores 为全局风险因子得分序列（按dt）。"""
    risk_factor_scores: pd.Series
    coefficients: dict          # {feature: coeff}
    r_squared: float
    dropped_features: list[str] # 被VIF剔除的高共线性变量
    trained_at: datetime        # 训练时间（UTC），供模型持久化 metadata 使用

def calc_vif(df: pd.DataFrame, feature_cols: list[str], min_rows: int = 30) -> pd.DataFrame:
    """返回列 [feature, vif]，vif>10通常视为高共线性。
    行数 < min_rows 时抛 InsufficientDataError（见第10节异常契约）。"""
    ...

def fit_pcr_model(
    df: pd.DataFrame,
    target_col: str,
    feature_cols: list[str],
    vif_threshold: float = 10.0,
    min_rows: int = 60,
) -> PCRResult:
    """
    先对feature_cols做VIF检验剔除高共线性变量，再做主成分回归。
    输入 df 必须已通过 trading_calendar.align_trading_days 对齐（不允许含NaN）。
    行数 < min_rows 或剔除后无剩余变量时抛 InsufficientDataError（不静默返回错误结果）。
    收益率计算使用 close_adj 列（调用方负责构造），不允许用 close。
    """
    ...
```

文件：`src/analysis/acceleration_model.py`

```python
class DirectionSignal(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"

def calc_momentum(price_series: pd.Series, window: int = 5) -> pd.Series:
    """(P_t - P_t-window) / P_t-window；输入行数 < window + 2 时抛 InsufficientDataError"""
    ...

def calc_acceleration(price_series: pd.Series, window: int = 5) -> pd.Series:
    """momentum_t - momentum_t-1；输入行数 < window + 5 时抛 InsufficientDataError"""
    ...

def get_direction_signal(
    acceleration_series: pd.Series,
    threshold: float,
    min_rows: int = 5,
) -> DirectionSignal:
    """返回 DirectionSignal 枚举（BULLISH / BEARISH / NEUTRAL），禁止返回裸字符串。
    判定规则（取最近 min_rows 个非空值）：均值 > +threshold -> BULLISH；
    均值 < -threshold -> BEARISH；否则 NEUTRAL。
    非空值数量 < min_rows 时抛 InsufficientDataError。"""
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
    best_lag 符号约定（实现与调用方必须遵守）：**正值为 series_a 领先 series_b**（best_lag = +k
    表示 series_a 在 k 期前的变化与 series_b 当前值相关，即 a 是领先指标），负值反之。
    行数 < window + 2*max_lag 时抛 InsufficientDataError。
    """
    ...
```

文件：`src/storage/model_store.py`（模型持久化，阶段3实现）

```python
def save_model(model_type: str, symbol: str, payload: dict, metadata: dict) -> str:
    """
    写入 data/models/{model_type}_{symbol}_{trained_at:%Y%m%d}.json。
    payload 为模型产物（如PCRResult的系数），metadata 必须含 trained_at / model_version / data_range。
    返回写入的文件路径。异常: CacheError（磁盘写入失败）
    """

def load_model(model_type: str, symbol: str, model_version: str) -> dict | None:
    """
    读取该 symbol 最新的 {model_type} 模型；model_version 不匹配时记录日志并返回 None
    （调用方回退到重新训练）。无模型文件时返回 None，不抛异常。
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
| `AllProvidersFailedError` | Registry | Repository捕获，返回 `(空df, DataStatus.MISSING)`；不再上抛给调用方（优雅降级，见 technologyArchitecture.md 第7.1节）。Repository记录日志 |
| `DataValidationError` | Provider数据校验 | 视为该次请求失败，等同ProviderError处理，触发fallback |
| `ConfigError` | 启动时/Registry初始化 | 直接中断程序启动，不允许运行时静默忽略配置错误；热重载失败时保留旧配置并记录日志（不中断运行） |
| `InsufficientDataError` | 分析层入口 | 上抛至调用方（Dashboard显示"数据不足，无法计算"提示），不返回无意义的数值结果 |

所有异常必须携带可读的 `message` 与原始上下文（如 provider名称、symbol、时间范围），便于日志排查。
