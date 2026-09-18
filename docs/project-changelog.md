# Project Changelog

## 2026-09-18（协作任务模型超时处理修复）

- 修复协作任务将模型调用超时统一误报为“模型配置失败”的问题；单次模型调用仍保持 60 秒上限，超时会明确记录为“模型响应超过 60 秒，当前调用已停止”。
- 当领域 Agent 已成功读取工具数据、但最终模型汇总超时时，改为基于现有证据生成降级产物，不再只返回“该阶段未完成”的空总结。
- 岗位雷达降级总结最多列出前三个已读取岗位，并保留公司、岗位、综合指数、匹配分、推荐说明及可由候选人技能列表核实的技能缺口；同时明确说明雷达分数不代表录用概率。
- 没有可用工具证据时只报告失败原因并提示重试，不生成未经证实的岗位或候选人结论。
- 更新协作任务提示词：用户明确要求 N 个雷达岗位时，`list_job_captures.limit` 应设为 N，以减少无关上下文和模型延迟。
- 任务步骤、调用轨迹和问题列表继续记录调用耗时、输入/输出字符数、Token 使用情况、预算和脱敏错误；不记录 API Key 或完整供应商错误响应。
- 已结束的历史任务不会被改写；修复仅对新建任务及修复后继续执行的尚未结束任务生效。

涉及文件：`src/job_radar/agent_tasks/graph.py`、`prompts/agent_tasks.txt`、`tests/unit/test_agent_tasks_graph.py`。

验证：Ruff 通过；协作任务图、Agent Tasks API 与产品边界相关测试共 47 项通过。API 已重新启动，`/health/live` 与 `/health/ready` 均返回正常；Web 首页返回 HTTP 200。未为验证额外调用真实付费模型。

## 2026-09-16（受控协作任务首版实现）

- 新增三个领域角色、协调节点、角色工具注册表与全局/角色预算。
- 新增任务、步骤、预览、事件四张表，迁移 `20260916_0020`；提供 `/api/v1/agent-tasks` API 和工作台任务面板。
- PostgreSQL 原生 checkpoint 和 `interrupt()` 支持追问及确认恢复，原面试准备入口也接入；旧记录兼容接续。
- 本地草稿预览使用数据库有效期、任务并发锁、请求幂等键；确认与草稿写入在同一事务完成。
- 增加权限、预算、引用、重启、重复/过期/并发确认及提交后崩溃测试，前端验证显式确认与请求重试。
- 长期记忆与岗位分析仅开放读取；自动外部动作、并行调度和真实模型质量评测未开放。详见 [实施状态](agent-expansion-plan.md)。

验证：Ruff 通过；Pytest 97 项通过；前端 ESLint、TypeScript/Vite 生产构建通过；新增 2 项 Vitest 交互测试通过。真实 PostgreSQL 迁移已到 `20260916_0020`。桌面/窄屏草稿预览使用本地浏览器与模拟任务响应检查，后端流程由真实数据库集成测试验证；未调用真实付费模型。

## 2026-09-16（多 Agent 扩展设计提案，尚未实现）

记录了从面试准备单 Agent 扩展至多 Agent 协作、更多工具和受控本地写入的后续方案，详见 [agent-expansion-plan.md](agent-expansion-plan.md)。

- 协调 Agent 只负责分派和汇总；领域 Agent 只处理单一可验证子任务。
- 工具按 `read`、`local_write`、`external_effect` 分级，模型不能改变工具的效果级别或用户归属。
- 本地写入必须先生成预览，再通过 `interrupt()` 等待确认，并使用幂等键执行。
- 设计使用任务表、事件表与 PostgreSQL checkpointer 分别承担产品状态、审计和图恢复。
- 当前产品仍不启用浏览器控制、自动投递或自动发送消息；这些能力没有被本提案开放。

本条仅为设计和后续里程碑记录，不表示已经新增 Agent、工具、数据库表或 API。

## 2026-09-16（面试准备 Agent 第一版）

本次更新位于 `D:\AI-Job-Radar`（aijob），为现有知识问答增加基于 LangGraph 的面试准备入口。本文记录本轮开发结果；验证状态沿用本轮已执行的检查，不代表已完成部署。

### 一、更新了什么

新增一个围绕“帮我准备某个岗位的面试”工作的 Agent。模型每轮决定调用工具、询问用户或给出最终建议；工具执行结果回到模型，供它决定下一步。

```text
用户输入目标 → decide（模型决策）
                  ├─ execute_tool → 返回工具结果 → decide
                  ├─ ask_user → 保存等待状态 → 用户回复 → decide
                  └─ finish → 检查引用 → 返回建议
```

以上是可能的执行路径，工具顺序由模型决策决定。

