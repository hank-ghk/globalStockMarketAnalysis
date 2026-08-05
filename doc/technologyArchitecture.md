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
│   │   └── middleware.py          # 限流装饰器、cache-first装饰器、全局限流协调器
│   ├── sync/                      # 采集与时间对齐层
│   │   ├── __init__.py
│   │   ├── time_utils.py          # pytz UTC对齐工具
│   │   ├── trading_calendar.py    # 交易日对齐工具（跨市场假期差异处理）
│   │   ├── repository.py          # 统一数据读写入口，封装缓存查询
│   │   └── scheduler.py           # 伪实时轮询调度器（阶段4实现）
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── duckdb_store.py        # DuckDB表结构、读写接口（含UPSERT语义）
│   │   └── model_store.py         # 模型系数持久化（PCR等训练产物，阶段3实现）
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
│   └── models/                    # 模型持久化产物（PCR系数等，.gitignore）
├── scripts/
│   ├── backfill.py                # 历史数据回填
│   └── cleanup.py                 # 过期数据清理（TTL策略，阶段2实现）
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
- **全局限流协调（Global Rate Coordinator）**：同一底层源（如 akshare）可能被多个 `data_category` 的 fallback 链共享，各链独立限流会叠加放大请求。设计上以**底层 SDK 名**为粒度建立全局共享的令牌桶（如 `GlobalRateLimiter` 单例，内部 `dict[provider_name -> TokenBucket]`），所有 ProviderChain 的请求统一经过它，确保实际发往同一 SDK 的 QPS 总和不超过其阈值。限流配置仍在 `data_sources.yaml` 的 `rate_limit` 段（key 为 Provider 名），全局协调器负责汇总执行
- 缓存：cache-first，查询时先查 DuckDB，命中且未过期（TTL 见配置）直接返回；未命中才调用 Provider，返回结果后立即写入缓存
- 缓存 key 设计：`{unified_symbol}_{freq}_{date}`，避免不同粒度数据互相覆盖
- **缓存写入采用 UPSERT 语义**：写入已存在的 `(symbol, dt, freq)` 记录时覆盖更新而非报错（见第 4.3 节），保证回填与实时采集可安全重叠

### 3.6 配置热重载设计要点

- 架构承诺"改配置不改代码"（`design.md` 第 2 节），因此配置文件修改后**不允许要求重启应用**
- `Registry` 持有配置文件的 mtime 快照，每次调用 `get_provider_chain()` 时惰性检查 `data_sources.yaml` 是否被修改（超过 60 秒才检查一次，避免每次调用都 stat 文件）
- 检测到变更后重建 `ProviderChain`（新实例），不中断正在进行的请求；重建失败（配置语法错误）时保留旧链并记录日志，不因热重载失败导致服务不可用
- 热重载不重置熔断状态（`CircuitBreaker` 状态保留），避免重载配置后故障 Provider 立即被再次尝试
- 配置变更期间（含新增/删除数据类别）的错误处理与启动时一致：`ConfigError` 记录日志，已加载的类别不受影响

---

## 4. 存储层设计 (DuckDB)

### 4.1 核心表结构

```sql
-- 行情数据表（所有Provider统一写入此表，Schema与统一数据模型一致）
-- 注意：所有列名与 api.md 第1节 pydantic model 字段名完全一致（含 dt），
-- 保证 Provider -> DataFrame -> DuckDB 全程列名零转换。
CREATE TABLE ohlcv (
    symbol VARCHAR NOT NULL,
    dt TIMESTAMP NOT NULL,         -- 强制UTC存储
    open_ DOUBLE,                  -- 对应 OHLCVRecord.open_（避免与内置函数open冲突）
    high DOUBLE,
    low DOUBLE,
    close DOUBLE,
    close_adj DOUBLE,
    volume DOUBLE,
    freq VARCHAR NOT NULL,
    source VARCHAR NOT NULL,       -- 溯源用，不参与计算
    flag VARCHAR,                  -- 停牌/涨跌停等特殊标记
    PRIMARY KEY (symbol, dt, freq)
);

-- 情绪指标表（北向资金、两融余额等非标准OHLCV数据）
CREATE TABLE sentiment_indicators (
    indicator_name VARCHAR NOT NULL,
    dt TIMESTAMP NOT NULL,
    value DOUBLE,
    source VARCHAR NOT NULL,
    PRIMARY KEY (indicator_name, dt)
);

-- Provider健康状态日志（供健康面板与问题排查使用）
CREATE TABLE provider_health_log (
    provider_name VARCHAR NOT NULL,
    checked_at TIMESTAMP NOT NULL,
    status VARCHAR NOT NULL,       -- HEALTHY / UNHEALTHY
    error_message VARCHAR
);

-- 缓存元数据表（cache_first 中间件判定缓存命中/过期用）
-- key 格式: f"{symbol}_{freq.value}_{start.date()}_{end.date()}"
CREATE TABLE cache_meta (
    key VARCHAR PRIMARY KEY,
    cached_at TIMESTAMP NOT NULL   -- 该缓存条目的写入时刻（UTC naive）
);
```

