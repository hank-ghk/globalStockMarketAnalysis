# Global Market Relay Pulse（全球股市接力脉搏）

基于免费公开数据源的量化分析工具，追踪全球金融资产在交易时区上的"情绪传导"机制——用高相关性的免费平替指标（恒生指数、北向资金等）替代昂贵的专业实时数据（A50/CME 期货），通过 PCR/VIF 等统计方法解决多源数据共线性问题，产出可用的隔夜传导预判与背离预警。

> **开发方式说明**：本项目采用**纯 AI 开发**模式——全部代码由 AI 编码 agent（如 Claude Code）依据本仓库文档实现，无人工手写代码环节。文档的完整性和精确度直接决定项目能否顺利推进。

---

## 快速开始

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

首次运行前需检查 `config/data_sources.yaml` 与 `config/symbol_mapping.yaml` 是否已按 [doc/api.md](doc/api.md) 第 3-4 节格式配置好所需标的。

---

## 文档体系

**完整文档索引与阅读顺序见 [doc/README.md](doc/README.md)**，以下为各文档作用速查：

| 文档 | 作用 |
| :--- | :--- |
| [doc/design.md](doc/design.md) | 项目背景、目标、功能范围、核心设计原则 |
| [doc/technologyArchitecture.md](doc/technologyArchitecture.md) | 系统分层架构、目录结构、数据源可插拔设计、存储设计 |
| [doc/api.md](doc/api.md) | 精确的函数签名、数据模型、配置文件格式、异常契约 |
| [doc/developPlan.md](doc/developPlan.md) | 按阶段拆解的任务清单，含验收标准与依赖关系 |
| [doc/AGENTS.md](doc/AGENTS.md) | AI 编码 agent 的行为规范（每次新开发 session 必读） |
| [doc/glossary.md](doc/glossary.md) | 统一术语定义 |
| [doc/test-plan.md](doc/test-plan.md) | 测试分层、Mock 规范、覆盖率要求、验收汇报格式 |
| [doc/CHANGELOG.md](doc/CHANGELOG.md) | 开发进度记录 |
| [doc/security.md](doc/security.md) | 凭证管理、日志脱敏规范 |
| [doc/deployment.md](doc/deployment.md) | 部署与运维指南 |

---

## 项目结构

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
└── doc/                   # 项目文档（见上方文档体系）
```

详细目录结构与模块职责见 [doc/technologyArchitecture.md](doc/technologyArchitecture.md) 第 2 节。
