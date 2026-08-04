# Changelog (版本更新日志)

All notable changes to this project will be documented in this file. 该文档记录项目的开发进度、功能变更及 Bug 修复历史。

---

## [Unreleased] - 2026-07-11（进行中）

### ✅ Completed Tasks（已完成任务）

**Task 0.1: Initialize Project Structure (初始化项目结构)** — *Completed*
- ✓ Created directory structure per `technologyArchitecture.md` Section 2:
  ```
  config/          # data_sources.yaml, symbol_mapping.yaml
  src/providers/   # Data source abstraction layer
  src/sync/        # Collection & time alignment layer  
  src/storage/     # DuckDB storage
  src/analysis/    # PCR/Acceleration/Rolling CCF models
  src/viz/         # Streamlit dashboard
  tests/*/         # Unit test directories + fixtures/
  data/            # Cache storage (gitignored)
  scripts/         # One-time utility scripts
  ```
- ✓ Created all `__init__.py` files for Python packages
- ✓ Created `requirements.txt` with dependencies per `technologyArchitecture.md` Section 8:
  - Core: pandas, numpy, scipy, statsmodels, pydantic>=2.0
  - Storage: duckdb>=0.9
  - Data Sources: akshare, yfinance (tushare reserved for Phase 5)  
  - Visualization: streamlit>=1.30
  - Testing: pytest-cov, responses (for mocking HTTP in provider tests)
- ✓ Created `config/data_sources.yaml` with ProviderChain/Retry/RateLimit/Cache config
- ✓ Created `config/symbol_mapping.yaml` with initial symbol mappings:
  - A 股：上证综指，创业板指，沪深 300
  - 港股：恒生指数（含 yfinance + akshare 备源）  
  - 美股：SPY(标普), QQQ(纳指)
  - 外汇：USD/CNH

**Task 0.2: Define Global Exception Types **(定义全局异常类型)— *Completed*  
- ✓ Created `src/exceptions.py` with exception hierarchy:
  - `MarketPulseError`(Base) → ProviderError, AllProvidersFailedError, DataValidationError, ConfigError, CacheError
  - Each carries `message: str` and `context: dict` fields
- ✓ Unit tests in `tests/test_exceptions.py`

**Task 0.3: Unified Schema **(统一数据模型)— *Completed*  
- Created Pydantic models in `src/providers/base.py`:
  - `Freq` enum (`DAILY="1d"`, `MINUTE_1="1m"`). 
  - `OHLCVRecord` model (symbol, dt UTC required， OHLC+v olume , freq , source, flag)  
