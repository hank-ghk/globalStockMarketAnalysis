# Global Market Relay Pulse - 术语表 (Glossary)

> 文档定位：统一全部文档与代码中出现的术语含义，防止不同 session 的 AI agent 对同一个词产生不同理解。每个术语给出：定义、对应代码/字段（如有）、易混淆点说明。新增术语时必须补充到此表，不允许在代码里发明文档中没有的新概念名词。

---

## 业务概念类

| 术语 | 定义 | 对应位置 | 易混淆点 |
| :--- | :--- | :--- | :--- |
| **情绪传导 (Sentiment Contagion)** | 全球市场收盘/波动情绪沿时区顺序影响下一个开盘市场的现象，本项目的核心研究对象 | `design.md` 第1节 | 不是指具体某个技术指标，是一个业务现象描述 |
| **平替指标 (Data Substitute)** | 用免费可获取的数据替代无法获取的付费专业数据，前提是二者统计相关性足够高 | `design.md` 第2节 | 平替≠完全等价，使用时需说明局限性（如恒指替代A50期货，二者标的成分不同） |
| **隔夜缺口 (Overnight Gap)** | A股开盘价与前一交易日收盘价之间的差异，通常用涨跌幅表示 | `analysis/pcr_model.py` 的 target_col | 与"跳空缺口"（技术分析中K线图形态）是同一概念的不同叫法，本项目统一用"隔夜缺口" |
| **全球风险因子 (Global Risk Factor)** | PCR模型将多个高度相关的全球市场变量压缩后得到的单一主成分得分，代表当天全球市场的综合风险情绪 | `PCRResult.risk_factor_scores` | 是模型输出的抽象数值，不对应任何真实可交易资产 |
| **背离 (Divergence)** | 全球风险因子/主要市场普遍上涨（或下跌），但A股预判方向与之相反的信号状态 | `viz/relay_chain.py` 告警逻辑 | 特指"预判方向"与"全球情绪"的背离，不是技术分析中价格与指标的背离 |
| **传导速度漂移 (Lag Drift)** | 板块间Lead-Lag滞后阶数随时间变化（如牛市传导快、熊市传导慢）的现象 | `rolling_ccf.py` 输出的 `best_lag` 序列变化趋势 | 单次的 best_lag 只是一个数值，"漂移"指这个数值随时间的变化模式 |

---

## 数据源与Provider类

| 术语 | 定义 | 对应位置 | 易混淆点 |
| :--- | :--- | :--- | :--- |
| **统一代码 (Unified Symbol)** | 项目内部使用的标的唯一标识，格式为 `{市场}.{代码}`，如 `CN.SH000001`、`HK.HSI` | `symbol_mapping.yaml` 的 `unified_symbol` 字段 | 不等于任何单一数据源的原生代码，是跨源翻译的"中间语言" |
| **Provider（数据源适配器）** | 实现了 `DataProvider` 抽象接口的具体数据源接入类，如 `AkShareProvider` | `src/providers/*_provider.py` | Provider是"适配器"，不等于原始三方库（如akshare本身不是Provider，`AkShareProvider`才是） |
| **ProviderChain** | 按优先级封装 primary + fallback Provider 的调用链，对外表现为单一接口 | `src/providers/registry.py` | 不是Provider的子类，是组合了多个Provider的编排对象 |
| **主源 (Primary)** | 某类数据的默认首选Provider | `data_sources.yaml` | |
| **备源 (Fallback)** | 主源失败时依次尝试的候选Provider列表，按顺序尝试 | `data_sources.yaml` | 可以有多个备源，按配置顺序依次尝试，非并发尝试 |
| **单点风险 (Single Point of Risk)** | 某类数据当前没有配置任何fallback，一旦主源故障该数据完全不可用 | 健康面板需特别标注 | 特指"配置层面无备源"，不代表该源本身不稳定 |
| **熔断 (Circuit Breaking)** | Provider连续失败达到阈值后，短时间内不再尝试该Provider、直接跳过的机制 | `src/providers/failover.py` | 熔断的是"某次调用尝试"，不是永久禁用，冷却期后会恢复尝试 |
| **健康检查 (Health Check)** | 对Provider做的轻量探活请求，判断其当前是否可用 | `DataProvider.is_healthy()` | 与"熔断状态"不同：健康检查是主动探测，熔断状态是被动记录失败次数得出 |

---

## 数据结构类

| 术语 | 定义 | 对应位置 | 易混淆点 |
| :--- | :--- | :--- | :--- |
| **统一Schema (Unified Schema)** | 所有Provider输出必须遵循的标准数据格式 | `OHLCVRecord` / `SentimentRecord` | 是"格式约束"的概念，不特指某一个具体类 |
| **freq（数据粒度）** | 数据的时间颗粒度，取值限定为 `1d`/`1m`/`5m`/`tick` | `Freq` 枚举 | 不是"frequency"随意缩写，代码中必须用该枚举，不允许传字符串"day"等未定义值 |
| **close（收盘价）** | 未经复权处理的原始收盘价 | `OHLCVRecord.close` | 与 `close_adj` 严格区分，混用会导致收益率计算错误 |
| **close_adj（复权收盘价）** | 经过除权除息调整后的收盘价，用于计算真实收益率 | `OHLCVRecord.close_adj` | 回归分析（PCR模型）等涉及收益率计算的场景必须用此字段，不能用 `close` |
| **flag（特殊标记）** | 标注停牌/涨跌停等影响数据可用性的状态 | `OHLCVRecord.flag`，取值 `SUSPENDED`/`LIMIT_UP`/`LIMIT_DOWN`/`None` | 不是错误标记，是正常的市场状态标注，分析层需要据此决定是否剔除该条数据 |
| **source（来源标记）** | 标注该条数据实际来自哪个Provider | `OHLCVRecord.source` | 仅用于溯源和调试，**不允许**参与任何业务计算逻辑 |

