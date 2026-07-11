# Changelog (版本更新日志)

All notable changes to this project will be documented in this file. 该文档记录项目的开发进度、功能变更及 Bug 修复历史。

---

## [Unreleased] - 2026-07-11（进行中）

### 📝 Documentation Complete（文档体系完成）
- ✅ `design.md` — 项目定位与目标定义  
- ✅ `api.md` — 精确的接口函数签名契约  
- ✅ `technologyArchitecture.md` — 系统分层架构说明  
- ✅ `developPlan.md` — 按阶段拆解的任务清单 + 验收标准  
- ✅ `glossary.md` — 统一术语表，防止跨 session 理解偏差  
- ✅ `test-plan.md` — Mock/覆盖率/AI self-verify规范
- ✅ `AGENTS.md` — AI coding agent行为规范与禁止事项清单  
- ✅ `.env.example + security.md` — API Key管理与敏感信息保护指南  
- ✅ `deployment.md` — Docker 本地开发 / CI Pipeline说明  

### 🚧 Current Status（当前状态）
- **Phase**: Pre-development (文档体系已完成，代码待实现)  
- **Next Task**: `Task 0.1` — Initialize project structure according to `technologyArchitecture.md`

---

## [Planned Phases] 

以下阶段将在后续开发中逐步完成：

### Phase 0: Project Scaffolding
- [ ] Task 0.1: Init project structure  
- [ ] Task 0.2: Define global exception types  
- [ ] Task 0.3: Unified Schema (pydantic models)  

--- 

**PhaseData Source Abstraction Layer（核心可插拔架构验证）**
```[ ]Task 1:.DataProvider ABC base class [] TaslkSymbol mapping mechanism[]TaskAkShareProvider implementationwith mock tests[]Tas4k YFinance Provider implemetation [] Task5Rate limiter& cache middleware [] TskCircuitBreaker & health check[TaRegistry/ProviderChain w/failover IT
```

--- 

### Phase 2: Sync Layer + Storage
- [ ] Task 2.1: Time alignment utilities (UTC)  
- [ ] Task 2.2: Repository layer implementation  

--- 

### Phase 3: MVP — PCR/VIF Regression
`[]Task 3.:Historical databackfill script[Task3.VItestimplementation [] Tas3PCRegressonmodel

---

##4.PseudoReal-time & Sentiment Analysis
[Taskeeleratn model impementation [ ] Task 2.Minute-level polling mechanism  
- `[TskStrmDashoard basicversion
  
`Phase5DeepAnalysis (RollingCCF)` 
Task 1: Rolling CCF implementation  
TaskkSector resonance visualization [] Ta.ushareProvier fallback


---

## Release Notes Template（未来发布说明模板）  

当项目达到可发布的里程碑时，使用以下格式：  

###VersionX.Y.Z— YYYY-MM-DD`
Features:*New AkShareProvider withfullmockcoverage* PCR/VIF regression model passed validation
  
Bug Fixes:  
- Fixed timezone handling in `time_utils.to_utc()`
  -Improved error messages for missing symbols


Breaking Changes:`TUSHARE_TOKEN env var is now requiredfor TushareProvider

---

> Note:本项目采用纯 AI开发模式，所有代码提交应由AI agent依据`developPlan.md按任务顺序完成。每次 Task完成后在此文档对应阶段打勾.