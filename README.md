# Global Market Relay Pulse（全球股市接力脉搏）

一个基于免费公开数据源的量化分析工具，追踪全球金融资产在交易时区上的"情绪传导"机制——用高相关性的免费平替指标（恒生指数、北向资金等）替代昂贵的专业实时数据（A50/CME 期货），通过 PCR/VIF 等统计方法解决多源数据共线性问题，产出可用的隔夜传导预判与背离预警。

> **开发方式说明**：本项目采用**纯 AI 开发**模式——全部代码由 AI 编码 agent（如 Claude Code）依据本仓库文档实现，无人工手写代码环节。因此本仓库的文档完整性和精确度直接决定项目能否顺利推进，任何改动都应先改文档、再让 agent 按文档实现。

---

## 📚 文档索引

在开始任何开发工作前，请按以下顺序阅读，不要跳过：

| 文档 | 作用 | 谁应该看 |
| :--- | :--- | :--- |
| [`doc/design.md`](doc/design.md) | 项目背景、目标、功能范围、核心设计原则 | 所有人，尤其是想了解"为什么这么做"的人 |
| [`doc/technologyArchitecture.md`](doc/technologyArchitecture.md) | 系统分层架构、目录结构、数据源可插拔设计、存储设计 | 开发前必读，架构层面的"宪法" |
| [`doc/api.md`](doc/api.md) | 精确的函数签名、数据模型、配置文件格式、异常契约 | 实际写代码时逐字对照 |
| [`doc/developPlan.md`](doc/developPlan.md) | 按阶段拆解的任务清单，含验收标准与依赖关系 | 派发任务/推进开发进度时使用 |
| [`doc/AGENTS.md`](doc/AGENTS.md) | AI 编码 agent 的行为规范：分层铁律、验证流程、禁止事项 | 每次新开发 session 必读 |
| [`doc/glossary.md`](doc/glossary.md) | 统一术语定义，防止跨 session 理解偏差 | 遇到术语不确定时查阅 |
| [`doc/test-plan.md`](doc/test-plan.md) | 测试分层、Mock 规范、覆盖率要求、验收汇报格式 | 写测试/验收任务完成情况时使用 |
| [`doc/CHANGELOG.md`](doc/CHANGELOG.md) | 开发进度记录：已完成任务、阶段打勾、版本变更历史 | 查看项目当前进度时查阅 |
| [`doc/security.md`](doc/security.md) | 凭证管理、日志脱敏、数据存储安全规范 | 实现涉及密钥/凭证的代码时必读 |
| [`doc/deployment.md`](doc/deployment.md) | 本地开发、Docker 容器化、CI/CD pipeline 配置 | 部署/运维时查阅 |

**文档权威等级**（冲突时按此顺序裁决，后者服从前者）：
1. 签名/数据结构/配置格式以 `api.md` 为准
2. 架构分层/目录结构/依赖方向以 `technologyArchitecture.md` 为准
3. 业务背景/功能范围/成功标准以 `design.md` 为准
4. `api.md` 与 `technologyArchitecture.md` 冲突时，以 `api.md` 为准（签名是代码的直接输入）；两者与代码不一致时，先修文档、后改代码，不允许代码"悄悄"偏离文档

---

## 🎯 核心设计理念

1. **数据源与业务逻辑解耦**：任何分析代码不直接依赖具体数据源 SDK（AkShare/yfinance等），一律通过统一 `DataProvider` 接口访问，换源/加源只改配置文件，不改业务代码
2. **免费数据的局限用统计方法弥补**：拿不到 A50/CME 官方数据，就用恒指等平替指标 + PCR/VIF 回归解决共线性问题，而不是等一个不存在的完美数据源
3. **单点风险显性化**：北向资金等无免费备源的指标，在数据源健康面板中明确标注，不让用户误信残缺数据
4. **纯 AI 开发要求文档零歧义**：签名、异常、验收标准都写死在文档里，AI agent 不需要靠猜测或口头澄清完成任务

