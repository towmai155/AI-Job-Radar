# AI Job Radar 架构

## 架构形态

项目采用模块化单体：React Web 与 CLI 只调用 FastAPI；FastAPI 负责组合应用服务；领域模块通过 SQLAlchemy Unit of Work 访问 PostgreSQL 与 pgvector。模型调用统一经过运行时模型网关。

## 当前产品边界

- 职位库：手动导入 JD、内容去重、职责与任职要求提取。
- 候选人资料：目标岗位、城市、技能、项目关键词与可用时间。
- 岗位深度分析：仅依据 JD 和候选人资料生成定性准备建议，不计算匹配分。
- 知识库：文档解析、分块、BM25、向量检索、RRF 融合和证据问答。
- 记忆系统：持久化会话消息，并保存用户可查看、可删除的跨会话长期记忆。
- 模拟面试：绑定职位、检索知识证据、结构化评分和复盘入库。
- 面试准备 Agent：只允许读取职位列表、职位详情、候选人资料和本地知识；模型根据工具结果决定继续读取、追问用户或完成建议。运行状态和等待问题持久化，可在服务重启后恢复。
- 投递草稿：保留为 API 能力，不执行外部提交。

系统不包含浏览器控制、联网找岗、自动投递或自动消息发送。面试准备 Agent 不注册外部动作工具。

## 依赖方向

```text
apps/web + apps/cli
        ↓ HTTP
apps/api/routers → apps/api/dependencies
        ↓
job_radar/<feature>/service
        ↓
job_radar/<feature>/repository → db/models + UnitOfWork

feature services → llm ports / rag service
llm runtime → provider HTTP adapters
```

API Router 只处理 HTTP 校验与响应转换；Service 负责用例；Repository 负责数据库映射；ORM 对象不得暴露到 API。

## 模块职责

| 模块 | 职责 |
| --- | --- |
| `profiles` | 候选人资料 |
| `jobs` | JD 导入、去重与读取 |
| `job_analyses` | 岗位深度分析生成与版本保存 |
| `rag` | 文档、检索、证据问答与评估 |
| `memory` | 知识问答会话、消息与长期用户记忆 |
| `interviews` | 面试会话、评分、报告与复盘 |
| `interview_prep` | 有调用上限、可暂停恢复的面试准备 Agent |
| `applications` | 本地投递草稿 API |
| `llm` | 模型端口、设置、离线模型与运行时网关 |
| `db` | ORM、会话、健康检查与事务边界 |

## 稳定性约束

- RAG HTTP 契约集中在 `apps/api/routers/rag_contracts.py`。
- 面试 HTTP 契约集中在 `apps/api/routers/interview_contracts.py`。
- 模型密钥只保存在被 Git 忽略的后端设置文件中。
- Embedding 请求每批最多 10 条，向量维度固定为 512。
- 技术事实只能由 RAG 证据支持；长期记忆只用于用户自身信息与个性化。
- 会话上下文采用“持久化摘要 + 最近消息滑动窗口”，默认 16 条触发压缩、保留最近 10 条，总上下文限制为 8000 字符。
- 面试准备 Agent 每轮只选择一个允许的工具或追问；相同工具与参数不得重复，最多调用 6 次；最终知识引用只能来自本次检索结果。
- 功能删除必须同步清理 API、CLI、配置、数据库模型、测试和文档。
