# Global Market Relay Pulse - 测试策略文档

> 文档定位：定义"怎么测、测到什么程度才算过关"。纯 AI 开发场景下，测试是唯一能客观证明"任务完成"的手段——不能靠 AI agent 自我陈述"应该没问题"，必须靠可执行、可复现的测试结果。

---

## 1. 测试分层与目录对应

| 测试类型 | 对应目录 | 是否依赖真实网络 | 运行频率 |
| :--- | :--- | :--- | :--- |
| 单元测试 (Unit Test) | `tests/providers/`, `tests/sync/`, `tests/analysis/` | 否，一律mock | 每次代码改动后 |
| 集成测试 (Integration Test) | 文件名含 `_integration` 后缀，可与单测同目录 | 否，用mock模拟跨模块交互 | 每次代码改动后 |
| 端到端验收（人工） | 无固定目录，按 `developPlan.md` 各任务的验收标准执行 | 视任务而定（如 Task 3.1 允许一次性真实网络回填） | 每个Task完成时 |

**核心原则**：`src/providers/` 之外的一切自动化测试**禁止**依赖真实网络请求。真实网络请求只允许出现在两处：(1) Provider 实现时人工做一次性验证；(2) `scripts/backfill.py` 这类明确标注为"数据回填脚本"的一次性运行代码。

---

## 2. Mock 数据 (Fixtures) 规范

### 2.1 存放位置与命名

```
tests/fixtures/
├── akshare/
│   ├── ohlcv_daily_sh000001.json      # 正常响应样本
│   ├── ohlcv_daily_empty.json         # 空数据响应（如新标的无历史数据）
│   ├── sentiment_northbound.json
│   └── error_response_timeout.json    # 模拟超时/异常响应
├── yfinance/
│   ├── ohlcv_daily_hsi.json
│   └── error_response_rate_limited.json
└── common/
    └── suspended_stock_sample.json    # 含涨跌停/停牌flag的样本
```

### 2.2 Fixture 生成规则

- 新增 Provider 时，必须至少准备 **3 类** mock 响应：正常数据、空数据、异常/错误响应
- Fixture 内容优先用真实 API 返回的原始 JSON 结构（脱敏/截断均可），而非手写的理想化数据——目的是暴露真实数据里的边界情况（如空字段、字符串型数字等）
- 涉及 `flag`（停牌/涨跌停）的场景必须有专门样本覆盖，不能假设数据永远"干净"

---

## 3. Provider 层测试要求

每个 `*Provider` 实现，测试文件 `tests/providers/test_<name>_provider.py` 至少覆盖：

| 测试用例 | 验证点 |
| :--- | :--- |
| `test_get_ohlcv_normal` | 返回数据经 `OHLCVRecord` 校验通过；字段值与mock样本一致 |
| `test_get_ohlcv_empty` | 无数据时返回空列表，不抛异常 |
| `test_get_ohlcv_provider_error` | 模拟网络/接口错误，验证抛出 `ProviderError` 而非原始异常泄漏 |
| `test_get_ohlcv_invalid_schema` | 模拟返回数据缺少必填字段，验证抛出 `DataValidationError` |
| `test_symbol_resolution` | 传入统一代码，验证内部正确转换为该Provider的原生代码后再发起请求（用mock捕获实际请求参数验证） |
| `test_is_healthy_timeout` | 模拟健康检查请求超时，验证在5秒内返回 `False` 而非无限等待 |

---

## 4. 跨模块集成测试要求（重点）

这部分测试价值最高，因为可插拔架构的正确性只能靠集成测试验证：

### 4.1 故障转移测试 (`test_failover_integration.py`)
- **场景1**：primary Provider 抛出 `ProviderError`，验证 `ProviderChain` 自动调用fallback并返回正确数据
- **场景2**：primary + 所有fallback均失败，验证抛出 `AllProvidersFailedError`，且异常信息包含**每一个**Provider的失败原因（不能只报告最后一个）
- **场景3**：primary连续失败3次后进入熔断状态，第4次调用验证**跳过**primary、直接尝试fallback（不再等待primary的超时）
- **场景4**：熔断冷却期结束后，primary恢复健康，验证自动切回primary（不是永久固定在fallback）

### 4.2 缓存命中测试 (`test_cache_integration.py`)
- 相同 symbol + freq + 时间范围，连续调用两次 `fetch_ohlcv`，验证第二次未触发底层Provider调用（用mock的 `call_count` 断言）
- 缓存过期（超过TTL）后再次调用，验证触发了真实Provider调用（而非继续用过期缓存）
- 时间范围有部分重叠但不完全相同时的行为需明确测试（避免"部分命中"场景被错误地当全部命中处理，或反之重复请求已有数据）

### 4.3 数据源切换测试 (`test_provider_switch_integration.py`)
- 修改 `data_sources.yaml` 中某类数据的 primary 配置，验证 Registry 重新加载后调用链发生对应变化
- 目的：验证"改配置不改代码"这一核心架构承诺真实生效，而非只是文档描述

---

## 5. 分析层测试要求

分析层用**已知数学性质的构造数据**验证，而非依赖真实市场数据判断"好坏"（因为真实市场数据的模型效果好坏本身是研究问题，不是单元测试该断言的内容）：