### 4.2 分区与性能约束

- 按 `freq` + 年份做逻辑分区（Parquet 文件命名建议 `ohlcv_{freq}_{year}.parquet`），避免单文件过大
- 分钟级数据仅保留最近 90 天（可配置），超过自动归档或清理，避免本地磁盘无限增长

### 4.3 数据写入与去重策略（UPSERT 语义）

- `ohlcv` 与 `sentiment_indicators` 的主键 `(symbol, dt, freq)` / `(indicator_name, dt)` 约束了同一数据点只能存在一条记录
- **全部写入走 `INSERT OR REPLACE`（UPSERT）**：回填脚本与实时采集覆盖同一时间段时，新数据覆盖旧数据，不允许因主键冲突抛错中断
- 写入前必须去除重复行（同 symbol+dt+freq 取最后一条），保证表内数据在写入阶段即满足主键唯一性
- `backfill.py` 与正常采集重叠写入是**预期内场景**（如先回填了整年数据，之后日采集增量覆盖），不视为错误

### 4.4 数据清理机制（TTL）

- 清理策略：分钟级（`1m`/`5m`）数据保留最近 90 天（可配置 `config/data_sources.yaml` 的 `retention` 段），日线数据默认永久保留
- 清理入口：`scripts/cleanup.py`（独立运行的一次性脚本），通过 `duckdb_store.cleanup_expired(ttl_days)` 执行
- 触发方式：人工运行或由外部 cron 按天调度（`deployment.md` 第 4 节），**不在应用进程内自动触发**，避免干扰实时采集
- 清理只删除过期行，不影响主键约束与健康日志表

### 4.5 模型持久化存储

- 分析层训练产物（如 PCR 回归系数、VIF 阈值、纳入主成分数）需持久化，避免 Dashboard 每次重启都冷启动重训
- 存放位置：`data/models/`（.gitignore），文件名为 `{model_type}_{symbol}_{trained_at}.json`，如 `pcr_cn.sh000001_20260711.json`
- 读写接口统一走 `src/storage/model_store.py`，返回 dict 与 metadata（trained_at、数据范围、参数），序列化格式为 JSON
- 模型版本化：读取时校验 `model_version` 字段，与分析模块代码版本不匹配时记录日志并回退到重新训练（不允许静默使用不兼容模型）

---

## 5. 时间处理规范

- 全局强制使用 `pytz`，任何 `datetime.now()` 裸调用视为 bug
- Provider 层负责把源头时区转换为 UTC 后再写入统一 Schema
- 展示层负责把 UTC 转换为 `Asia/Shanghai`，转换逻辑集中在 `viz/` 层，不允许在 `analysis/` 层出现时区转换代码

### 5.1 交易日对齐（跨市场假期差异）

- 美股、港股、A 股假期不同，同一自然日内可能"美股已收盘、A 股休市"，直接按自然日 join 会产生空值
- `src/sync/trading_calendar.py` 提供 `align_trading_days(df: pd.DataFrame, on_cols: list[str]) -> pd.DataFrame`：以目标市场交易日为基准，对其它市场序列做**前向填充（ffill，仅限指数类序列）**后再对齐；对齐后仍缺失的行直接剔除，不允许保留 NaN 进入回归
- 回归/CCF 模型入口必须使用对齐后的序列；分析函数内部禁止自行处理自然日对齐（对齐逻辑唯一归属 `trading_calendar.py`）
- 假日标注来源：各 Provider 返回的行情自然形成交易日历（无交易日的自然没有数据行），不额外引入第三方交易日历库

---

## 6. 分析层模块设计要点

- `pcr_model.py`：输入多个相关变量的日收益率序列，先做 VIF 检验剔除高共线性变量，再做主成分回归，输出风险因子得分与回归系数
- `acceleration_model.py`：输入分钟级价格序列，滚动计算 Momentum 与其一阶差分（Acceleration），输出方向信号（看多/看空/中性）及信号强度
- `rolling_ccf.py`：输入两个时间序列，滚动窗口内计算互相关函数，输出动态 Lead-Lag 阶数序列，用于识别传导速度漂移

### 6.1 数据质量验证（分析层入口强制校验）

