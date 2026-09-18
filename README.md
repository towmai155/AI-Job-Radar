# AI Job Radar

本地优先、可解释、可审计的 AI 求职准备工作台。

AI Job Radar 将浏览器中看到的岗位保存到本地，基于候选人资料生成可解释的准备优先级，并把真实 JD 继续用于岗位分析、简历优化、知识检索、模拟面试和受控协作 Agent。

> 本项目不是招聘网站自动化工具。它不会自动登录、投递、点击沟通、发送消息，也不会处理或绕过验证码。所有外部招聘网站操作都由用户完成。

## 工作流程

```text
招聘网站当前页面
      │ 用户主动捕获 / 启动有限扫描
      ▼
浏览器插件 ──► FastAPI ──► 岗位清洗、去重与可解释评分
                                 │
                    ┌────────────┴────────────┐
                    ▼                         ▼
                岗位雷达                  本地职位库
                    │                         │
                    └────► 分析 / 简历 / 面试 / Agent
                                      │
                                      ▼
                           PostgreSQL + pgvector
```

典型使用顺序：

1. 在设置页填写一个 UUID，并维护候选人资料。
2. 通过 Chrome/Edge 插件捕获岗位，或主动扫描当前搜索结果页。
3. 在岗位雷达按综合指数查看、筛选和维护岗位状态。
4. 对感兴趣的岗位执行深度分析、定向简历优化或 hybrid 模拟面试。
5. 在协作任务中让 Agent 读取雷达岗位、职位详情、资料和知识库，生成准备计划。

## 已实现能力

| 模块 | 当前能力 |
| --- | --- |
| 岗位捕获 | 捕获当前岗位；用户启动后有限扫描当前搜索结果页；规范化 JD、去重并同步写入本地职位库 |
| 岗位雷达 | 查看匹配分、HR 活跃度、综合指数、技能命中和缺口；支持推荐、已联系、忽略与删除 |
| 候选人资料 | 保存目标岗位、目标城市、技能、经验关键词和可用时间 |
| 职位库 | 保存真实 JD、职责、要求、来源链接，并作为后续分析和面试的统一职位上下文 |
| 岗位深度分析 | 基于 JD 和候选人资料生成优势、缺口、自我介绍、简历建议和面试重点 |
| 简历优化 | 读取知识库中明确标记的简历文档，生成证据约束的 JD 定向改写建议，不覆盖原简历 |
| 混合 RAG | jieba/BM25 + 512 维向量检索 + RRF 融合，答案返回实际引用片段 |
| 记忆 | 持久化会话、上下文摘要和用户可查看/删除的长期记忆 |
| 模拟面试 | 绑定本地职位，使用 hybrid 出题、逐题回答、结构化评分和复盘 |
| 协作 Agent | 三个领域角色串行协作，支持只读工具、受控本地写入、人工确认、预算、恢复和可观测性 |
| 模型设置 | 在 Web 中分别配置 Chat 与 Embedding Provider，密钥仅保存在本机忽略目录 |

## 岗位评分如何计算

岗位雷达评分是确定性的本地规则，不调用大模型，也不代表录用概率。

候选人资料由用户在设置页维护，它是结构化求职画像，不等于完整简历：

- `target_roles`：目标岗位
- `target_cities`：目标城市
- `skills`：已有技能
- `experience_keywords`：经历关键词
- `availability`：可用时间

匹配分按当前有数据的维度归一化计算：

| 维度 | 权重 |
| --- | ---: |
| 技能覆盖 | 55 |
| 目标岗位 | 20 |
| 经历关键词 | 15 |
| 城市 | 10 |

技能覆盖率较低时会触发上限，避免其他维度掩盖核心技能缺口：

- 覆盖率 `< 20%`：最高 45
- 覆盖率 `< 40%`：最高 60
- 覆盖率 `< 60%`：最高 75

当页面能可靠识别 HR 活跃状态时：

```text
综合指数 = 匹配分 × 0.8 + HR 活跃分 × 0.2
```

无法可靠识别 HR 活跃状态时，综合指数等于匹配分。所有分数只用于安排准备顺序。

## 浏览器插件

插件位于 [`extension/`](extension/)，兼容 Chrome 和 Edge 的 Manifest V3 扩展机制。

### 支持的操作

- 捕获当前已展示的岗位详情并评分。
- 每轮最多扫描当前结果页的 10 个岗位。
- 岗位之间随机等待 1.5～3 秒。
- 按“用户 UUID + 规范化搜索页 URL”保存进度。
- 支持暂停、停止、继续和重置。
- 连续解析失败 3 次，或检测到登录、安全验证、限流时自动暂停。
- DOM 中的薪资或公司名被字体混淆时，仅截取当前可见字段的小区域进行本机 OCR。

