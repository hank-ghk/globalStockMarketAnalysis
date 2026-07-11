# Global Market Relay Pulse - 技术架构文档

> 文档定位：定义系统分层、目录结构、模块职责边界。本文档是 AI 编码 agent 实现代码时的**结构性依据**——目录怎么分、模块放哪、依赖方向如何，都以此为准，不得自行调整分层。具体函数签名见 `api.md`。

---

## 1. 总体分层架构

```
┌─────────────────────────────────────────────┐
│  可视化层 (Presentation Layer)                │
│  Streamlit Dashboard / 数据源健康面板          │
└───────────────────┬───────────────────────────┘
                     │ 只调用分析层暴露的函数，不直接碰数据源
┌───────────────────▼───────────────────────────┐
│  传导分析层 (Analysis Layer)                   │
│  PCR/VIF 回归 / 加速度模型 / Rolling CCF        │
└───────────────────┬───────────────────────────┘
                     │ 只通过 Repository 读取统一 Schema 数据
┌───────────────────▼───────────────────────────┐
│  数据采集与时间对齐层 (Sync Layer)              │
│  UTC 对齐 / Repository（缓存读写编排）           │
└───────────────────┬───────────────────────────┘
                     │ 只通过 DataProvider 接口访问，不感知具体源
┌───────────────────▼───────────────────────────┐
│  数据源抽象层 (Provider Abstraction Layer)      │
│  DataProvider 接口 / Registry / Factory        │
│  Failover / RateLimiter / Cache Middleware     │
└───────────────────┬───────────────────────────┘
                     │
        ┌────────────┼────────────┬─────────────┐
        ▼            ▼            ▼             ▼
   AkShareProvider YFinanceProvider TushareProvider  未来:付费源Provider
```

**依赖方向铁律**：上层可以依赖下层，下层严禁 import 上层任何模块。可视化层不得出现 `import akshare`，分析层不得出现 `import streamlit`。违反此规则视为架构缺陷，AI agent 实现时必须自检。

---

## 2. 项目目录结构（AI agent 必须按此结构创建文件）

```
market-relay-pulse/
├── config/
│   ├── data_sources.yaml          # 数据源优先级、fallback链、限流配置
│   └── symbol_mapping.yaml        # 统一代码 <-> 各源代码映射表
├── src/
│   ├── providers/                 # 数据源抽象层
│   │   ├── __init__.py
│   │   ├── base.py                # DataProvider 抽象基类、统一Schema定义
│   │   ├── akshare_provider.py
│   │   ├── yfinance_provider.py
│   │   ├── tushare_provider.py    # 第三阶段实现，先占位
│   │   ├── registry.py            # Provider工厂 + 配置装配
│   │   ├── failover.py            # 熔断器、健康检查
│   │   └── middleware.py          # 限流装饰器、cache-first装饰器
│   ├── sync/                      # 采集与时间对齐层
│   │   ├── __init__.py
│   │   ├── time_utils.py          # pytz UTC对齐工具
│   │   └── repository.py          # 统一数据读写入口，封装缓存查询
│   ├── storage/
│   │   ├── __init__.py
│   │   └── duckdb_store.py        # DuckDB表结构、读写接口
│   ├── analysis/                  # 传导分析层
│   │   ├── __init__.py
│   │   ├── pcr_model.py           # PCR/VIF 回归
│   │   ├── acceleration_model.py  # 价格加速度模型
│   │   └── rolling_ccf.py         # 滚动互相关
│   ├── viz/                       # 可视化层
│   │   ├── __init__.py
│   │   ├── dashboard.py           # Streamlit 主入口
│   │   ├── relay_chain.py         # 情绪传导链组件
│   │   └── health_panel.py        # 数据源健康面板组件
│   └── exceptions.py              # 全局自定义异常类型
├── tests/
│   ├── providers/
│   ├── sync/
│   ├── analysis/
│   └── fixtures/                  # mock数据，用于离线测试（不依赖真实网络请求）
├── data/                          # DuckDB文件、Parquet缓存存放目录（.gitignore）
├── requirements.txt
└── README.md
```

---

## 3. 数据源抽象层详细设计

### 3.1 统一数据模型 (Unified Schema)

所有 Provider 输出必须符合以下 Schema（字段级定义见 `api.md` 第 1 节），核心约束：

- `datetime` 字段必须是 UTC，**不允许**任何 Provider 返回本地时区字符串
- 涨跌停/停牌等特殊情况需在 `flag` 字段标注，不能直接置空或跳过（否则回归模型会因缺数据产生错误的相关性）
- 复权方式必须体现在字段名（`close` = 不复权，`close_adj` = 后复权），不允许混用

### 3.2 Provider 接口与实现清单

| 数据类型 | 主源 | 备源 | 说明 |
| :--- | :--- | :--- | :--- |
| A股指数/个股日线 | AkShare | Tushare | Tushare 需 token，第三阶段接入 |
| A股分钟线（夜盘） | AkShare | 无 | 单点风险，健康面板需标注 |
| 北向资金 | AkShare | 无 | 单点风险，健康面板需标注 |
| 两融余额 | AkShare | 无 | 单点风险 |
| 海外指数（标普/纳指/日经等） | yfinance | 无（预留付费源扩展点） | |
| 恒生指数 | yfinance | AkShare | 互为备源 |
| 离岸人民币 USD/CNH | yfinance | AkShare | 互为备源 |

### 3.3 Registry / Factory 设计要点

- 启动时读取 `config/data_sources.yaml`，为每类数据装配 `primary` + `fallback` Provider 实例链
- 对外暴露唯一入口：`get_provider(data_category: str) -> ProviderChain`，业务代码不直接实例化任何具体 Provider 类
- `ProviderChain` 内部按优先级依次尝试，全部失败才抛出异常（不能静默返回空数据）

