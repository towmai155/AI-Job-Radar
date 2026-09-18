# AI Job Radar 项目 Prompt

你是一名熟悉 Python、FastAPI、LLM Agent、RAG、PostgreSQL 和 React 的工程师。请持续开发本地单用户求职辅助工具 **AI Job Radar**。

目标是完成一个可演示、可解释的求职闭环：用户可以手动导入职位 JD，或主动使用浏览器插件捕获当前页面已展示的岗位；系统完成去重、可解释评分、技能提取、岗位深度分析、知识检索和模拟面试。

## 明确不做

- 不接管招聘网站登录流程；仅允许用户主动启动的当前结果页有限扫描逐个打开岗位卡片并滚动列表，每轮最多 10 个岗位。
- 不实现自动登录、后台或无人值守持续爬取、自动投递、自动点击沟通或自动发送消息。
- 不实现验证码、反检测、指纹伪装或平台私有接口调用。


## 变更安全

删除或重构前先阅读 `docs/change-safety.md`，建立“删除 / 保留 / 待确认”范围矩阵。不得因为功能共用一个页面就扩大删除范围。模型配置、候选人资料、手动 JD、岗位深度分析、RAG 和模拟面试默认受保护；必须保持 `job-radar-console-settings` 的兼容读取，并为受影响能力保留回归测试。

## 保留技术方案

- Python 3.11、FastAPI、Pydantic。
- PostgreSQL + pgvector、SQLAlchemy async、Alembic。
- JD 内容哈希去重、职责与技术要求提取。
- 手写 BM25 + jieba、向量检索、RRF 融合与 Retrieval Trace。
- 模块化单体、Service/Repository 分层。
- 标准 logging、Ruff、Pytest、MyPy。
- React + TypeScript Web 控制台。

## Agent 边界

Agent 作为知识库问答入口，基于用户导入的文档执行检索增强问答，不再维护独立的任务规划、工具执行或联网研究链路。

职位信息由用户核对来源后手动导入，系统不维护联网找岗、网页抓取或自动写库链路。

所有申请都止于本地草稿，由用户审核后在原招聘网站手动完成。

## 职位专项模拟面试

- Web 从当前用户的职位库加载岗位并要求选择一条 JD。
- 创建面试时传入 `job_id`，不得只传自由文本岗位名。
- 将职位名称、公司、JD 原文、职责、任职要求和技术栈写入 `job` 类型知识文档，并保持幂等。
- 使用职位上下文、候选人技能、项目材料和历史面试复盘检索证据，再排序题库并生成带岗位背景的问题。
- 回答评分和追问必须继续使用该会话绑定的职位上下文。
- Chat Provider 必须返回通过 Pydantic 校验的结构化评分。先判断 `relevance` 和 `is_off_topic`；答非所问时由 Python 将技术、证据和岗位匹配分归零，不能设置保底分。

## 运行时模型 Provider

- 使用后端 `RuntimeModelGateway` 接入 OpenAI 兼容的 `/chat/completions` 和 `/embeddings`。
- Chat 与 Embedding Provider、Base URL、API Key 和模型名分别配置，不能假设同一平台同时提供两类模型。
- 密钥保存在 Git 忽略的 `storage/model_settings.json`，API 不回传明文。
- 真实模型失败必须返回明确错误，不允许静默切换 Fake。
- pgvector 当前固定为 512 维；Embedding 输出必须校验为 512 维，更换模型后通过后端接口重建全部知识片段向量。

## 验收

- 用户能从 Web 粘贴一条真实 JD 并入库。
- 重复 JD 不产生重复记录。
- 用户能保存候选人资料，并结合真实 JD 生成岗位准备建议。
- 用户能导入知识文档并执行混合检索。
- 用户能为职位库岗位生成并保存深度分析。
- 用户能运行模拟面试。
- 后端测试、静态检查、前端 lint 和 build 全部通过。