| 能力 | 本次实现 |
| --- | --- |
| 读取本地求职信息 | 开放 `list_jobs`、`get_job_detail`、`get_profile`、`search_knowledge` 四个只读工具 |
| 连续决策 | 使用 LangGraph `StateGraph`，执行工具后重新进入决策节点 |
| 询问与继续 | 信息不足时可返回 `waiting_user`；用户回答后，通过 `agent_run_id` 继续同一任务 |
| 保存任务 | 新增数据库表，保存目标、必要对话、工具结果、已选岗位、待答问题、计数和状态 |
| 控制执行范围 | 同一任务累计最多调用工具 6 次；相同工具与参数重复出现时停止执行 |
| 引用检查 | 结束节点中的普通 Python 逻辑检查引用 ID，只保留本次知识检索确实返回的片段 |
| 聊天入口 | 知识问答页增加“面试准备 Agent”按钮；等待时，普通发送用于提交补充回答 |
| 恢复入口 | 打开会话时查询等待中的任务，以便继续回复；跨进程恢复仍待数据库集成测试验证 |

普通问答、简历优化等流程没有整体迁移到 Agent；任务列表、执行轨迹面板和完整任务管理系统留待后续需要时再做。

### 二、修改了什么

下列路径均相对于项目根目录。

| 文件 / 目录 | 类型 | 改动内容 |
| --- | --- | --- |
| `src/job_radar/interview_prep/__init__.py` | 新增 | 面试准备模块入口 |
| `src/job_radar/interview_prep/graph.py` | 新增 | Agent 状态、四个工具适配、决策循环、调用限制与引用检查 |
| `src/job_radar/interview_prep/service.py` | 新增 | 启动、恢复、查询等待任务，以及将 Agent 消息接入会话 |
| `src/job_radar/interview_prep/domain.py` | 新增 | 任务领域数据结构 |
| `src/job_radar/interview_prep/repository.py` | 新增 | 任务读写及按用户、会话查询 |
| `src/job_radar/db/models.py` | 修改 | 增加 `InterviewPrepRunRecord`，对应 `interview_prep_runs` 表 |
| `alembic/versions/20260916_0019_interview_prep_runs.py` | 新增 | 建表和索引迁移，前置版本为 `20260721_0018` |
| `src/job_radar/memory/service.py` | 修改 | 增加 Agent 用户消息与助手回复的保存方法 |
| `prompts/interview_prep_agent.txt` | 新增 | 定义决策输出、工具范围、追问与证据使用规则 |
| `src/job_radar/llm/deterministic.py` | 修改 | 增加确定性决策分支，供 Fake 模型开发与测试使用 |
| `apps/api/routers/rag_interview_prep.py` | 新增 | 启动、恢复、查询等待任务的 API |
| `apps/api/routers/rag_contracts.py` | 修改 | 增加 Agent 请求与响应结构 |
| `apps/api/routers/rag.py` | 修改 | 注册面试准备路由 |
| `apps/api/dependencies.py` | 修改 | 组装 Agent Service、Graph 与工具依赖 |
| `apps/web/src/pages/KnowledgeQaPage.tsx` | 修改 | 增加 Agent 按钮、等待提示、补充回答和等待任务恢复逻辑 |
| `pyproject.toml` | 修改 | 增加 `langgraph>=1.0,<2`；`requirements.txt` 沿用安装当前项目的方式 |
| `tests/unit/test_interview_prep_graph.py` | 新增 | 验证工具循环、暂停后继续、重复调用停止及无效引用过滤 |
| `tests/integration/test_interview_prep_api.py` | 新增 | 验证 API、持久化恢复、顺序重复提交、会话消息及用户范围检查 |
| `README.md`、`docs/architecture.md`、`docs/CLAUDE.md` | 修改 | 同步 Agent 功能、模块结构与开发边界 |

