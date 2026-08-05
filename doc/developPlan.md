# Global Market Relay Pulse - 开发计划文档

> 文档定位：把 `design.md` / `technologyArchitecture.md` / `api.md` 中定义的系统，拆解成一系列**足够小、足够明确、可独立验收**的任务。每个任务的粒度以"AI agent 单次 session 可完成并自证验收通过"为准。任务之间标注依赖关系，必须按依赖顺序执行，不允许跳过前置任务直接做后续任务。
>
> 每个任务模板：
> - **输入**：执行该任务前必须已存在的文件/前置产出
> - **产出**：本任务结束后必须新增/修改的文件
> - **验收标准**：可客观判断"完成"的检查项（能跑测试的必须给出测试命令）
> - **依赖**：前置任务编号

---

## 阶段 0：项目脚手架与基础设施

### Task 0.1 初始化项目结构
- **输入**：`technologyArchitecture.md` 第2节目录结构
- **产出**：按文档目录结构创建全部空目录与 `__init__.py`；`requirements.txt`（按 technologyArchitecture.md 第8节版本约束填写）；`README.md`（含安装、启动命令占位）
- **验收标准**：
  - [ ] `pip install -r requirements.txt` 无报错
  - [ ] `pytest tests/` 可执行（即使暂无用例，不报错即可）
- **依赖**：无

### Task 0.2 定义全局异常类型
- **产出**：`src/exceptions.py`，实现 api.md 第10节异常契约总表中全部异常类，均携带 `message` 与 `context: dict` 字段
- **验收标准**：
  - [ ] 单测覆盖每个异常类的实例化与 `str()` 输出包含 message
- **依赖**：0.1

### Task 0.3 统一数据模型 (Unified Schema)
- **产出**：`src/providers/base.py` 中的 `Freq` / `OHLCVRecord` / `SentimentRecord`（按 api.md 第1节定义）
- **验收标准**：
  - [ ] `OHLCVRecord(dt=naive_datetime, ...)` 必须抛出校验错误（无tzinfo）
  - [ ] `OHLCVRecord(dt=utc_datetime, freq=Freq.DAILY, ...)` 正常创建（freq 必须传 `Freq` 枚举，禁止裸字符串，见 AGENTS.md 第9节）
  - [ ] 单测覆盖上述两种情况
- **依赖**：0.1

---

## 阶段 1：数据源抽象层

### Task 1.1 DataProvider 抽象基类
- **产出**：`src/providers/base.py` 中新增 `DataProvider(ABC)`（按 api.md 第2节）
- **验收标准**：
  - [ ] 尝试直接实例化 `DataProvider()` 抛出 `TypeError`（ABC强制）
  - [ ] mypy/类型检查通过（若项目启用）
- **依赖**：0.3

### Task 1.2 Symbol 映射机制
- **产出**：`config/symbol_mapping.yaml`（先填入 design.md 场景所需的 6-8 个标的：上证综指、创业板指、恒指、标普500、纳指100、USD/CNH）；`resolve_symbol()` / `load_symbol_mapping()` 实现
- **验收标准**：
  - [ ] `resolve_symbol("CN.SH000001", "akshare")` 返回 `"sh000001"`
  - [ ] `resolve_symbol("不存在的代码", "akshare")` 抛出 `ConfigError`
  - [ ] 映射表缺少必填字段时加载抛出 `ConfigError`
- **依赖**：0.2

### Task 1.3 AkShareProvider 实现
- **产出**：`src/providers/akshare_provider.py`，实现 `get_ohlcv` / `get_sentiment` / `get_realtime_snapshot` / `is_healthy`
- **验收标准**：
  - [ ] 使用 `tests/fixtures/` 下的 mock 响应做单测，不依赖真实网络请求
  - [ ] 返回数据全部通过 `OHLCVRecord` Schema 校验
  - [ ] 人为构造异常响应，验证抛出 `ProviderError` 而非未捕获异常
- **依赖**：1.1, 1.2

### Task 1.4 YFinanceProvider 实现
- **产出**：`src/providers/yfinance_provider.py`，同上四个方法
- **验收标准**：同 Task 1.3
- **依赖**：1.1, 1.2