---

## 分析模型类

| 术语 | 定义 | 对应位置 | 易混淆点 |
| :--- | :--- | :--- | :--- |
| **VIF (方差膨胀因子)** | 衡量某个自变量与其他自变量之间共线性程度的统计量，值越大共线性越严重 | `calc_vif()` | 阈值10是行业惯例默认值，非硬性标准，`test-plan.md` 中会给出验证方式 |
| **PCR (主成分回归)** | 先对高相关变量做主成分分析降维，再用主成分做回归的方法 | `fit_pcr_model()` | 与普通PCA不同，PCR的目的是解决回归中的共线性问题，最终产出的是回归系数而非单纯降维结果 |
| **Momentum（动量）** | 价格在过去N期的变化率，`(P_t - P_t-n) / P_t-n` | `calc_momentum()` | 本项目特指价格动量，不涉及成交量加权 |
| **Acceleration（加速度）** | 动量的一阶差分，`momentum_t - momentum_t-1` | `calc_acceleration()` | 是"动量变化的变化"，不是价格本身的二阶导数 |
| **Rolling CCF (滚动互相关函数)** | 在滑动时间窗口内计算两个序列在不同滞后阶数下的相关系数 | `rolling_ccf()` | "滚动"指窗口随时间滑动，区别于对全样本只算一次的普通CCF |
| **Lead-Lag（领先-滞后）关系** | 一个序列的变化领先/滞后于另一个序列的现象，用最优滞后阶数(best_lag)量化 | `rolling_ccf()` 返回的 `best_lag` | **符号约定已定**：`best_lag` 为正值代表 `series_a` 领先 `series_b`（a 是领先指标），负值反之。见 `api.md` 第 8 节，实现与调用方必须遵守，不允许再自行解释 |

---

## 系统与工程类

| 术语 | 定义 | 对应位置 | 易混淆点 |
| :--- | :--- | :--- | :--- |
| **伪实时 (Pseudo-Realtime)** | 通过30-60秒间隔轮询模拟接近实时的效果，非真正的tick级推送 | `design.md` 第5节明确排除真实时 | 不要在代码注释里写"real-time"，容易误导后续维护者以为支持真正实时推送 |
| **Cache-first（缓存优先）策略** | 请求数据时先查本地缓存，未命中或过期才请求数据源 | `middleware.py` 的 `cache_first` 装饰器 | 与"仅缓存"不同，缓存过期后仍会请求最新数据，不是永久使用旧数据 |
| **纯AI开发** | 本项目全部代码实现由AI编码agent完成，文档需达到"零歧义"标准，不依赖人工口头澄清 | 贯穿全部文档的写作要求 | 不代表不需要人工验收，人工仍需审查AI agent的产出是否符合验收标准 |
| **DataStatus（数据状态）** | 每类数据获取结果的健康标注：`OK`（主源成功）/ `DEGRADED`（fallback成功）/ `MISSING`（全部失败） | `repository.fetch_ohlcv` 返回的 `(df, status)` | 供 viz 层优雅降级展示，不是错误码——`MISSING` 仍返回空 DataFrame，不抛异常 |
| **优雅降级 (Graceful Degradation)** | 部分数据源不可用时，Dashboard 展示剩余可用数据并明确标注缺失项，而非整体报错 | `technologyArchitecture.md` 第 7.1 节 | 与"静默跳过"的区别：缺失必须**显式可见**（警告横幅），不允许用户误以为数据完整 |
| **UPSERT（幂等写入）** | 主键冲突时覆盖更新，保证重复写入（回填+采集重叠）不报错 | `duckdb_store` 写入语义，`technologyArchitecture.md` 第 4.3 节 | 与"跳过已有行"不同：新数据覆盖旧数据，保证表中保留的是最新获取值 |
| **InsufficientDataError（数据不足异常）** | 分析输入行数低于 `min_rows` 时抛出，防止用不足数据产出统计上无意义的结论 | `src/exceptions.py`，`api.md` 第 10 节 | 不是 Provider 故障——是分析层入口的防御性校验，调用方（Dashboard）应提示"数据不足"而非报错 |
| **全局限流协调器 (GlobalRateLimiter)** | 以底层 SDK 名为粒度的全局共享令牌桶，多个 data_category 共用同一 Provider 时统一限流 | `middleware.py` 单例 | 与"每 Provider 实例独立限流"的区别：实例级限流会在多路并发时放大真实请求量 |