### 3.4 故障转移 (Failover) 设计要点

- 熔断规则：同一 Provider 连续失败 3 次（可配置），标记为 `UNHEALTHY`，60 秒内不再尝试，直接跳到 fallback
- 恢复检测：`UNHEALTHY` 状态的 Provider 每 60 秒做一次轻量健康检查（如请求一个已知稳定的小接口），成功则恢复为 `HEALTHY`
- 状态需持久化在内存中的全局注册表，供健康面板查询，不需要落库

### 3.5 限流与缓存中间件设计要点

- 限流：装饰器实现，按 Provider 配置的 QPS 阈值排队/等待，超时抛出可捕获异常，不允许无限重试导致请求风暴
- 缓存：cache-first，查询时先查 DuckDB，命中且未过期（TTL 见配置）直接返回；未命中才调用 Provider，返回结果后立即写入缓存
- 缓存 key 设计：`{unified_symbol}_{freq}_{date}`，避免不同粒度数据互相覆盖

---

## 4. 存储层设计 (DuckDB)

### 4.1 核心表结构

```sql
-- 行情数据表（所有Provider统一写入此表，Schema与统一数据模型一致）
CREATE TABLE ohlcv (
    symbol VARCHAR NOT NULL,
    datetime TIMESTAMP NOT NULL,   -- 强制UTC存储
    open DOUBLE,
    high DOUBLE,
    low DOUBLE,
    close DOUBLE,
    close_adj DOUBLE,
    volume DOUBLE,
    freq VARCHAR NOT NULL,
    source VARCHAR NOT NULL,       -- 溯源用，不参与计算
    flag VARCHAR,                  -- 停牌/涨跌停等特殊标记
    PRIMARY KEY (symbol, datetime, freq)
);

-- 情绪指标表（北向资金、两融余额等非标准OHLCV数据）
CREATE TABLE sentiment_indicators (
    indicator_name VARCHAR NOT NULL,
    datetime TIMESTAMP NOT NULL,
    value DOUBLE,
    source VARCHAR NOT NULL,
    PRIMARY KEY (indicator_name, datetime)
);

-- Provider健康状态日志（供健康面板与问题排查使用）
CREATE TABLE provider_health_log (
    provider_name VARCHAR NOT NULL,
    checked_at TIMESTAMP NOT NULL,
    status VARCHAR NOT NULL,       -- HEALTHY / UNHEALTHY
    error_message VARCHAR
);
```

### 4.2 分区与性能约束

- 按 `freq` + 年份做逻辑分区（Parquet 文件命名建议 `ohlcv_{freq}_{year}.parquet`），避免单文件过大
- 分钟级数据仅保留最近 90 天（可配置），超过自动归档或清理，避免本地磁盘无限增长

---

## 5. 时间处理规范

- 全局强制使用 `pytz`，任何 `datetime.now()` 裸调用视为 bug
- Provider 层负责把源头时区转换为 UTC 后再写入统一 Schema
- 展示层负责把 UTC 转换为 `Asia/Shanghai`，转换逻辑集中在 `viz/` 层，不允许在 `analysis/` 层出现时区转换代码

---

## 6. 分析层模块设计要点

- `pcr_model.py`：输入多个相关变量的日收益率序列，先做 VIF 检验剔除高共线性变量，再做主成分回归，输出风险因子得分与回归系数
- `acceleration_model.py`：输入分钟级价格序列，滚动计算 Momentum 与其一阶差分（Acceleration），输出方向信号（看多/看空/中性）及信号强度
- `rolling_ccf.py`：输入两个时间序列，滚动窗口内计算互相关函数，输出动态 Lead-Lag 阶数序列，用于识别传导速度漂移

---

## 7. 可视化层设计要点

- `dashboard.py` 为唯一入口，负责编排页面布局，不写业务逻辑，只调用 `analysis/` 暴露的函数
- `relay_chain.py`：渲染"美股→恒指/北向→A股"传导链状态组件
- `health_panel.py`：渲染各 Provider 当前状态（🟢/🟡/🔴），数据来源于 `provider_health_log` 表

---

## 8. 技术栈与版本约束

| 类别 | 库 | 建议版本约束 | 说明 |
| :--- | :--- | :--- | :--- |
| 语言 | Python | >=3.10 | 使用 `abc`/`typing.Protocol` 需较新版本支持 |
| 数据校验 | pydantic | >=2.0 | 统一Schema用pydantic model定义并校验 |
| 重试 | tenacity | >=8.0 | Provider请求失败重试 |
| 数据分析 | pandas, numpy, scipy, statsmodels | 最新稳定版 | PCR/VIF依赖statsmodels |
| 存储 | duckdb | >=0.9 | |
| 时区 | pytz | 最新 | |
| 数据源 | akshare, yfinance | 最新 | tushare第三阶段再加入依赖 |
| 可视化 | streamlit | >=1.30 | |
| 配置 | pyyaml | 最新 | |
| 测试 | pytest | 最新 | 所有Provider需支持mock测试，不依赖真实网络 |

---

## 9. 异常处理规范（贯穿所有层）

统一在 `src/exceptions.py` 定义异常层级，禁止裸用 `except Exception: pass`：

```python
class MarketPulseError(Exception): ...
class ProviderError(MarketPulseError): ...          # 单个Provider请求失败
class AllProvidersFailedError(MarketPulseError): ... # 主源+全部备源均失败
class DataValidationError(MarketPulseError): ...      # Schema校验失败/异常跳变
class ConfigError(MarketPulseError): ...              # 配置文件缺失/格式错误
```

具体异常抛出时机与调用方处理方式见 `api.md`。