### Task 1.5 限流与缓存中间件
- **产出**：`src/providers/middleware.py`（`GlobalRateLimiter` 单例 + `rate_limited` / `cache_first` 装饰器）；`src/storage/duckdb_store.py`（按 technologyArchitecture.md 第4节表结构建表，写入走 UPSERT 语义）
- **验收标准**：
  - [ ] 对同一 symbol/时间范围连续两次调用被装饰函数，第二次不触发真实Provider调用（mock验证call_count）
  - [ ] 限流装饰器在超过QPS时延迟或抛出可捕获异常，不导致请求风暴
  - [ ] 集成测试：两个不同 data_category 的 chain 共用同一底层 Provider 时，请求总量受 `GlobalRateLimiter` 全局约束（非实例级叠加）
- **依赖**：1.3, 1.4

### Task 1.6 CircuitBreaker 与健康检查
- **产出**：`src/providers/failover.py`（按 api.md 第5节）
- **验收标准**：
  - [ ] 连续3次 `record_failure` 后 `get_state` 返回 `UNHEALTHY`
  - [ ] `should_skip` 在冷却期内返回 `True`，冷却期后返回 `False`
- **依赖**：1.1

### Task 1.7 Registry / ProviderChain
- **产出**：`src/providers/registry.py`；`config/data_sources.yaml`（先配置 a_stock / overseas_index / fx / northbound_funds 四类）
- **验收标准**：
  - [ ] **故障转移集成测试**：mock primary Provider 抛异常，验证自动调用 fallback Provider 并返回正确数据
  - [ ] 所有Provider（含fallback）均失败时，抛出 `AllProvidersFailedError`，异常信息包含每个Provider的失败原因
  - [ ] `data_category` 不在配置中时抛出 `ConfigError`
- **依赖**：1.5, 1.6

> **阶段1完成标志**：`design.md` 第8节"数据源可插拔架构验证通过"这条成功标准，在此阶段结束后应可打勾。— *✅ 2026-08-05 达成（Task 1.3-1.7 验收通过，132 测试通过）*

---

## 阶段 2：采集与时间对齐层 + 存储

### Task 2.1 时间对齐工具
- **产出**：`src/sync/time_utils.py`（本地时区 <-> UTC 转换函数）；`src/sync/trading_calendar.py`（按 api.md 第7节 `align_trading_days`，跨市场交易日对齐）
- **验收标准**：
  - [ ] 覆盖冬令时/夏令时切换日期的转换测试用例（若涉及美股时区）
  - [ ] 构造"A股休市、美股有数据"的日期序列，验证 `align_trading_days` 按目标市场交易日对齐、ffill 填补缺失、仍缺失行被剔除
- **依赖**：0.3

### Task 2.2 Repository 层
- **产出**：`src/sync/repository.py`（按 api.md 第7节 `fetch_ohlcv` / `fetch_sentiment` / `to_local_time`）
- **验收标准**：
  - [ ] `fetch_ohlcv` 返回 `(df, status)` 元组，df 列名与 api.md 第7节完全一致（含 `open_`，不含 `datetime` 列名）
  - [ ] 集成测试：调用 `fetch_ohlcv` 两次（时间范围有重叠），验证第二次命中缓存（结合Task 1.5验证）
  - [ ] 全链 Provider 失败时返回 `(空df, DataStatus.MISSING)` 而非抛出 `AllProvidersFailedError`（优雅降级，见 technologyArchitecture.md 第7.1节）
- **依赖**：1.7, 2.1

---

## 阶段 3：MVP —— 数据验证与基础回归

### Task 3.1 历史数据回填脚本
- **产出**：`scripts/backfill.py`，拉取 design.md 场景所需标的近1年日线数据并写入DuckDB
- **验收标准**：
  - [ ] 运行后 `SELECT COUNT(*) FROM ohlcv` 非零
  - [ ] 抽查恒指/纳指数据与公开行情源人工比对（1-2个数据点即可，非自动化测试，人工确认一次即可）
- **依赖**：2.2

### Task 3.2 VIF 检验实现
- **产出**：`src/analysis/pcr_model.py` 中 `calc_vif`
- **验收标准**：
  - [ ] 构造已知高共线性的模拟数据（如 x2 = x1 + 噪声），验证 vif(x1)/vif(x2) 明显偏高
- **依赖**：2.2

