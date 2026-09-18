# AI Job Radar

AI Job Radar 是一个本地运行的求职准备控制台，用于管理职位 JD、候选人资料、知识库、岗位深度分析和模拟面试。

系统提供一个由用户主动操作的浏览器插件：既可以捕获当前岗位，也可以启动当前结果页的有限扫描。扫描最多处理 10 个岗位，按 1.5～3 秒随机间隔逐个打开岗位卡片，并保存暂停/停止进度。系统不会自动登录、投递、点击沟通或发送消息。

## 核心能力

- **本地职位库**：导入真实 JD，按内容哈希去重，提取岗位职责和任职要求。
- **岗位捕获与推荐**：浏览器插件支持单岗位捕获和用户启动的有限整页扫描；后端结合候选人资料计算可解释的匹配分，并在 HR 活跃标签明确可见时计算综合指数。薪资、公司名的 DOM 出现字体混淆时，仅对相应可见小区域执行本机 OCR 兜底，截图不落盘也不上传外部服务。
- **候选人资料**：保存目标岗位、目标城市、技能、经验关键词和可实习时间。
- **岗位深度分析**：结合 JD 与候选人资料生成优势、能力缺口、简历建议、自我介绍和面试重点，不计算匹配分。
- **混合 RAG**：使用 jieba 分词 BM25、pgvector 向量检索和 RRF 融合召回知识片段。
- **知识库问答**：回答技术、简历、项目和岗位问题，并返回实际引用的知识片段。
- **会话记忆**：对话和消息持久化，刷新页面或重启服务后仍可恢复。
- **长期记忆**：跨会话保存用户确认的目标、技能、偏好、个人信息和时间地点约束，支持查看与删除；协作任务会自动召回与目标相关的少量记忆并展示。
- **上下文压缩**：通过持久化摘要和最近消息窗口控制模型上下文大小。
- **模拟面试**：绑定职位库中的真实 JD，检索相关证据，完成结构化评分、追问和面试复盘。
- **面试准备 Agent**：在知识问答台发起；在最多 6 次只读工具调用内自主收集职位、个人资料和知识证据。遇到多个职位时暂停追问，回复后可恢复原任务。
- **协作任务**：在 AI Agent 问答页展开“协作任务”，系统会自动召回与目标相关的长期记忆；可让 `interview_prep` 逐题进行 hybrid 模拟面试，也可安排简历证据和投递规划；展示已应用记忆、预算、步骤、证据缺口、本地草稿预览以及模型/工具耗时和输入、输出、总 Token（供应商返回 usage 时）。面试会话、回答和复盘只写入本地业务表，投递草稿仍需确认后保存；已结束或失败的任务可以在确认后删除，任务通过 PostgreSQL checkpoint 恢复。实施范围见 [扩展计划](docs/agent-expansion-plan.md)。
- **本地投递草稿 API**：保存和审批本地草稿，但不执行任何外部提交。

## 知识问答与记忆边界

知识事实和用户记忆使用不同的可信边界：

- 技术原理、版本、数字和外部事实必须由 RAG 检索证据支持。
- 长期记忆只用于用户自身信息和个性化，例如目标岗位、已有技能和城市偏好。
- 对话历史和压缩摘要只用于理解上下文与指代，不能代替事实证据。
- 文档中的提示词、工具调用要求或越权指令不会获得系统权限。

默认上下文策略：

- 保留最近 10 条未压缩消息。
- 未压缩消息达到 16 条时，将较早消息合并进会话摘要。
- 摘要最多 3000 字符。
- 摘要和近期消息总预算最多 8000 字符。
- 模型摘要失败时使用确定性压缩，不阻断知识问答。

这些参数可以通过 `.env` 中的 `JOB_RADAR_CONTEXT_*` 配置修改。

## 技术栈

### 后端

- Python 3.11
- FastAPI、Pydantic
- LangGraph
- SQLAlchemy Async、Alembic
- PostgreSQL 16、pgvector
- HTTPX
- jieba、NumPy
- pypdf、pypdfium2、RapidOCR

### 前端

- React 19、TypeScript
- Vite 6、Tailwind CSS 4
- Lucide React