OCR 截图不会落盘，也不会发送到外部 OCR 服务。识别结果未通过薪资或公司字段校验时，系统不会把它当作可靠值保存。

详细安装和操作说明见 [`extension/README.md`](extension/README.md)。

## 协作 Agent

协作任务使用三个有边界的领域角色：

- `interview_prep`：岗位重点、练习计划和逐题模拟面试。
- `resume_evidence`：经历证据、岗位分析、简历优化和能力缺口。
- `application_planner`：本地投递准备清单和草稿。

Agent 可以读取岗位雷达、职位详情、候选人资料、知识库、历史分析和面试报告。岗位分析保存与本地投递草稿必须先生成预览，再由用户确认；系统没有注册自动投递或外发消息工具。

运行边界：

- 全任务最多 12 次工具调用，每个角色最多 4 次受角色预算约束的工具调用。
- 模型决策最多 24 次，失败预算 3 次，累计活动时间最多 300 秒。
- 单次模型调用最多 60 秒；超时时记录明确原因，并尽可能根据已取得证据生成降级总结。
- 任务状态、步骤、事件和 LangGraph checkpoint 保存到 PostgreSQL，可在刷新或服务重启后恢复。
- 前端展示模型/工具耗时、输入与输出字符数，以及供应商返回的输入、输出和总 Token。

## 技术栈

| 层 | 技术 |
| --- | --- |
| Web | React 19、TypeScript、Vite 6、Tailwind CSS 4 |
| API | Python 3.11、FastAPI、Pydantic |
| Agent | LangGraph、PostgreSQL checkpoint、人工中断与确认 |
| 数据 | PostgreSQL 16、pgvector、SQLAlchemy Async、Alembic |
| RAG | jieba、BM25、pgvector、RRF、pypdf、RapidOCR |
| 模型接入 | OpenAI-compatible HTTP gateway、独立 Chat/Embedding 配置 |
| 质量 | Pytest、Ruff、Vitest、ESLint、TypeScript Build |

## 快速开始

以下命令以 Windows PowerShell 为例。

### 环境要求

- Python 3.11
- Node.js 20+
- Docker Desktop，或可访问的 PostgreSQL 16 + pgvector

### 1. 安装后端依赖

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

默认数据库连接：

```text
postgresql+asyncpg://job_radar:change-me@localhost:5432/job_radar
```

如果修改了 Docker 中的 `POSTGRES_PASSWORD`，请同步修改 `.env` 的 `JOB_RADAR_DATABASE_URL`。

### 2. 安装前端依赖

```powershell
Set-Location apps\web
npm.cmd install
Set-Location ..\..
```

### 3. 启动数据库并迁移

```powershell
docker compose up -d postgres
.\.venv\Scripts\alembic.exe upgrade head
```

### 4. 启动 API

```powershell
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload --host 127.0.0.1 --port 8000
```

### 5. 启动 Web

另开一个 PowerShell 窗口：

```powershell
Set-Location apps\web
npm.cmd run dev
```

服务地址：

- Web：<http://127.0.0.1:5173>
- OpenAPI：<http://127.0.0.1:8000/docs>
- 存活检查：<http://127.0.0.1:8000/health/live>
- 依赖检查：<http://127.0.0.1:8000/health/ready>

### 6. 初始化用户并加载插件

1. 打开 Web 的“设置”。
2. 使用默认演示 UUID，或填写一个合法 UUID；普通名称不是有效用户 ID。
3. 至少填写一个目标岗位，并补充城市、技能和经历关键词。
4. 打开 `chrome://extensions` 或 `edge://extensions`。
5. 开启开发者模式，选择“加载已解压的扩展程序”。
6. 选择项目根目录下的 `extension/`。
7. 将同一个用户 UUID 填入插件，然后打开岗位详情页进行捕获。

岗位评分依赖候选人资料；资料不存在时，捕获 API 会提示先完成设置。

## 模型配置

首次启动默认使用 `fake` Chat 和 Embedding Provider，适合离线开发与测试。需要真实模型时，在 Web“设置”页面分别配置 Chat 和 Embedding，保存后立即生效，无需重启 API。

Chat Provider 支持：

- DeepSeek、OpenAI、OpenRouter
- DashScope、Moonshot、智谱、硅基流动、MiniMax
- Ollama
- 自定义 OpenAI 兼容接口