### Task 3.3 PCR 回归实现
- **产出**：`fit_pcr_model` 完整实现
- **验收标准**：
  - [ ] 在 Task 3.1 回填的真实历史数据上跑通，输出 `r_squared` 在合理区间（不要求达标数值，但不能是 NaN 或报错）
  - [ ] 单测覆盖"全部变量共线性都很高，剔除后为空"的边界情况，应抛出 `InsufficientDataError` 而非静默返回错误结果
  - [ ] 输入行数 < min_rows（默认60）时抛出 `InsufficientDataError`
  - [ ] 输入须为 `align_trading_days` 对齐后的序列（不含 NaN）；含 NaN 时先剔除，剔除后仍不足则抛 `InsufficientDataError`
- **依赖**：3.1, 3.2

> **阶段3完成标志**：design.md 第8节"PCR/VIF回归模型在历史数据上跑通"可打勾。— *✅ 2026-08-06 达成（真实回填数据 R²=0.8887）*

---

## 阶段 4：伪实时化与情绪量化

### Task 4.1 加速度模型
- **产出**：`src/analysis/acceleration_model.py` 完整实现（含 `DirectionSignal` 枚举，见 api.md 第8节）
- **验收标准**：
  - [ ] 用构造的单调上涨价格序列验证 Acceleration 符号符合预期
  - [ ] 用构造的震荡序列验证 `get_direction_signal` 返回 `DirectionSignal.NEUTRAL`（枚举，非裸字符串）
  - [ ] 输入行数 < window+5 时抛出 `InsufficientDataError`
- **依赖**：2.2

### Task 4.2 分钟级轮询机制
- **产出**：`src/sync/scheduler.py`（按 api.md 第7节 `start_polling` / `stop_polling` / `get_latest_snapshot`，后台线程运行）
- **验收标准**：
  - [ ] mock测试验证30-60秒轮询间隔可配置且生效
  - [ ] 单标的失败不中断本轮其余标的；`stop_polling` 后线程退出无泄漏
- **依赖**：4.1

### Task 4.3 Streamlit Dashboard 基础版
- **产出**：`src/viz/dashboard.py`、`src/viz/relay_chain.py`
- **验收标准**：
  - [ ] `streamlit run src/viz/dashboard.py` 本地可启动，无报错
  - [ ] 情绪传导链组件展示美股→恒指/北向→A股三段状态（人工目测验收）
- **依赖**：4.1

### Task 4.4 数据源健康面板
- **产出**：`src/viz/health_panel.py`
- **验收标准**：
  - [ ] 人为将某Provider置为UNHEALTHY，面板上对应显示状态变化（人工目测验收）
- **依赖**：1.6, 4.3

> **阶段4完成标志**：design.md 第8节"Dashboard可展示情绪传导链与背离告警，数据源健康状态可见"可打勾。— *✅ 2026-08-06 达成（AppTest 自动化验收）*

---

## 阶段 5：深度分析与动态监测

### Task 5.1 Rolling CCF 实现
- **产出**：`src/analysis/rolling_ccf.py`
- **验收标准**：
  - [ ] 构造已知固定lag的两个序列（如 series_b = series_a 平移5期），验证输出 best_lag ≈ 5
- **依赖**：2.2

### Task 5.2 板块共振可视化
- **产出**：`src/viz/` 新增板块共振展示组件
- **验收标准**：人工目测验收，展示动态Lead-Lag曲线
- **依赖**：5.1, 4.3

### Task 5.3 TushareProvider（备源补齐）
- **产出**：`src/providers/tushare_provider.py`，并在 `data_sources.yaml` 的 `a_stock.fallback` 中启用
- **验收标准**：同 Task 1.3 验收标准；额外验证：手动关闭AkShare（mock失败），确认自动切换到Tushare并返回正确数据
- **依赖**：1.7

> **阶段5完成标志**：全阶段任务完成，design.md 第 8 节项目级成功标准全部达成。— *✅ 2026-08-06 达成（Task 5.1-5.3 验收通过，全量 251 测试通过）*

---

## 附：任务执行给 AI agent 的标准指令模板

每次派发任务时，建议按以下格式给 AI agent（避免遗漏上下文）：

```
请执行 developPlan.md 中的 Task X.X。
- 阅读 design.md 第N节 / technologyArchitecture.md 第N节 / api.md 第N节 获取完整上下文
- 严格遵循 AGENTS.md 中的分层规则与验证流程
- 完成后逐项对照本任务的"验收标准"自查，并在回复中列出每项的通过情况
- 如遇到文档未覆盖的歧义，先提出问题，不要自行假设
```
