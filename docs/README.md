# 文档导航

本目录只保留项目说明、架构决策和可复用的开发规范；运行生成的数据、日志和用户上传文件不进入版本控制。

| 位置 | 用途 |
| --- | --- |
| `architecture.md` | 当前模块边界和系统结构 |
| `agent-expansion-plan.md` | 多 Agent、工具权限、确认与恢复的后续设计提案 |
| `job-capture-plan.md` | 职位页捕获（用户导出 + 本地解析）设计提案，未采纳 |
| `external-actions-plan.md` | 外部动作（浏览器基质 / 联网找岗 / 确认式发送）边界变更提案，未采纳 |
| `change-safety.md` | 改动、删除与重构的安全规则 |
| `decisions/` | 已采纳的架构决策（ADR） |
| `AI-Job-Radar-Prompt.md` | 项目的开发上下文与约束 |
| `project-changelog.md` | 项目变更记录 |
| `archive/` | 已完成阶段的历史交接快照，不代表当前实现状态 |

开发规则以根目录 `CLAUDE.md` 和 `docs/CLAUDE.md` 为准。新文档应按用途放入本目录或 `docs/decisions/`，不要将日志、截图、数据库导出或临时评测结果混入其中。