| 模块 | 验证方式 |
| :--- | :--- |
| `calc_vif` | 构造 `x2 = x1 * 0.99 + noise` 的强共线性数据，验证VIF显著偏高（如>10）；构造完全独立的随机变量，验证VIF接近1 |
| `fit_pcr_model` | 用上述构造数据验证共线性变量被正确剔除；构造已知线性关系的数据（`y = 2*x1 + 3*x2 + noise`），验证回归系数方向正确 |
| `calc_momentum` / `calc_acceleration` | 构造单调递增序列，验证Momentum恒为正、Acceleration在增速不变时趋近于0 |
| `rolling_ccf` | 构造 `series_b = series_a.shift(5)`，验证 `best_lag` 输出结果与5一致（允许滚动窗口边界处的少量误差，需在测试中说明容差） |

**真实历史数据的模型效果验证**（如design.md提到的"纳指收盘与创业板开盘缺口相关性"）属于**研究性验证**，走 `developPlan.md` Task 3.1/3.3 的人工验收标准，不是自动化单测的职责范围，两者不要混淆。

---

## 6. 覆盖率与质量门槛

- 核心层（`providers/`, `sync/`, `analysis/`）单测行覆盖率要求 **≥ 80%**
- `viz/` 层以人工目测验收为主（Streamlit UI自动化测试成本过高，不强制要求），但底层被调用的纯函数逻辑（如数据转换）仍需单测
- 每次提交前必须运行：
  ```bash
  pytest tests/ -v --cov=src --cov-report=term-missing
  ```
- 覆盖率下降（相对上一次提交）视为需要说明原因的信号，不是硬性阻断，但 AI agent 需在任务完成汇报中主动说明

---

## 7. AI agent 自证验收的标准输出格式

每完成一个 `developPlan.md` 中的任务，AI agent 回复中应包含以下结构（供人工快速审查）：

```
## Task X.X 验收结果

### 测试执行
$ pytest tests/providers/test_akshare_provider.py -v
[粘贴实际执行输出，不得省略或转述]

### 验收标准逐项核对
- [x] 返回数据全部通过Schema校验 —— test_get_ohlcv_normal 通过
- [x] 异常场景正确抛出ProviderError —— test_get_ohlcv_provider_error 通过
- [ ] xxx —— 未完成，原因：xxx

### 覆盖率
akshare_provider.py: 85%

### 已知问题/待办
（如有，列出；否则写"无"）
```

**禁止**只写"已完成，测试通过"而不附带实际执行输出——这是纯AI开发场景下防止"幻觉式汇报"的关键防线。

---

## 8. 性能与负载测试（伪实时轮询场景）

伪实时轮询（30-60 秒间隔）是本项目的常态运行模式，性能退化会直接影响用户看到的"实时性"。

### 8.1 自动化性能测试（`tests/sync/test_scheduler_performance.py`）

| 测试用例 | 场景 | 通过标准 |
| :--- | :--- | :--- |
| `test_poll_cycle_latency` | 20 个标的、单轮全量轮询（全部走 mock Provider + 缓存未命中） | 单轮耗时 < 15 秒（60 秒轮询间隔的 25% 预算，留出时间余量） |
| `test_poll_cache_hit_fast_path` | 缓存全命中时的一轮轮询 | 单轮耗时 < 1 秒（不得因缓存查询成为瓶颈） |
| `test_concurrent_poll_interval` | 轮询间隔 60 秒时，验证两轮之间不会被前一轮阻塞 | 无请求堆积：`GlobalRateLimiter` 排队时间不计入下轮延迟 |

**注意**：性能断言用宽松阈值（数量级检查而非微基准），避免在 CI 环境波动下产生 flaky 失败；不引入 `time.sleep` 真实等待，用注入时钟或 mock 计时器。

### 8.2 数据量级约束

- 日线回填一年 ≈ 250 行/标的 × 10 个标的 ≈ 2500 行，DuckDB 查询必须毫秒级（索引覆盖）
- 分钟级 90 天 ≈ 90 × 240 行/标的，全表查询不得因未分区导致秒级以上延迟（`technologyArchitecture.md` 第 4.2 节分区要求）

---

## 9. 数据漂移与数据源变更检测

免费数据源（akshare 等）可能静默变更：字段含义、返回范围、日期格式、数值单位。这类变化不会让 Provider 抛错，但会让下游分析结果失真，**单测无法覆盖，需要专门的检测测试**。

### 9.1 Fixture 层面的漂移防护（`tests/providers/`）

| 测试用例 | 验证点 |
| :--- | :--- |
| `test_fixture_schema_stability` | 每个 fixture JSON 的关键字段集合与 `api.md` 第 1 节 Schema 字段对照，缺字段立即失败——防止"接口变了但 fixture 还在用旧结构" |
| `test_fixture_value_sanity` | 对 fixture 内的数值做合理性检查（close > 0、high >= low、volume >= 0），捕获单位变更（如 万元→元） |

### 9.2 运行时检测钩子（Provider 层，`_validate_market_data` 内部）

| 检测项 | 触发条件 | 处理 |
| :--- | :--- | :--- |
| 字段结构漂移 | 返回的 dict 缺关键字段或出现未知字段 | 抛 `DataValidationError`（触发 fallback，不静默透传） |
| 数值域漂移 | close <= 0、high < low、成交量 < 0 | 抛 `DataValidationError` |
| 日期倒退 | 新数据点的 dt 早于已缓存的最新 dt（非复权回补场景） | 记录日志 + 标记该 Provider 为 `DEGRADED`（不抛错，兼容合法历史修正） |

### 9.3 验收要求

- 每个 Provider 实现必须包含 9.1 的 fixture 稳定性测试与 9.2 至少两类检测项的测试
- 检测逻辑集中在 Provider 内部的数据校验函数中，不散落在各个方法里，保证"改一个校验点，所有 Provider 同步生效"