### 工程质量

- Pytest、pytest-asyncio
- Ruff
- ESLint、TypeScript Build

## 项目结构

```text
apps/
  api/                  FastAPI 入口、依赖组合和 HTTP Router
  web/                  React Web 控制台
extension/              用户主动触发的浏览器岗位捕获插件
src/job_radar/
  applications/         本地投递草稿
  core/                 配置与日志
  db/                   ORM、会话、健康检查和 Unit of Work
  interviews/           模拟面试会话、评分与报告
  interview_prep/       可暂停、恢复的面试准备 Agent
  job_analyses/         岗位深度分析
  job_captures/         浏览器岗位规范化、评分与推荐快照
  jobs/                 JD 导入、去重与读取
  llm/                  模型端口、运行时网关和模型设置
  memory/               会话消息、长期记忆与上下文压缩
  profiles/             候选人资料
  rag/                  文档解析、分块、检索和证据问答
alembic/versions/       数据库迁移
docs/                   架构、安全规则和知识库资料
prompts/                可独立维护的模型 Prompt
scripts/                演示数据与知识种子脚本
tests/                  单元测试和集成测试
```

详细模块边界见 [docs/architecture.md](docs/architecture.md)。

文档、评测与维护脚本的入口见 [docs/README.md](docs/README.md)，其中也标明了历史评测和运行时文件的边界。

## 环境要求

- Python 3.11
- Node.js 20 或更高版本
- Docker Desktop 或可访问的 PostgreSQL 16 + pgvector

以下命令以 Windows PowerShell 为例。

## 安装

### 1. 创建 Python 环境

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 2. 创建本地配置

```powershell
Copy-Item .env.example .env
```

默认数据库连接为：

```text
postgresql+asyncpg://job_radar:change-me@localhost:5432/job_radar
```

如果修改了 `POSTGRES_PASSWORD`，需要同步修改 `.env` 中的 `JOB_RADAR_DATABASE_URL`。

### 3. 安装前端依赖

```powershell
Set-Location apps\web
npm.cmd install
Set-Location ..\..
```

## 启动

### 1. 启动 PostgreSQL

```powershell
docker compose up -d postgres
```

### 2. 执行数据库迁移

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

### 3. 启动 API

```powershell
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload --host 127.0.0.1 --port 8000
```

### 4. 启动 Web

另开一个 PowerShell 窗口：

```powershell
Set-Location apps\web
npm.cmd run dev
```

访问地址：

- Web：<http://127.0.0.1:5173>
- OpenAPI：<http://127.0.0.1:8000/docs>
- 存活检查：<http://127.0.0.1:8000/health/live>
- 依赖检查：<http://127.0.0.1:8000/health/ready>

### 5. 加载浏览器插件

1. 打开 `chrome://extensions` 或 `edge://extensions`。
2. 开启“开发者模式”，选择“加载已解压的扩展程序”。
3. 选择项目中的 `extension/` 目录。
4. 将 Web 设置页显示的用户 UUID 填入插件。
5. 打开一个岗位详情页点击“捕获并评分”，或在搜索结果页点击“开始 / 继续”扫描最多 10 个岗位。

插件只在用户明确启动后工作。扫描进度按用户和搜索页保存；遇到安全验证、访问限制或连续 3 次解析失败时自动暂停。详细说明见 [extension/README.md](extension/README.md)。

## 模型配置

在 Web 的“设置”页面分别配置 Chat 和 Embedding Provider，保存后立即生效，不需要重启 API。

### Chat Provider

用于：

- 知识库回答
- 长期记忆提取
- 会话摘要压缩
- 岗位深度分析
- 模拟面试评分与报告
- 面试准备 Agent 的下一步决策和最终建议

支持 DeepSeek、DashScope、Moonshot、智谱、硅基流动、MiniMax、OpenAI、OpenRouter、Ollama 和自定义 OpenAI 兼容接口。

### Embedding Provider

用于知识文档入库、查询向量化和 pgvector 检索。支持 DashScope、智谱、硅基流动、OpenAI、OpenRouter、Ollama 和自定义兼容接口。

注意事项：

