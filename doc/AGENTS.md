# AGENTS.md

> 本文件是 AI 编码 agent（Claude Code 等）在本仓库工作时必须遵守的行为规范。每次新 session 开始时，视为"失忆重启"，本文件是唯一保证行为一致性的依据——不要假设自己"记得"之前的对话内容或约定。

---

## 1. 文档阅读顺序

开始任何任务前，按以下顺序确认上下文，不要跳过：

1. `developPlan.md` —— 找到当前要做的 Task 编号，确认其"输入/产出/验收标准/依赖"
2. 若涉及架构分层问题 → 查 `technologyArchitecture.md`
3. 若涉及函数签名/数据结构 → 查 `api.md`（**签名以此文件为准，不要自行发挥**）
4. 若涉及业务背景/为什么这么设计 → 查 `design.md`
5. 若遇到术语不确定含义 → 查 `glossary.md`
6. 若要写测试 → 查 `test-plan.md`

如果任务描述与文档冲突，或文档中存在歧义，**先停下来提问，不要自行假设后继续写代码**。文档缺陷本身也是需要被指出和修复的问题。

---

## 2. 架构铁律（不可违反）

这些规则在 `technologyArchitecture.md` 中已定义，此处重复强调，因为这是最容易被"顺手"违反的地方：

- **依赖方向单向**：`viz/` 只能依赖 `analysis/`；`analysis/` 只能依赖 `sync/`；`sync/` 只能依赖 `providers/`。**严禁反向或跨层依赖**（如 `analysis/` 里出现 `import streamlit`，或 `viz/` 里出现 `import akshare`）。
- **数据源隔离**：除 `src/providers/*_provider.py` 内部之外，任何文件不允许 `import akshare` / `import yfinance` / `import tushare`。业务代码只能通过 `src/sync/repository.py` 暴露的函数获取数据。
- **时区强制 UTC**：`src/providers/` 与 `src/sync/` 中任何写入 DuckDB 或跨层传递的 `datetime`，必须是带 `tzinfo` 的 UTC 时间。裸调用 `datetime.now()`（不经过 `pytz`）视为 bug。仅 `src/viz/` 层允许转换为本地时区用于展示。
- **异常不可静默吞掉**：禁止 `except Exception: pass` 或等价写法。所有异常需按 `api.md` 第10节的异常契约处理（记录日志、按规则触发fallback或上抛）。
- **Schema 唯一性**：跨模块传递行情数据只能用 `OHLCVRecord` / `SentimentRecord`（或转换后的标准列名 DataFrame），不允许在某个模块里自造一个临时字典结构图省事。

---

## 3. 开发流程

对于每个任务：

1. **实现前**：确认 `developPlan.md` 中该任务的依赖任务是否已完成（检查对应文件是否存在、对应测试是否通过）。依赖未完成时，先完成依赖任务或明确告知用户当前任务被阻塞。
2. **实现中**：优先编写测试用例（哪怕是先写空断言的骨架），再实现功能——尤其是 `providers/` 层，必须先有 mock fixture 再写 Provider 实现，禁止用真实网络请求跑通就算完成。
3. **实现后**：逐条对照该任务在 `developPlan.md` 中的"验收标准"自查，明确列出每项通过/未通过。**不允许只说"已完成"而不列验收结果。**

---

## 4. 验证命令（每次改动后必须执行）

```bash
# 运行全部测试
pytest tests/ -v

# 若项目启用类型检查
mypy src/

# 若项目启用lint
ruff check src/
```

以上命令任一失败，任务不得标记为完成。若因环境限制无法执行（如CI环境无网络），需在回复中明确说明"跳过原因"，而不是假装通过。

---

## 5. 测试规范速览（详见 test-plan.md）

- `providers/` 层测试**禁止依赖真实网络请求**，一律使用 `tests/fixtures/` 下的 mock 数据
- 新增 Provider 实现时，必须同步在 `tests/fixtures/` 补充对应的 mock 响应样本
- 涉及故障转移、缓存命中等跨模块行为的测试，属于集成测试，放在对应目录下并在测试名中体现（如 `test_failover_integration.py`）

---

## 6. Git 提交规范（若由 agent 自行提交）

- 每个 `developPlan.md` 中的 Task 对应一次提交，不要把多个 Task 合并成一次大提交
- Commit message 格式：`[Task X.X] 简要描述`，例如 `[Task 1.3] Implement AkShareProvider with mock tests`
- 提交前必须确保第4节的验证命令全部通过

---

## 7. 遇到不确定情况时的处理原则

- **文档没写清楚** → 提问，不要猜
- **测试与需求冲突** → 以 `api.md` / `technologyArchitecture.md` 的书面定义为准，不以"我觉得这样更合理"为准；若确实发现文档有问题，指出问题并建议修改，而不是绕开文档直接改代码
- **免费数据源返回数据异常**（如北向资金接口返回空）→ 不要静默填充默认值或跳过，按 `api.md` 异常契约抛出 `DataValidationError`，交由上层fallback机制处理
- **为了让测试通过而弱化断言** → 严格禁止。测试的意义是暴露问题，弱化断言等于自欺欺人

---

## 8. 禁止事项清单

- ❌ 在 `analysis/` 或 `viz/` 层直接 import 具体数据源 SDK
- ❌ 用 `except Exception: pass` 吞掉异常
- ❌ 写入DuckDB或跨层传递不带时区的 `datetime`
- ❌ 自造临时数据结构代替 `OHLCVRecord`/`SentimentRecord`
- ❌ Provider层单测依赖真实网络请求
- ❌ 未列验收标准结果就声称任务完成
- ❌ 遇到文档歧义时自行假设并静默处理
- ❌ 在 `analysis/` / `viz/` / `sync/` 层把 `source` 字段用于任何业务计算（如按来源加权、分组统计）——`source` 仅允许用于溯源展示与排查，见 `glossary.md` 对应条目

## 9. 提交前自检清单（每次改动后逐项确认）

- [ ] `grep -rn "import akshare\|import yfinance\|import tushare" src/analysis/ src/viz/ src/sync/` 无输出（数据源隔离）
- [ ] `grep -rn "\.source\b" src/analysis/ src/viz/` 无输出（source 不参与业务计算）
- [ ] `grep -rn "datetime.now()" src/` 无裸调用（时区强制 UTC，需经 pytz）
- [ ] `grep -rn "except Exception" src/` 无裸吞异常（须按 api.md 第10节异常契约处理）
- [ ] `grep -rn '"1d"\|"1m"' src/` 中无裸字符串频率（须用 `Freq` 枚举）