- ✓ Field validators enforc e U TC timezone requirement(`dt.tzinfo is not None`)
- [`tests/providers/test_base.py`](file:///Volumes/T7 Shield/git/globalStc kMarketAnalysis/tests/providers/te st_bas.epy):Naive datetime raises ValueError

**Task 1.2: Symbol Mapping Mechanism **(符号映射机制) — *Completed*
- ✓ Created `src/sync/symbol_mapping.py` with centralized symbol translation layer:
  - `load_symbol_mapping()`: Lazy-loading YAML config into in-memory cache (`_SYMBOL_MAPPING_CACHE`)
  - `_validate_symbol_mapping_schema(mapping)` : Runtime schema validation per Section "Symbol Mapping Schema"；raises ConfigError on missing keys/invalid values/type mismatches, with detailed error context (expected vs actual)
  - `resolve_symbol(symbol: str, provider_type="akshare") -> tuple`: Provider-aware code translator supporting unified notation `CN.SH000001` and direct codes; returns `(translated_code: str | None, market_category: Market)` or raises ValueError for unknown symbols with available categories listing
  
- ✓ YAML config schema validation enforces:
  - Every entry must contain either "code" OR unifier symbol format (A_STOCK/HK/US/FX)
  - At least one provider-specific code field required (`akshare` key, `yfinance_code`, or legacy mapping like `_hs300_sh_key`)  
- ✓ Provider normalization logic: If configured codes missing per target，return None for caller chain fallback

- [`tests/providers/test_symbol_mapping.py`](file:///Volumes/T7Shield/git/globalStockMarketAnalysis/tests/providers/test_symbol_mapping.py): 6 tests verify schema validation exceptions + resolution success/failure

**Task 1.1: DataProvider Abstract Base Class **(数据提供者抽象基类) — *Completed*  
- ✓ Created `DataProvider(ABC)` in `src/providers/base.py` with four abstract methods:
  - `get_ohlcv(symbol, start, end, freq) -> List[OHLCVRecord]`: Fetch historical OHLCV data
  - `get_sentiment(indicator_name, start, end) -> List[SentimentRecord]`: Fetch sentiment indicators (optional, raises NotImplementedError if unsupported)  
  - `get_realtime_snapshot(symbols) -> List[OHLCVRecord]`: Get real-time snapshot for pseudo-real-time polling
  - `is_healthy() -> bool`: Lightweight health check (<5s timeout)
- ✓ Class attributes: `name` (provider identifier), `priority` (lower = higher priority for failover)
- ✓ ABC enforcement verified: Direct instantiation raises `TypeError`  
- ✓ Full test coverage in [`tests/providers/test_base.py`](file:///Volumes/T7Shield/git/globalStockMarketAnalysis/tests/providers/test_base.py): 4 tests passed

### 🔧 Design Review Fixes（设计审查优化 — 2026-08-04）

对 `doc/` 全部文档做设计审查后的修订，涉及 22 项优化点：

**文档纠错**
- ✅ `design.md`：修复 `technologyArtitecthre.md` → `technologyArchitecture.md`、`devlopePlan.mk` → `developPlan.md` 共 3 处拼写错误；修正分析模型文档节号引用（第 3 节 → 第 6 节）
- ✅ `README.md`：文档索引表补充 `CHANGELOG.md` / `security.md` / `deployment.md`；文档权威等级明确为 api.md > technologyArchitecture.md > design.md 的裁决顺序；开发进度更新（阶段0打勾，阶段1标注部分完成）
- ✅ `deployment.md`：重写损坏的 Dockerfile / Docker Compose / CI YAML 格式（命令拼接错误、缩进混乱），补充 cleanup 定时任务

**数据模型统一**
- ✅ 统一字段命名：DuckDB 表结构 `datetime` → `dt`（与 pydantic model 一致）；`open` → `open_`（api.md 同步代码实际字段名，避免与内置函数冲突）
- ✅ `src/providers/base.py`：`Freq` 枚举补全 `MINUTE_5="5m"` 与 `TICK="tick"`（与 api.md 4 值定义一致，为预留粒度）

**架构设计补全**（technologyArchitecture.md / api.md / glossary.md）
- ✅ 数据质量验证层：分析入口 `min_rows` 校验 + 新增 `InsufficientDataError` 异常（src/exceptions.py + 测试）
- ✅ `flag` 过滤责任明确：`SUSPENDED` 由 Repository 剔除（`exclude_suspended=True` 默认），涨跌停行保留
- ✅ 优雅降级：Repository 返回 `(df, DataStatus)`（OK/DEGRADED/MISSING），Dashboard 显示缺失警告而非整体报错
- ✅ 模型持久化：`data/models/` + `model_store.py`（save/load + model_version 校验）
- ✅ 配置热重载：Registry 基于 mtime 惰性检查，重建失败保留旧配置
- ✅ 调度/编排层：`src/sync/scheduler.py` 后台线程轮询（30-60 秒可配置）
- ✅ 交易日对齐：`src/sync/trading_calendar.py`（跨市场假期差异 ffill 对齐）
- ✅ 全局限流协调：`GlobalRateLimiter` 以底层 SDK 名为粒度共享令牌桶
- ✅ 数据写入 UPSERT 语义 + 数据清理 TTL（`scripts/cleanup.py`）
- ✅ 结构化日志：logger 命名规范、结构化字段、JSON 输出开关
- ✅ 方向信号改 `DirectionSignal` 枚举（非裸字符串）；`best_lag` 符号约定明确（正值 = series_a 领先）
- ✅ `source` 字段防护：AGENTS.md 新增禁止事项 + 提交前自检清单（grep 命令）

**测试策略补全**（test-plan.md）
- ✅ 新增第 8 节：性能与负载测试（轮询延迟、缓存命中快速路径、并发间隔）
- ✅ 新增第 9 节：数据漂移与数据源变更检测（fixture 稳定性、数值域、日期倒退）

### 📝 Documentation Complete（文档体系完成）
- ✅ `design.md` — Project positioning & goals  
- ✅ `api.md` — Precise function signatures, data models, exception contracts  
- ✅ `technologyArchitecture.md` — System architecture layers & directory structure  
- ✅ `developPlan.md` — Phase/task breakdown with acceptance criteria  
- ✅ `glossary.md` — Unified terminology definitions  
- ✅ `test-plan.md` — Mock/Fixture/Coverage/AI self-verify specifications
- ✅ `AGENTS.md` — AI coding agent behavior rules & forbidden practices  
- ✅ `.env.example + security.md` — API Key management, sensitive info protection  
- ✅ `deployment.md` — Docker/local development/CI pipeline guide  

---

## [Planned Phases] 

以下阶段将在后续开发中逐步完成：

### Phase 0: Project Scaffolding
- [x] **Task 0.1**: Init project structure with __init__.py files  
- [x] **Task 0.2**: Define global exception types (`src/exceptions.py`)
- [x] **Task 0.3**: Unified Schema (Freq/OHLCVRecord/SentimentRecord pydantic models)  

--- 

### Phase 1: Data Source Abstraction Layer（核心可插拔架构验证）
- [x] Task 1.1: `DataProvider` ABC base class  
- [x] Task 1.2: Symbol mapping mechanism (`resolve_symbol()`)  
- [ ] Task 1.3: AkShareProvider implementation with mock tests  
- [ ] Task 1.4: YFinanceProvider implementation  
- [ ] Task 1.5: Rate limiter & cache middleware  
- [ ] Task 1.6: CircuitBreaker & health check  
- [ ] Task 1.7: Registry/ProviderChain w/failover integration tests  

--- 

### Phase 2: Sync Layer + Storage
- [ ] Task 2.1: Time alignment utilities (UTC)  
- [ ] Task 2.2: Repository layer implementation  

---

### Phase 3: MVP — PCR/VIF Regression
- [ ] Task 3.1: Historical data backfill script  
- [ ] Task 3.2: VIF test (`calc_vif()`)  
- [ ] Task 3.3: PCR regression model (`fit_pcr_model()`)

--- 

### Phase 4: Pseudo Real-time & Sentiment Analysis
- [ ] Task 4.1: Acceleration model implementation  
- [ ] Task 4.2: Minute-level polling mechanism  
- [ ] Task 4.3: Streamlit Dashboard basic version  
- [ ] Task 4.4: Data source health panel  

---

### Phase 5: Deep Analysis (Rolling CCF)
- [ ] Task 5.1: Rolling CCF implementation  
- [ ] Task 5.2: Sector resonance visualization  
- [ ] Task 5.3: TushareProvider fallback integration


---

## Release Notes Template（未来发布说明模板）  

**When reaching a releasable milestone, use this format:**

### Version X.Y.Z — YYYY-MM-DD
  
**Features**:
- New feature A with full test coverage
  
**Bug Fixes**:  
- Fixed issue B in module C
  
**Breaking Changes**: 
- API change description


---

> **Note**: 本项目采用纯 AI 开发模式，所有代码提交应由 AI agent 依据 `developPlan.md` 按任务顺序完成。每次 Task 完成后在此文档对应阶段打勾。