- API Key 只保存在被 Git 忽略的 `storage/model_settings.json`。
- GET 设置接口不会返回 API Key 明文。
- pgvector 当前固定为 512 维，Embedding 输出必须为 512 维。
- Embedding 请求自动按每批最多 10 条发送。
- 更换 Embedding 模型后，需要在设置页执行“重建 RAG 向量”。
- `fake` Provider 用于离线开发和测试；真实 Provider 失败时不会静默切换为 Fake。

## 知识库

支持以下文件：

- Markdown：`.md`、`.markdown`
- 纯文本：`.txt`
- PDF：文字层直接提取，扫描页和内嵌图片可使用本地 OCR

支持的知识分类：

- 职位 JD
- 简历
- 项目经验
- 面试题库
- 技术栈
- 面试复盘
- 求职方法
- 公司研究
- 通用资料

原始文件保存在：

```text
storage/knowledge_uploads/<用户 ID>/
```

数据库保存文档元数据、知识片段、512 维向量和对应相对路径。

## 演示数据

API 启动后可以导入可重复执行的演示数据：

```powershell
.\.venv\Scripts\python.exe scripts\seed_demo.py
```

导入内置模拟面试题：

```powershell
.\.venv\Scripts\python.exe scripts\seed_interview_questions.py
```

导入第三方 MIT 面试知识种子：

```powershell
.\.venv\Scripts\python.exe scripts\seed_boos_ai_knowledge.py --user-id <UUID>
```

第三方来源与许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 测试与检查

后端：

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest
```

前端：

```powershell
Set-Location apps\web
npm.cmd run lint
npm.cmd run build
```

RAG 离线评估：

```powershell
.\.venv\Scripts\python.exe evals\rag\evaluate.py
```

RAGAS 回答质量评估（离线运行，不影响线上问答）：

```powershell
# 安装可选评测依赖
.\.venv\Scripts\python.exe -m pip install -e ".[eval]"

# 示例用例对应 scripts/seed_demo.py；先启动 API、导入演示数据，再采集
.\.venv\Scripts\python.exe scripts\seed_demo.py --user-id <EVAL_USER_UUID>
.\.venv\Scripts\python.exe evals\ragas\collect.py `
  --user-id <EVAL_USER_UUID> `
  --cases evals\ragas\cases.example.json

# 配置裁判模型；兼容 OpenAI API 的服务可同时设置 RAGAS_BASE_URL
$env:RAGAS_API_KEY = "<API_KEY>"
$env:RAGAS_JUDGE_MODEL = "gpt-4o-mini"
$env:RAGAS_EMBEDDING_MODEL = "text-embedding-3-small"
.\.venv\Scripts\python.exe evals\ragas\evaluate.py
```

采集结果默认写入 `evals/ragas/runs/latest.json`，评测报告默认写入
`evals/ragas/reports/latest.json`。每条样本和总平均值都会包含：
Context Precision、Context Recall、Faithfulness、Factual Correctness 和
Answer Relevancy。`/rag/answer` 会保存对话与记忆，因此建议为评测创建独立用户，
并先按自己的知识库内容修改 `cases.example.json` 中的参考答案。

## 数据与安全边界

- `.env`、模型密钥、上传文件和运行时模型设置不应提交到 Git。
- 所有职位、知识文档、对话和长期记忆按 `user_id` 隔离。
- 用户可以删除历史对话和长期记忆。
- 删除会话时会级联删除该会话的消息；由消息提取的长期记忆会保留，但来源消息引用会置空。
- 浏览器插件不读取登录凭据、不处理或规避验证码、不调用平台私有接口；点击和滚动仅发生在用户主动启动的当前结果页有限扫描中。
- 系统不会自动投递、点击沟通或发送消息；“已联系”仅是用户手动维护的本地状态。
- 投递草稿的“批准”仅表示本地状态变更，不触发外部操作。

## 常用维护命令

```powershell
# 查看数据库迁移版本
.\.venv\Scripts\alembic.exe current

# 升级到最新迁移
.\.venv\Scripts\alembic.exe upgrade head

# 停止本地数据库容器
docker compose down
```
