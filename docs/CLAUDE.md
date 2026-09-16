# AI Job Radar 开发约定

> 修改本项目之前必须阅读 [变更安全规范](change-safety.md)。删除、重构或合并模块时，必须先建立“删除 / 保留 / 待确认”范围矩阵，并验证所有保留能力。

## 产品边界

这是本地单用户求职辅助工具，不是招聘网站自动化工具。

- 允许：手动导入 JD、本地匹配、岗位深度分析、RAG 和模拟面试。
- 不做：浏览器控制、扫码登录、爬取、自动投递、自动发消息、验证码处理、浏览器指纹处理。
- UI、CLI 和 Agent 都只调用 FastAPI Service，不直接操作数据库。

## 架构

采用模块化单体：

```text
apps/api/                 FastAPI 路由与依赖注入
apps/cli/                 JSON HTTP CLI
apps/web/                 React Web 控制台
src/job_radar/interview_prep/  有边界的本地面试准备 Agent
src/job_radar/jobs/       JD 导入、去重、匹配
src/job_radar/rag/        文档切块、BM25、向量检索、RRF
src/job_radar/interviews/ 模拟面试
src/job_radar/analyses/     岗位深度分析
src/job_radar/applications/ 旧申请记录兼容层，不再作为产品入口
```

数据使用 PostgreSQL + pgvector，迁移使用 Alembic，FastAPI 数据访问使用 SQLAlchemy async。路由保持薄层，业务逻辑放 Service，持久化放 Repository。

## 实现原则

- Python 3.11，公开输入输出使用 Pydantic。
- JD 使用规范化内容哈希去重。
- 岗位分析不得生成匹配分、百分比或录用概率。
- 模拟面试必须绑定职位库中的 `job_id`；出题上下文包含 JD 原文、职责、任职要求、技术栈、候选人资料和历史薄弱项。
- 开始岗位面试时将选中 JD 以 `document_type=job` 幂等写入 RAG，题目选择和回答评分必须保留对应职位证据。
- BM25 使用 jieba 分词；向量与 BM25 结果通过 RRF 融合。
- 知识问答是基于本地知识库证据的入口。原面试准备 Agent 保持 4 个只读工具和 6 次调用上限。协作任务按角色使用统一工具注册表；仅本地草稿允许经持久化预览、用户确认和幂等校验写入，不注册外部动作 Tool。
- 协作任务采用串行领域节点、PostgreSQL checkpoint 和 `interrupt()`。确认绑定预览 ID，确认状态与草稿在同一数据库事务提交；过期时间以数据库时钟为准。
- Agent 联网找岗必须先返回结构化候选，不得在搜索阶段写库；只有用户逐条点击确认后，才允许读取详情、写入本地职位库并生成岗位深度分析。
- Chat 与 Embedding 通过 `RuntimeModelGateway` 独立配置；真实 Provider 失败时返回明确错误，不得静默回退 Fake。
- API Key 只保存在 Git 忽略的后端运行文件中，读取接口只能返回 `has_*_api_key`，不得回传密钥。
- Embedding 固定校验 512 维；更换模型后必须重新向量化当前用户的全部知识片段。
- 面试评分先判断相关性；`is_off_topic=true` 或相关性低于阈值时，由 Python 门控限制技术、证据和岗位匹配得分。
- 使用标准 `logging`；不引入 Redis、ARQ、复杂状态机或复杂确认令牌。
- 修改后运行 Ruff、Pytest、前端 ESLint 和生产构建。

## 变更保护

- 同一文件中的功能不等于同一删除范围；默认采用最小变更。
- 模型配置、候选人资料、手动 JD、岗位深度分析、RAG 和模拟面试属于受保护能力，除非用户明确要求，否则不得删除。
- `job-radar-console-settings` 是兼容性存储键，不得无迁移修改。
- 删除功能后既要证明目标能力已消失，也要证明相邻保留能力仍然存在。
- 重写聚合页面属于高风险变更，必须增加或更新产品能力回归测试。