---

## 🏗️ 系统架构一览

```
可视化层 (Streamlit Dashboard / 健康面板)
        ↓
传导分析层 (PCR/VIF 回归 / 加速度模型 / Rolling CCF)
        ↓
采集与时间对齐层 (UTC对齐 / Repository)
        ↓
数据源抽象层 (DataProvider接口 / Registry / Failover / 限流缓存)
        ↓
  AkShareProvider / YFinanceProvider / TushareProvider / ...
```

依赖方向严格单向，详细设计见 `doc/technologyArchitecture.md`。

---

## 📁 项目结构

```
├── config/                # 数据源优先级、符号映射配置
├── src/
│   ├── providers/         # 数据源抽象层（可插拔）
│   ├── sync/              # 采集与时间对齐层
│   ├── storage/           # DuckDB存储
│   ├── analysis/          # PCR/加速度/Rolling CCF 分析模型
│   ├── viz/               # Streamlit可视化
│   └── exceptions.py      # 全局异常定义
├── tests/                 # 单测+集成测试，Provider层禁止依赖真实网络
├── data/                  # DuckDB/Parquet缓存（不入库）
├── scripts/               # 一次性脚本，如历史数据回填
├── doc/                   # 项目文档（见上方文档索引）
├── requirements.txt
└── README.md
```

完整目录结构与各模块职责见 `doc/technologyArchitecture.md` 第2节。

---

## 🚀 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 运行测试（应全部通过，Provider层测试不依赖网络）
pytest tests/ -v

# 3.（可选）回填历史数据到本地DuckDB
python scripts/backfill.py

# 4. 启动Dashboard
streamlit run src/viz/dashboard.py
```

首次运行前需检查 `config/data_sources.yaml` 与 `config/symbol_mapping.yaml` 是否已按 `doc/api.md` 第3-4节格式配置好所需标的。

---

## 🛠️ 技术栈

Python 3.10+ / pandas, numpy, statsmodels（分析） / pydantic（Schema校验） / duckdb（存储） / streamlit（可视化） / akshare, yfinance（数据源，第三阶段追加 tushare） / pytz（时区） / tenacity（重试） / pytest（测试）

完整版本约束见 `doc/technologyArchitecture.md` 第8节。

---

## 🗺️ 开发进度

当前处于阶段划分见 `doc/developPlan.md`：

- [x] 阶段0：项目脚手架与基础设施（Task 0.1-0.3 已完成）
- [x] 阶段1：数据源抽象层（Task 1.1-1.7 已完成，可插拔架构验证通过）
- [x] 阶段2：采集与时间对齐层 + 存储（Task 2.1-2.2 已完成）
- [x] 阶段3：MVP —— 数据验证与基础回归（Task 3.1-3.3 已完成）
- [x] 阶段4：伪实时化与情绪量化（Task 4.1-4.4 已完成）
- [x] 阶段5：深度分析与动态监测（Task 5.1-5.3 已完成）

每个阶段完成后对照 `doc/design.md` 第8节的项目级成功标准打勾。任务级完成状态以 `doc/CHANGELOG.md` 为准。

---

## ⚠️ 明确不做的事

- 不对接付费实时行情（A50/CME官方数据），仅预留架构扩展点
- 不做实盘交易执行，仅分析与预警
- 不做移动端适配，仅本地 Web Dashboard
- 不追求tick级真实时，30-60秒轮询的"伪实时"即满足需求

完整范围说明见 `doc/design.md` 第4-5节。

---

## 🤝 给 AI 编码 Agent 的一句话提示

开始任何任务前，请先读 `doc/AGENTS.md`。简而言之：**签名以 `api.md` 为准，分层以 `technologyArchitecture.md` 为准，任务以 `developPlan.md` 为准，遇到歧义先问不要猜，测试必须真实跑过再汇报完成。**