- 每个分析函数入口必须校验输入数据充足性，不足时抛出 `InsufficientDataError`（携带期望行数、实际行数、数据范围），**不允许**用不足数据产出统计上无意义的"结果"
- 各模型的最小数据量要求（可配置参数 `min_rows`，默认值如下）：
  - `fit_pcr_model`：≥ 60 个对齐后交易日（约一个季度）
  - `calc_vif`：≥ 30 行
  - `rolling_ccf`：≥ `window + 2*max_lag` 行
  - `calc_acceleration`：≥ `window + 5` 行
- 缺失值处理：分析层收到含 NaN 的数据视为上游缺陷，先剔除再计算；剔除后仍不满足 `min_rows` 则抛 `InsufficientDataError`
- `flag` 字段过滤责任：`SUSPENDED`（停牌）行在进入分析前剔除（由 `repository.fetch_ohlcv(exclude_suspended=True)` 默认执行）；`LIMIT_UP`/`LIMIT_DOWN` 行保留（价格数据仍然有效，极端涨跌本身是信号的一部分）
- 收益率计算一律使用 `close_adj`（复权收盘价），不允许用 `close` 计算收益率（见 `glossary.md`）

---

## 7. 可视化层设计要点

- `dashboard.py` 为唯一入口，负责编排页面布局，不写业务逻辑，只调用 `analysis/` 暴露的函数
- `relay_chain.py`：渲染"美股→恒指/北向→A股"传导链状态组件
- `health_panel.py`：渲染各 Provider 当前状态（🟢/🟡/🔴），数据来源于 `provider_health_log` 表

### 7.1 优雅降级（部分数据缺失时的展示策略）

- 当某类数据因单点风险（无备源）不可用时，Dashboard **不整体报错**，而是展示剩余可用部分的完整分析，并在缺失区域显示警告横幅（橙色）：`"⚠️ [数据类别名] 数据不可用：主源与备源均失败，原因：..."`
- 数据可用性状态从 `repository.fetch_ohlcv` / `fetch_sentiment` 的返回值中显式获取（每类数据返回 `(df, status)`，`status` 取值 `OK` / `DEGRADED` / `MISSING`），`MISSING` 对应 `AllProvidersFailedError` 被捕获后的状态
- 传导链组件中缺失环节渲染为灰色虚线节点（🟡/🔴 图标），不阻断其它环节展示
- 分析结果与数据可用性必须同时渲染：用户能看出"哪个结论基于哪份数据"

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
class InsufficientDataError(MarketPulseError): ...    # 分析输入数据不足min_rows
```

具体异常抛出时机与调用方处理方式见 `api.md`。

---

## 10. 伪实时调度与编排（Sync 层）

- 伪实时（30-60 秒轮询）由 `src/sync/scheduler.py` 提供，**运行在 Dashboard 进程内的后台线程**（本项目为单用户本地部署，无独立采集进程；独立进程采集列为未来扩展项，不在此阶段实现）
- 接口：`start_polling(interval_seconds: int = 60)` / `stop_polling()`，轮询间隔从 `data_sources.yaml` 读取，支持热重载
- 每个轮询周期执行：对 `data_sources.yaml` 中配置的轮询标的列表调用 `fetch_realtime_snapshot` → 写入 DuckDB（UPSERT）→ 更新内存中供 Dashboard 读取的最新快照
- 失败处理：单次轮询中单个标的失败不中断本轮其余标的；连续失败不堆积（失败即跳过，下一轮继续尝试），避免请求风暴
- Dashboard 通过 `get_latest_snapshot(symbol)` 读取最近一次成功轮询的结果，展示数据时间戳以表明新鲜度
- 轮询线程异常必须在日志中可见，不允许静默退出

---

## 11. 结构化日志

- 统一使用标准库 `logging`，logger 命名规则 `src.<module>`（如 `src.providers.akshare_provider`），禁止自行 print
- 所有业务日志必须携带结构化字段（`extra` dict）：`provider` / `symbol` / `freq` / `data_category` / `duration_ms` / `row_count`，便于按字段过滤排查
- 关键事件必须记录：Provider 请求成功/失败（含耗时与行数）、熔断状态变更、fallback 切换、配置热重载、缓存命中率（每 100 次请求汇总一次）
- 敏感信息脱敏：请求头/URL 中的凭证字段（token、api-key 等）记录前必须掩码，见 `security.md` 第 3 节
- 输出格式：默认文本格式；设置环境变量 `JSON_LOG_FORMAT=true` 时输出单行 JSON（供 ELK/Loki 等采集），每个日志事件一行
- `provider_health_log` 表是**事件快照**（供健康面板展示），结构化日志是**全量流水**（供问题排查），二者互补，不互相替代