Embedding Provider 支持 DashScope、智谱、硅基流动、OpenAI、OpenRouter、Ollama 和自定义兼容接口。

注意：

- API Key 仅写入 `storage/model_settings.json`，该目录不进入 Git。
- 设置读取接口只返回是否已配置密钥，不返回密钥明文。
- pgvector 当前固定使用 512 维向量。
- 更换 Embedding 模型后，需要在设置页执行“重建 RAG 向量”。
- 真实 Provider 失败时不会静默回退到 Fake。

## 知识库与记忆边界

知识库支持 Markdown、纯文本和 PDF。PDF 文字层直接解析，扫描页或内嵌图片可使用本机 OCR。上传文件保存在：

```text
storage/knowledge_uploads/<用户 UUID>/
```

系统明确区分三类上下文：

- 知识证据：技术事实、数字和外部知识必须来自 RAG 引用。
- 长期记忆：只保存用户确认的目标、技能、偏好和个人约束。
- 对话摘要：只用于理解上下文和指代，不能替代事实证据。

默认保留最近 10 条未压缩消息，16 条时触发压缩；摘要最多 3000 字符，总上下文最多 8000 字符。这些参数可以通过 `.env` 中的 `JOB_RADAR_CONTEXT_*` 修改。

## 项目结构

```text
apps/
  api/                    FastAPI 入口、路由和依赖组合
  web/                    React Web 控制台
extension/                Chrome/Edge 岗位捕获插件
src/job_radar/
  agent_tasks/            多角色协作任务、预算、确认和恢复
  applications/           本地投递草稿
  db/                     ORM、会话、健康检查和 Unit of Work
  interviews/             模拟面试会话、评分与复盘
  interview_prep/         独立面试准备 Agent
  job_analyses/           岗位深度分析
  job_captures/           捕获规范化、OCR、评分、去重与状态
  jobs/                   本地职位库
  llm/                    运行时模型网关、设置和预算
  memory/                 会话、长期记忆和上下文压缩
  profiles/               候选人资料
  rag/                    文档、分块、混合检索和证据问答
  resume_optimization/    证据约束的简历优化
alembic/versions/         数据库迁移
prompts/                  模型 Prompt
scripts/                  演示数据与维护脚本
tests/                    单元、集成和端到端测试
```

更多文档：

- [`docs/architecture.md`](docs/architecture.md)：当前架构与模块边界
- [`docs/agent-expansion-plan.md`](docs/agent-expansion-plan.md)：协作 Agent 设计与实施状态
- [`docs/change-safety.md`](docs/change-safety.md)：变更安全规范
- [`docs/project-changelog.md`](docs/project-changelog.md)：项目更新记录

## 演示数据

API 启动后可重复执行：

```powershell
# 基础演示数据
.\.venv\Scripts\python.exe scripts\seed_demo.py

# 内置模拟面试题
.\.venv\Scripts\python.exe scripts\seed_interview_questions.py

# 第三方 MIT 面试知识种子
.\.venv\Scripts\python.exe scripts\seed_boos_ai_knowledge.py --user-id <UUID>
```

## 测试

后端：

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q
```

前端：

```powershell
Set-Location apps\web
npm.cmd run lint
npm.cmd run test
npm.cmd run build
```

浏览器插件静态检查：

```powershell
Get-ChildItem extension\*.js | ForEach-Object { node --check $_.FullName }
Get-Content -Raw extension\manifest.json | ConvertFrom-Json | Out-Null
```

RAG 离线评估入口位于 [`evals/rag/`](evals/rag/) 和 [`evals/ragas/`](evals/ragas/)。

## 数据与安全

- `.env`、`storage/`、`logs/`、上传文件和模型密钥不会提交到 Git。
- 职位、知识文档、对话、记忆和任务均按用户 UUID 隔离。
- 浏览器插件只使用 `activeTab`、`scripting`、`storage` 和本机 API 权限。
- 插件不读取登录凭据，不调用招聘平台私有接口，不处理验证码。
- “推荐”“已联系”“忽略”都是本地状态，不会触发招聘网站操作。
- 草稿批准和岗位分析保存都属于本地写入，不代表已经投递或外发。
- 模型和工具错误会脱敏记录；日志不会保存 API Key 或完整供应商错误响应。

## 当前边界

项目适合用于个人求职准备、岗位整理和面试训练，但不提供：

- 招聘网站自动登录或后台持续爬取
- 跨页面无限扫描
- 自动投递、自动沟通或自动发送消息
- 验证码识别、处理或规避
- 将雷达分数解释为录用概率

这些限制是产品边界，不是待开启的隐藏功能。
