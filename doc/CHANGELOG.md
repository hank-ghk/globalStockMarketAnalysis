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
  - `Freq` enum (`DAILY="1d"`, `MINUTE_1="1m"`, `MINUTE_5="5m"`, `TICK="tick"`) — 4 值与 api.md 第 1 节一致（5m/tick 为预留粒度）
  - `OHLCVRecord` model (symbol, dt UTC required, open_, high, low, close, close_adj, volume, freq, source, flag)  
- ✓ Field validators enforce UTC timezone requirement (`dt.tzinfo is not None`)
- [`tests/providers/test_base.py`](file:///Volumes/T7Shield/git/globalStockMarketAnalysis/tests/providers/test_base.py): Naive datetime raises ValueError

**Task 1.2: Symbol Mapping Mechanism **(符号映射机制) — *Completed*
- ✓ Created symbol translation layer in `src/providers/base.py` (含 `load_symbol_mapping` / `resolve_symbol` / `_validate_symbol_mapping_schema`):
  - `load_symbol_mapping()`: Lazy-loading YAML config into in-memory cache (`_SYMBOL_MAPPING_CACHE`)
  - `_validate_symbol_mapping_schema(mapping)` : Runtime schema validation；raises ConfigError on missing keys/invalid values, with detailed error context (missing_fields list)
  - `resolve_symbol(unified_symbol, provider_name) -> str`: Provider-aware code translator supporting unified notation `CN.SH000001`; raises `ConfigError` for unknown symbols or missing provider mapping (returns provider-native code string, not tuple)
- ✓ YAML config schema validation enforces:
  - Required fields per symbol entry: `unified_symbol` / `name` / `market` / `codes`
  - At least one provider-specific code required under `codes:`
- ✓ Unit tests in `tests/providers/test_symbol_mapping.py` cover schema validation exceptions + resolution success/failure + config-driven integration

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

**Task 1.3: AkShareProvider 实现** — *Completed（2026-08-05）*
- ✓ Created `src/providers/akshare_provider.py`：get_ohlcv（A股指数/港股/美股/外汇按 market 分派接口）/ get_sentiment（northbound_funds，`stock_hsgt_hist_em` 现行接口）/ get_realtime_snapshot（A股指数 spot）/ is_healthy
- ✓ 日线 dt 统一为当日 00:00 UTC（确定性约定，模块 docstring 注明）；akshare 字符串型数字统一 float 转换
- ✓ 北向资金披露缺失（NaN）行跳过而非伪造数值；akshare 旧接口 `north_money_flow_em` 已随版本移除，改用现行接口并同步更新 fixture
- ✓ 19 个 mock 测试通过（正常/空/异常/Schema缺失/符号解析/时间过滤/时区/未支持粒度）

**Task 1.4: YFinanceProvider 实现** — *Completed（2026-08-05）*
- ✓ Created `src/providers/yfinance_provider.py`：get_ohlcv（yf.download，MultiIndex 平铺 + tz 转 UTC + Adj Close→close_adj）/ get_sentiment（NotImplementedError）/ get_realtime_snapshot（fast_info）/ is_healthy（SPY 探活）
- ✓ 新增 `tests/fixtures/yfinance/yfinance_fixtures.py` 生成器（MultiIndex 结构、FakeTicker/FakeFastInfo）；13 个 mock 测试通过

**Task 1.5: 限流与缓存中间件 + DuckDB 存储** — *Completed（2026-08-05）*
- ✓ Created `src/providers/middleware.py`：`GlobalRateLimiter`（以 SDK 名为粒度的全局令牌桶单例，多 data_category 共享限流）/ `rate_limited` / `cache_first`（key=`{symbol}_{freq}_{start.date}_{end.date}`，TTL 按 freq）
- ✓ Created `src/storage/duckdb_store.py`：4 表建表（ohlcv / sentiment_indicators / provider_health_log / cache_meta）、INSERT OR REPLACE（UPSERT）写入、范围查询（dt 转 UTC aware）
- ✓ technologyArchitecture.md 第 4.1 节同步新增 `cache_meta` 表（缓存命中判定）
- ✓ 28 个测试通过（UPSERT 覆盖/范围查询/缓存命中/缓存过期/限流超时/全局共享令牌桶）

**Task 1.6: CircuitBreaker 与健康检查** — *Completed（2026-08-05）*
- ✓ Created `src/providers/failover.py`：`CircuitBreaker`（连续 3 次失败熔断 / 60 秒冷却期 / record_success 恢复 / should_skip / is_cooldown_expired / get_all_provider_status 全局注册表）
- ✓ 13 个测试通过（熔断阈值/冷却期跳过/恢复/冷却后再次失败重新熔断）

**Task 1.7: Registry / ProviderChain** — *Completed（2026-08-05）*
- ✓ Created `src/providers/registry.py`：`ProviderChain`（primary+fallback 依次尝试，NotImplementedError 不熔断，全失败抛 AllProvidersFailedError 含每个失败原因）/ `get_provider_chain` 唯一入口 / 配置热重载（mtime 惰性检测，重建失败保留旧链）
- ✓ 11 个故障转移集成测试（test-plan §4.1 四场景全过）+ 9 个数据源切换集成测试（test-plan §4.3，改配置不改代码验证通过）
- ✓ **阶段 1 完成标志达成**：design.md 第 8 节"数据源可插拔架构验证通过"可打勾

> **阶段 1 总结**：全量 132 个测试通过，覆盖率 89%（核心层 ≥80% 达标）。实现过程中发现并适配 akshare 1.18.x 接口变更（north_money_flow_em → stock_hsgt_hist_em）。

**Task 2.1: 时间对齐工具** — *Completed（2026-08-06）*
- ✓ Created `src/sync/time_utils.py`：`to_utc` / `from_utc` / `is_utc`（pytz，naive 视为 source_tz 本地时间；from_utc 对 naive 输入视为 UTC）
- ✓ Created `src/sync/trading_calendar.py`：`align_trading_days`（长表格式，目标市场交易日 = 该市场 symbol 的 dt 集合；reindex + ffill + 剔除仍缺失）
- ✓ 24 个测试通过，含 DST 切换日期（2024-03-10 spring forward / 2024-11-03 fall back）与跨 DST 往返一致性；跨市场对齐（A股休市/美股有数据）、ffill 边界、ffilled_cols 限制

**Task 2.2: Repository 层** — *Completed（2026-08-06）*
- ✓ Created `src/sync/repository.py`：`fetch_ohlcv`（返回 `(df, DataStatus)`，market→data_category 映射，cache_first 缓存，exclude_suspended 剔除，DEGRADED 判定）/ `fetch_sentiment` / `to_local_time`
- ✓ 优雅降级：全链 Provider 失败返回 `(空df, MISSING)` 而非抛 `AllProvidersFailedError`（technologyArchitecture 第 7.1 节）
- ✓ `ProviderChain` 新增 `last_success_provider` 属性（主源名 != providers[0].name 判定 DEGRADED）
- ✓ 16 个测试通过（标准列名含 open_/缓存命中 call_count/部分重叠未命中/MISSING/exclude_suspended/DEGRADED/to_local_time）
- ✓ api.md 第 7 节补充：market→data_category 映射表、缓存命中路径语义、align_trading_days 输入约定

> **阶段 2 总结**：全量 171 个测试通过，覆盖率 90%。

**Task 3.2: VIF 检验实现** — *Completed（2026-08-06）*
- ✓ `src/analysis/pcr_model.py` 新增 `calc_vif`：每个 feature 对其余 features OLS（带截距）的 R² → VIF=1/(1-R²)；返回 [feature, vif] 降序
- ✓ 边界：行数 < min_rows（默认 30）抛 InsufficientDataError；单特征 VIF 定义为 1；R²=1 时 VIF=inf；NaN 行剔除
- ✓ 测试：独立变量 VIF≈1 / x2=0.99*x1+noise 时 VIF>10 / 降序排序

**Task 3.3: PCR 回归实现** — *Completed（2026-08-06）*
- ✓ `fit_pcr_model` 完整实现：NaN 剔除 → min_rows 校验（默认 60）→ VIF 循环剔除（每次剔除最大 VIF 直到 ≤ 阈值）→ 零方差列防御剔除 → 标准化 + PCA（numpy SVD，保留解释方差 ≥95%，不引入 sklearn 依赖）→ OLS 回归 → 还原标准化空间系数
- ✓ 输出 `PCRResult`（risk_factor_scores=第一主成分得分 / coefficients / r_squared / dropped_features / trained_at UTC / n_components）
- ✓ 边界测试：全部零方差特征 → InsufficientDataError；行数 < 60 → InsufficientDataError；NaN 剔除后不足 → InsufficientDataError；共线性剔除后剩 1 变量可回归
- ✓ **真实历史数据跑通**（验收标准）：回填的 242 个 A 股交易日上 R²=0.8887（非 NaN），VIF 检测到沪深300 与上证强共线性（18.3 > 10）

**Task 3.1: 历史数据回填脚本** — *Completed（2026-08-06）*
- ✓ Created `scripts/backfill.py`：通过 `repository.fetch_ohlcv`（统一入口+缓存+故障转移）拉取 symbol_mapping 全部标的近 N 天日线 → `duckdb_store.upsert_ohlcv_df`（UPSERT，幂等）
- ✓ `DuckDBStore` 新增 `upsert_ohlcv_df(df)`（标准列名 DataFrame 直接写入）
- ✓ **真实运行验证**（验收标准）：回填 3 个 A 股标的 × 243 行 = 729 行，`SELECT COUNT(*) FROM ohlcv` = 729 非零
- ✓ 修复真实运行暴露的 Bug：`str(Freq.DAILY) == "Freq.DAILY"` 枚举 repr 陷阱（`_records_to_df` 序列化 freq 为 .value + `upsert_ohlcv_df` 兼容 Freq 对象）
- ⚠️ 环境说明：yfinance 标的（HK.HSI/SPY/QQQ/USDCNH）当前被 Yahoo 限流（YFRateLimitError）返回 0 行——外部网络限制非代码缺陷；限流恢复后重跑脚本即可，脚本对失败标的正确报告并退出码 1

> **阶段 3 总结**：全量 195 个测试通过，覆盖率 91%。

**Task 4.1: 加速度模型** — *Completed（2026-08-06）*
- ✓ Created `src/analysis/acceleration_model.py`：`DirectionSignal` 枚举（BULLISH/BEARISH/NEUTRAL）/ `calc_momentum`（pct_change）/ `calc_acceleration`（动量差分）/ `get_direction_signal`（最近 min_rows 个非空值均值 vs threshold）
- ✓ 数据质量校验：momentum 行数 < window+2、acceleration < window+5（developPlan 验收）、direction 非空值 < min_rows 均抛 InsufficientDataError
- ✓ 36 个分析层测试通过（加速上涨/匀速上涨/涨幅递减/震荡 NEUTRAL/NaN 剔除/最近值优先）
- ✓ api.md 第 8 节修正：`get_direction_signal` 增加 `min_rows: int = 5` 参数（原签名无 window 却引用 window+5 校验，属文档缺陷）

**Task 4.2: 分钟级轮询机制** — *Completed（2026-08-06）*
- ✓ Created `src/sync/scheduler.py`：`start_polling`（幂等）/ `stop_polling` / `get_latest_snapshot` / `get_last_poll_at`，后台守护线程
- ✓ 按 data_category 分组轮询 → `chain.get_realtime_snapshot` → 写入 DuckDB（UPSERT）+ 更新内存快照；单分组失败不中断本轮；线程异常记录日志不静默退出
- ✓ 8 个测试通过（间隔可配置生效/单组失败隔离/线程退出无泄漏/幂等启动/写入 store）

**Task 4.3: Streamlit Dashboard 基础版** — *Completed（2026-08-06）*
- ✓ Created `src/viz/dashboard.py`（唯一入口，侧边栏轮询控制 + 主区域传导链）/ `src/viz/relay_chain.py`（美股→恒指→北向→A股 四段 + 背离预警）
- ✓ 分层合规：dashboard 无业务逻辑、无 akshare/yfinance import；数据仅经 repository 获取
- ✓ **验收自动化**：streamlit AppTest 无头运行 4 个测试通过（启动无异常/标题/四段节点/健康面板 UNHEALTHY 显示），替代人工 streamlit run 目测
- ✓ 修复：入口脚本改用绝对导入（AppTest 以 exec 执行不支持相对导入）；北向资金 sentiment df 用 value 列（price_col 参数化）

**Task 4.4: 数据源健康面板** — *Completed（2026-08-06）*
- ✓ Created `src/viz/health_panel.py`：读取 failover 全局熔断注册表渲染 🟢/🔴 状态 + 单点风险提示
- ✓ AppTest 验证：人为对全局熔断器连续 3 次失败后，面板显示 UNHEALTHY（验收标准达成）

> **阶段 4 总结**：全量 225 个测试通过，覆盖率 91%。design.md 第 8 节第 4 条成功标准（Dashboard 展示传导链 + 健康状态）达成。

**Task 5.1: Rolling CCF 实现** — *Completed（2026-08-06）*
- ✓ Created `src/analysis/rolling_ccf.py`：滑动窗口内对 lag ∈ [-max_lag, +max_lag] 计算 corr(a.shift(lag), b)，取 |corr| 最大处为 best_lag（正值 = a 领先 b，api.md 第 8 节符号约定）
- ✓ 输入行数 < window + 2*max_lag 抛 InsufficientDataError；NaN 行剔除；输出 [dt, best_lag, max_corr]
- ✓ 10 个测试通过：固定 lag +5/-5/0 序列验证（验收标准，容差 ±1）、符号约定占比、边界校验

**Task 5.2: 板块共振可视化** — *Completed（2026-08-06）*
- ✓ Created `src/viz/resonance.py`：美股 ETF vs A 股板块日线收益率 rolling_ccf → st.line_chart 动态 Lead-Lag 曲线 + 最近窗口方向结论
- ✓ Dashboard 主区域集成 render_resonance；数据不足/不可用时优雅降级（caption/警告）
- ✓ AppTest 验收：数据不足降级路径 + 80 个交易日数据渲染 vega_lite_chart（自动化替代人工目测）

**Task 5.3: TushareProvider（备源补齐）** — *Completed（2026-08-06）*
- ✓ Created `src/providers/tushare_provider.py`：token 从 TUSHARE_TOKEN 环境变量读取（security.md 第 1 节），缺失抛 ConfigError；get_ohlcv 用 pro.index_daily（仅 A 股指数日线）；sentiment/实时快照 NotImplementedError；is_healthy 用 trade_cal
- ✓ 启用配置：`config/symbol_mapping.yaml` 三个 A 股标的加 tushare codes；`data_sources.yaml` a_stock.fallback=[tushare]；`requirements.txt` 启用 tushare
- ✓ 新增 `tests/fixtures/tushare/`（FakePro + index_daily 生成器）；13 个测试通过
- ✓ 验收标准达成：akshare 失败 → 自动切换到 tushare 返回正确数据（集成测试验证）
- ✓ **降级设计**：未配置 TUSHARE_TOKEN 时备源跳过、主源不受影响（registry._build_chain 逐备源降级）；registry._provider_factory 补 tushare 分支
- ✓ 修复：TushareProvider 符号解析移出网络 try（ConfigError 配置问题直接传播，不包装为 ProviderError）

> **阶段 5 总结**：全量 251 个测试通过，覆盖率 91%。**全部 5 个阶段完成**，design.md 第 8 节项目级成功标准全部达成。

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

### ✅ Phase 0 验证（2026-08-05）

对照 `developPlan.md` 阶段 0 的 3 个 Task 与设计文档（api.md / technologyArchitecture.md）逐条验证：

**Task 0.1 初始化项目结构 — 验证通过**
- [x] 目录结构符合 technologyArchitecture.md 第 2 节（src 五层 + tests 四目录 + config / data / scripts + 根 README.md）
- [x] `requirements.txt` 版本约束与第 8 节一致；`uv pip install --dry-run` 解析 78 包无冲突
- [x] `pytest tests/` 可执行，39 个测试全部通过

**Task 0.2 全局异常类型 — 验证通过**
- [x] `src/exceptions.py` 实现 api.md 第 10 节全部异常类（MarketPulseError / ProviderError / AllProvidersFailedError / DataValidationError / ConfigError / CacheError / InsufficientDataError）
- [x] 每个异常携带 `message` + `context`；边界验证：继承关系、str() 含 message、failures/hint/行数 上下文均正确

**Task 0.3 统一数据模型 — 验证通过**
- [x] `Freq` 枚举 4 值（1d/1m/5m/tick）；`OHLCVRecord` / `SentimentRecord` 字段与 api.md 第 1 节逐字段一致（dt / open_ / close_adj / flag）
- [x] naive datetime 抛 ValueError、UTC datetime 正常创建、必填字段校验均通过

**验证中发现并修复的问题**
- ✅ api.md 统一 `market` 枚举取值：`align_trading_days` 默认值 `"A股"` → `"A 股"`（与 config/symbol_mapping.yaml 实际值一致，消除潜在 ConfigError）
- ✅ 创建 `data/models/` 目录（technologyArchitecture.md 第 2 节目录树要求，含 .gitkeep）

**上轮修复补录**（2026-08-04 会话中已完成但未记录到 CHANGELOG）
- ✅ 重建 `tests/fixtures/` 为 test-plan.md 第 2.1 节要求的子目录 + JSON 静态样本结构（akshare/ 4 个、yfinance/ 2 个、common/ 1 个），Task 1.3/1.4 的 mock 数据基础就绪
- ✅ 创建根目录 `README.md`（精简入口，完整版保留在 doc/README.md）
- ✅ `developPlan.md` Task 0.3 验收标准 `freq="1d"` → `freq=Freq.DAILY`（消除与 AGENTS.md 禁止裸字符串的矛盾）
- ✅ 删除 `src/exceptions.py` 中无文档的 `ModelError` 别名
- ✅ `tests/fixtures/akshare_fixtures.py` 全部 OHLCV 类 fixture 补充 `close_adj` 列
- ✅ `tests/providers/test_base.py` symbol 修正为标准格式 `CN.SH000001`
- ✅ `src/__init__.py` 实现 security.md 第 1 节指定的 dotenv 加载钩子
- ✅ `tests/providers/test_symbol_mapping.py` 清理 4 处未使用返回值的副作用调用

**⚠️ 环境注意项（非代码问题，需人工处理）**
- 根目录 `.venv` 为 Python 3.9.6，不满足 technologyArchitecture.md 第 8 节 **Python >= 3.10** 的要求。建议重建：`python3.11 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`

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

### Phase 0: Project Scaffolding ✅（已通过验收验证，2026-08-05）
- [x] **Task 0.1**: Init project structure with __init__.py files  
- [x] **Task 0.2**: Define global exception types (`src/exceptions.py`)
- [x] **Task 0.3**: Unified Schema (Freq/OHLCVRecord/SentimentRecord pydantic models)  

--- 

### Phase 1: Data Source Abstraction Layer ✅（核心可插拔架构验证通过，2026-08-05）
- [x] Task 1.1: `DataProvider` ABC base class  
- [x] Task 1.2: Symbol mapping mechanism (`resolve_symbol()`)  
- [x] Task 1.3: AkShareProvider implementation with mock tests  
- [x] Task 1.4: YFinanceProvider implementation  
- [x] Task 1.5: Rate limiter & cache middleware  
- [x] Task 1.6: CircuitBreaker & health check  
- [x] Task 1.7: Registry/ProviderChain w/failover integration tests  

--- 

### Phase 2: Sync Layer + Storage ✅（已完成，2026-08-06）
- [x] Task 2.1: Time alignment utilities (UTC) + trading calendar alignment  
- [x] Task 2.2: Repository layer implementation（含缓存与优雅降级）  

---

### Phase 3: MVP — PCR/VIF Regression ✅（已完成，2026-08-06）
- [x] Task 3.1: Historical data backfill script（真实运行 729 行写入验证通过）  
- [x] Task 3.2: VIF test (`calc_vif()`)  
- [x] Task 3.3: PCR regression model (`fit_pcr_model()`，真实数据跑通 R²=0.89）

--- 

### Phase 4: Pseudo Real-time & Sentiment Analysis ✅（已完成，2026-08-06）
- [x] Task 4.1: Acceleration model implementation  
- [x] Task 4.2: Minute-level polling mechanism  
- [x] Task 4.3: Streamlit Dashboard basic version（AppTest 验收通过）  
- [x] Task 4.4: Data source health panel  

---

### Phase 5: Deep Analysis (Rolling CCF) ✅（已完成，2026-08-06）
- [x] Task 5.1: Rolling CCF implementation  
- [x] Task 5.2: Sector resonance visualization  
- [x] Task 5.3: TushareProvider fallback integration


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