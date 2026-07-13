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

- [`tests/providers/test_symbol_mapping.py`](file:///Volumes/T7Shield/git/globalStockMarketAnalysis/tests/sync/fix tures/mapping_valid.yml): 6 tests verify schema validation exceptions + resolution success/failure

**Task 1.1: DataProvider Abstract Base Class **(数据提供者抽象基类) — *Completed*  
- ✓ Created `DataProvider(ABC)` in `src/providers/base.py` with four abstract methods:
  - `get_ohlcv(symbol, start, end, freq) -> List[OHLCVRecord]`: Fetch historical OHLCV data
  - `get_sentiment(indicator_name, start, end) -> List[SentimentRecord]`: Fetch sentiment indicators (optional, raises NotImplementedError if unsupported)  
  - `get_realtime_snapshot(symbols) -> List[OHLCVRecord]`: Get real-time snapshot for pseudo-real-time polling
  - `is_healthy() -> bool`: Lightweight health check (<5s timeout)
- ✓ Class attributes: `name` (provider identifier), `priority` (lower = higher priority for failover)
- ✓ ABC enforcement verified: Direct instantiation raises `TypeError`  
- ✓ Full test coverage in [`tests/providers/test_base.py`](file:///Volumes/T7Shield/git/globalStockMarketAnalysis/tests/providers/test_base.py): 4 tests passed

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