新增接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/v1/rag/interview-prep/start` | 提交目标，创建任务 |
| POST | `/api/v1/rag/interview-prep/{agent_run_id}/resume` | 提交补充回答，继续任务 |
| GET | `/api/v1/rag/interview-prep/waiting?user_id=...&conversation_id=...` | 查询会话中等待回复的任务 |

恢复请求使用 `reply_token` 识别最近一次已保存的回复。当前实现不能据此宣称具备并发请求下的严格幂等保证。

### 三、验证结果与当前限制

| 检查 | 本轮结果 |
| --- | --- |
| 新 Agent 单元测试 | 4 项通过，使用项目 `.venv` 运行 |
| 全部单元测试 | 本轮此前运行结果为 54 项通过，附 1 条依赖弃用警告 |
| 改动文件 Ruff 检查与格式检查 | 通过 |
| 前端 ESLint、TypeScript 与生产构建 | 通过 |
| Python 编译检查 | 通过 |
| Alembic 迁移头检查 | 识别到 `20260916_0019` 为唯一 head |
| 数据库迁移实际执行 | 尚未完成；当时 Docker Desktop 的数据库引擎不可用，连接 PostgreSQL 失败 |
| 新 API 数据库集成测试 | 已编写，尚未执行通过 |
| 浏览器完整交互、真实模型效果 | 尚未完成验收 |

补充说明：

- 当前恢复方式是业务层保存、加载状态，再次调用 LangGraph；尚未接入 LangGraph 原生 `interrupt` 与 checkpointer。
- 状态在一轮图执行结束后保存，不能恢复任意工具执行中途的进程崩溃。
- 调用上限触发时返回固定提示，尚未增加“基于已收集信息生成最终总结”的专门处理。
- 引用检查只确认片段 ID 来自检索结果，不能证明回答中的每个结论都被证据支持。
- Fake 模型测试证明流程可运行，不等于真实模型能稳定选对工具并给出高质量建议。
- 全仓库格式检查曾报告 22 个其他文件的既有格式差异，本次没有扩大范围统一格式化。
- 复跑测试时曾误用系统 Python，并遇到缺少 `pgvector`；改用项目 `.venv` 后，Agent 的 4 项测试通过。后续命令统一使用项目环境。

### 四、下一步要做什么

先完成本版的运行验收，再扩展功能。

#### P0：启动数据库、应用迁移、验证 API

启动 Docker Desktop，确认引擎可用。在项目根目录执行：

```powershell
Set-Location D:\AI-Job-Radar
docker compose up -d postgres
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\python.exe -m pytest tests/integration/test_interview_prep_api.py -q
```

若是新环境，先按 [README 安装说明](../README.md) 安装包含 LangGraph 的项目依赖。集成测试会通过 API 写入测试用户、岗位和会话，应在开发或测试数据库运行。

验收目标：迁移版本到达 `20260916_0019`，集成测试通过；新建应用实例后能读取等待状态，恢复完成后不重复保存同一回复，其他用户不能恢复该任务。

#### P1：在网页跑通一个真实场景

按 [README 启动说明](../README.md#启动) 启动或重启 API 和 Web，然后逐项验收：

1. 准备候选人资料、两个本地岗位和相关知识库资料。
2. 在知识问答输入“帮我准备面试”，点击“面试准备 Agent”。
3. 检查岗位不明确时是否询问用户；补充岗位名称，检查是否继续收集信息并返回建议。
4. 在等待回复时刷新页面，重新打开会话，确认仍能继续任务。
5. 使用真实 Chat 与 Embedding 配置检查工具选择和建议质量，核对引用能否对应实际资料。
6. 检查普通问答、简历优化、岗位分析与模拟面试等原有入口仍正常工作。

#### P2：根据验收结果补齐可靠性

- 检查工具失败、模型格式错误、无岗位、无知识资料等情况，补充清晰的错误提示和必要的重试策略。
- 改进调用达到上限时的回答，使已获得的信息能够形成可用的阶段性总结。
- 检查连续追问时的上下文完整性，以及重复点击、并发恢复和执行中断时的状态一致性。
- 只有需要逐节点恢复或更深入学习 LangGraph 时，再引入原生 checkpointer 与 `interrupt`。
- 本场景稳定后，再考虑执行轨迹展示、开放更多工具或迁移其他问答场景。

学习代码可按此顺序阅读：`graph.py` 中的 `AgentState` → 图的节点与边 → `_decide` / `_execute_tool` → `service.py` 的 `start` / `resume` → 对应单元测试。

## 2026-07-20（模型配置接入后端）

- 新增后端运行时模型配置存储和 OpenAI 兼容 Chat/Embedding Gateway。
- Chat 接入模拟面试评分与报告；Embedding 接入 RAG 入库、查询和 pgvector 检索。
- 设置页改为后端读取、保存、连接测试和 RAG 重向量化，API Key 不再保存在浏览器。
- Chat 与 Embedding 独立配置，真实调用失败不静默回退 Fake。
- 新增答非所问门控，低相关回答不再获得约 31 分的固定基础分。

## 2026-07-20（模拟面试与职位库联动）

- 模拟面试页增加职位库选择和 JD 摘要，开始面试时提交 `job_id`。
- 后端自动将选中 JD 幂等写入 RAG，并结合职责、要求、技术栈、候选人资料和历史薄弱项检索。
- 首题和后续主问题增加明确的公司、岗位、职责与核心要求背景。
- 增加职位联动、JD 索引和前端入口的回归测试。

## 2026-07-20（HR 草稿模块移除）

- 根据用户明确要求，删除 HR 草稿导航、页面、Conversation API、领域层、Service、Repository、Agent 对话技能和相关测试。
- 从知识库文档类型中移除 `hr_summary`。
- 检测到数据库中仍有 29 个会话、44 条消息和 14 个提醒；本次只删除功能模块，保留旧表和数据，未执行不可恢复的删表操作。

## 2026-07-20

### 移除招聘网站自动化

- 删除 Playwright、FakeBrowser、Mock BOSS、Browser API 和浏览器 CLI 命令。
- 产品流程改为手动导入 JD、本地分析和草稿生成，最终投递与消息发送由用户手动完成。

### 修复：恢复模型配置

- 修复自动化清理过程中误删模型设置入口的问题。
- 恢复平台、API Key、Base URL、模型名和本地模型选项。
- 保持 `job-radar-console-settings` 存储键兼容，原浏览器本地配置可继续读取。
- 新增 [变更安全规范](change-safety.md) 和产品边界回归测试。
