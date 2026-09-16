# 职位页捕获方案（提案，未采纳）

日期：2026-09-16
状态：**提案 / 未采纳**。本文只描述设计与取舍，不表示已新增代码、接口、数据表、依赖或产品边界。

> 建议阅读顺序：§2 现状与三道锁 → §3 方案原则 → §5 范围矩阵 → §13 待决策问题。
>
> 相关方案：本文**不修改产品边界**。若需要浏览器基质、联网找岗或消息发送，见
> [`external-actions-plan.md`](external-actions-plan.md)——那是显式的边界变更提案，
> 并保留本文的剪贴板路径作为被风控拦截时的降级方案。

## 1. 目标

让用户把**自己在浏览器里正常浏览到的职位页**（例如 BOSS 直聘）快速变成职位库中的结构化岗位，同时：

- 不引入浏览器自动化；
- 不新增后端联网抓取；
- 不修改当前产品边界。

用户价值：不用手打公司、岗位、职责、要求；保留 JD 全文供岗位深度分析和模拟面试复用；内容哈希去重，重复导入不产生重复记录。

## 2. 现状核实

### 2.1 代码现状

| 检查 | 结果 |
| --- | --- |
| `src/` 内检索 `web_search`、`联网`、`zhipin`、`boss` | 零命中 |
| `prompts/read_only_tool_selection.txt` | 11 个工具，全部本地只读 |
| `prompts/agent_tasks.txt:13` | 明文禁止"外部投递、外发消息、浏览器控制和联网找岗" |
| `apps` 内 `CORSMiddleware` | 不存在（§10.4 直连模式要用到） |
| `jobs` 表列 | `company`、`title`、`city`、`source_url`、`source_kind`、`raw_text`、`content_hash`、`requirements`、`responsibilities`；**无薪资列、无 skills 列** |
| `source_kind` 列类型 | `String(32)`，无枚举约束 → **新增取值不需要迁移** |
| 去重键 | `content_hash(company, title, city or "", raw_text)`，见 `src/job_radar/jobs/repository.py:38` |

### 2.2 已删除但仍有痕迹的实现

`project-changelog.md` 记载 2026-07-20「移除招聘网站自动化」。工作区仍残留 `.pyc`（源码已删）：

| 模块 | 残留 |
| --- | --- |
| `src/job_radar/agent/` | 9 个 `.pyc`（`research`、`planner`、`policy`、`registry`、`service` 等），`.py` = 0 |
| `src/job_radar/browser/` | 5 个 `.pyc`（`playwright`、`fake`、`port`、`service`），`.py` = 0 |
| `src/job_radar/mcp/`、`conversations/`、`users/` | 各 3–4 个 `.pyc`，`.py` = 0 |

### 2.3 回归测试锁

`tests/unit/test_product_boundaries.py` 有三个断言直接限制本方案：

| 位置 | 断言 | 与本方案的关系 |
| --- | --- | --- |
| `line 12` | 不存在 `/api/v1/browser` 路由、CLI 无 `browser`、不存在 `routers/browser.py`、`browser/playwright.py`、`apps/mock_boss/main.py` | 本方案**不触碰**，应保持通过 |
| `line 140` | 不存在 `/api/v1/agent/tasks`、`/api/v1/agent/research`，CLI 无 `agent-run`，不存在 `src/job_radar/agent/service.py` | 本方案**不触碰**，应保持通过 |
| `line 163-164` | `prompts/job_page_extract.txt`、`prompts/job_search_structure.txt` **必须不存在** | **正面冲突点**，见 §6.4 |

### 2.4 BOSS 直聘的现实

- `https://www.zhipin.com/robots.txt`（抓取于本文日期，HTTP 200）明确禁止：`/*?*`（所有带查询参数的 URL）、`/job_detail/l*.html`（职位详情页）、`/web/boss/*`、`/web/geek/job-recommend*`、`/wapi/...`；对 `SemrushBot`、`Jobuispider` 直接 `Disallow: /`。
- 即：**职位详情页与搜索/筛选页都在 robots 禁止范围内**。
- BOSS 直聘没有面向求职者的公开职位 API；登录墙、滑块验证、设备指纹是常态。
- 合规上，自动化批量抓取存在 ToS 违约与数据合规风险。**本方案的全部价值恰好建立在"不自动抓取"之上**，见 §3。

## 3. 方案原则：把"捕获"和"联网"彻底切开

三条硬约束，构成本方案的骨架：

1. **产品后端永远不发起到招聘网站的请求。** 不新增任何对 `zhipin.com` 或其它招聘站的出站调用。
2. **产品后端永远不知道数据来自哪个网站。** 接口不认识 BOSS，只认识"用户提供的文本"。
3. **数据来源是用户主动提供的文本**，与今天的手动粘贴完全同构。

由此得到三个推论，也是本方案的全部要害：

- **导出器是可选的便利层，不是能力本体。** 真正常驻系统的只有"文本 → 结构化"的解析能力。
- **后端只需要一个只读的解析预览接口。** 不需要新表、不需要新依赖、不需要迁移。
- **浏览器自带的 Ctrl+A / Ctrl+C 就能产出同样的文本。** 所以即使完全不做出导出器，方案的主体价值仍然成立——这一条同时也是本方案的"合规底线测试"：任何让方案在"没有导出器时失效"的设计，都说明它把抓取放回了系统内部，必须否决。

## 4. 数据流

```text
用户在浏览器里打开职位页（自己登录、自己过验证码、自己浏览）
        │  用户主动点击导出按钮，或直接 Ctrl+A / Ctrl+C
        ▼
页面正文文本（+ 可选来源 URL）
        │  剪贴板
        ▼
在 AI Job Radar 里粘贴
        │  POST /api/v1/jobs/parse-preview     ← 只解析，不写库
        ▼
结构化预览：公司 / 岗位 / 城市 / 职责 / 要求 / 技能标签
        │  用户确认或就地修正
        ▼
POST /api/v1/jobs/import                        ← 复用现有接口
        ▼
本地职位库（内容哈希去重，`uq_jobs_user_content_hash`）
```

## 5. 范围矩阵（`change-safety.md` 强制）

| 分类 | 范围 |
| --- | --- |
| **删除** | 无。本方案不删除任何现有能力、路由、依赖或测试 |
| **保留并回归验证** | 手动 JD 导入、岗位深度分析、RAG、模拟面试、模型设置、候选人资料、协作任务、原面试准备入口 |
| **新增/调整** | 只读接口 `POST /jobs/parse-preview`；新增 1 个 prompt；`JobService.preview_job_fields`；`source_kind` 取值扩展（无需迁移）；可选导出器 |
| **待确认** | 是否持久化薪资；是否落地导出器；是否放行扩展直连（需 CORS）；是否改名/复议被测试锁定的 prompt（§6.4） |

## 6. 组件设计

### 6.1 核心：后端解析预览接口（必做）

`POST /api/v1/jobs/parse-preview`

- **只读**：不写库、不建岗位、不写 RAG、不触发岗位分析。
- 实现位置：`apps/api/routers/jobs.py` 新增路由；`JobService` 新增 `preview_job_fields(raw_text) -> JobPreview`。
- 复用：`prompts/` 新增一个结构化 prompt（§6.4）；确定性兜底复用 `jobs/normalization.py` 的 `extract_known_skills` / `extract_responsibilities`。
- 失败语义：模型不可用或格式非法时，**不报 500**，回落到确定性兜底并在响应里标注 `degraded: true`，与 `JobService.extract_job_fields` 现有的 fallback 行为一致（`jobs/service.py:42-44`）。

### 6.2 确认入库（必做）

复用现有 `POST /api/v1/jobs/import`，不新增写接口。`JobImportRequest.source_kind` 的 Literal 从 `["manual","user_import","demo"]` 扩展为包含 `"page_capture"`（`apps/api/routers/jobs.py:28`）。因为列类型是 `String(32)` 且无约束，**不需要 Alembic 迁移**。

### 6.3 可选层：导出器

形态与通路待定，见 §13。唯一强制要求：**单页、用户点击触发、不自动翻页、不遍历列表、不注入定时器、不读取登录态或 Cookie**。导出内容为正文文本（优先 `innerText`）与当前 URL。

### 6.4 新增 prompt 与命名冲突（重要）

后端需要"整页文本 → 结构化岗位字段"的抽取能力：`company`、`title`、`city`、`responsibilities`、`requirements`，以及 `skill_tags`。

这与现有 `job_requirement_extraction.txt` **不同**——后者只输出 `skill_tags` + `responsibilities`，不输出公司/岗位/城市。

但这里有一个必须正面处理的问题：**该能力与测试锁定的 `prompts/job_page_extract.txt` 在概念上高度重合**（`test_product_boundaries.py:163`）。

两种处理方式，需用户明确选择：

| 方式 | 做法 | 优点 | 风险 |
| --- | --- | --- | --- |
| **甲：新命名 + 保留锁** | 新 prompt 取名，例如 `job_posting_structuring.txt`，两个被锁名字仍然不存在，测试保持通过 | 不触碰任何现有断言；旧自动化链路不会被误解为复活 | 需要额外说明"这不是旧能力换皮"，否则有绕过测试意图的观感 |
| **乙：复议并改写断言** | 承认这是同类能力，显式修改 `test_product_boundaries.py:163-164`，并补一条新断言：解析路径**不得**存在任何出站 HTTP 调用 | 语义更诚实，测试意图与实现对齐 | 属于测试放宽，必须同步 `change-safety.md` 流程与 ADR |

**本方案推荐甲**，理由是能力的输入边界已经根本改变（旧 prompt 服务于自己抓页的 `agent/research`，新 prompt 只服务于用户粘贴的文本），名字不同反映的是真实差异；同时必须**额外补一条回归断言**：`parse-preview` 的调用链中不得出现 `httpx`/出站请求。

## 7. 接口契约

### 请求

```json
{
  "user_id": "11111111-1111-4111-8111-111111111111",
  "raw_text": "职位页正文或粘贴的 JD（20–40000 字符，沿用现有约束）",
  "source_url": "https://example.com/job_detail/xxxx.html"
}
```

`source_url` 可空，且**仅作原样存储**，后端不请求它。

### 响应

```json
{
  "preview": {
    "company": "某某科技",
    "title": "Python 后端开发工程师",
    "city": "上海",
    "responsibilities": ["设计并维护 RAG 检索链路"],
    "requirements": ["熟悉 FastAPI 与 PostgreSQL"],
    "skill_tags": ["Python", "FastAPI", "PostgreSQL", "RAG"]
  },
  "degraded": false,
  "raw_text_chars": 4321,
  "duplicate": { "likely": true, "existing_job_id": "uuid 或 null" }
}
```

- `degraded`：是否回落到确定性兜底。
- `duplicate`：用与入库同一套参数预计算 `content_hash`（`repository.py:38`）并查询当前用户是否已有同哈希岗位，**仅提示，不阻止**。
- 契约放在 `apps/api/routers/jobs.py` 内的 Pydantic 模型（该文件已有 `JobImportRequest` 等，未拆分契约文件，保持一致）。

## 8. 幂等、去重与数据归属

- **解析阶段零写入**，因此天然幂等，不产生任何持久化副作用。
- **写入阶段**沿用现有 `save_or_get_duplicate`：命中 `uq_jobs_user_content_hash` 时返回既有记录并置 `deduplicated=true`。
- **需要注意的既有特性**：去重哈希包含 `company` 与 `title`。若同一 JD 文本两次被抽取成不同的公司名或岗位名，哈希不同，会生成两条记录。这是现有设计，本方案不改变，但预览接口应把参与哈希的字段明确回显，便于用户理解"为什么这次没有去重"。
- 所有读写按 `user_id` 隔离，沿用现状。

## 9. 安全与隐私

- 导出器**不得**携带任何 API Key、模型配置或用户标识；它只产出页面文本。
- 导出器**不得**读取 Cookie、`localStorage`、`sessionStorage` 或任何登录凭证。
- 导出器**不得**把数据发往除本机 `127.0.0.1` 之外的任何地址（若采用直连模式）。
- 后端日志不得记录 `raw_text` 全文；沿用标准 `logging`，只记长度、是否降级、是否疑似重复。
- 解析预览接口不新增鉴权面：该产品是本地单用户，现有接口同样以 `user_id` 为参数，本方案不引入新的越权路径，但也不改善它。

## 10. 明确不做

以下任一项一旦加入，产品边界即真实破裂，**必须否决**：

1. 自动翻页、自动遍历列表、自动滚动加载、自动批量采集。
2. 由后端或扩展代替用户登录、处理验证码、绕过滑块。
3. 浏览器指纹伪装、User-Agent 伪造、代理池、请求频率规避。
4. 定时任务、后台队列或任何无人值守的采集。
5. 把采集结果注册为 Agent 的 `external_effect` 工具。
6. 将扩展发布到 Chrome Web Store 等公开商店（分发方式限于本地加载解压目录，见 §12）。
7. 让后端请求 `source_url` 以补全数据——这会把"用户提供"变回"系统抓取"。

## 11. 分阶段实施与验收

### M1：解析预览能力（不含导出器）

1. 新增 prompt（§6.4 方式甲命名）。
2. `JobService.preview_job_fields`。
3. `POST /api/v1/jobs/parse-preview`。
4. 前端职位库页新增"粘贴解析"入口，展示预览并可编辑后再入库。

**验收**：粘贴任意职位页正文，得到结构化预览且数据库无新增行；确认后入库 1 条；重复粘贴同一文本提示疑似重复；模型不可用时 `degraded=true` 且仍返回可用字段。

### M2：导出器（可选层）

按 §13 的形态决策实现，仅做单页导出。

**验收**：点击导出后剪贴板内容可被 M1 接口正确解析；不产生任何自动翻页或额外网络请求。

### M3：产品边界回归加固

新增断言：解析路径无出站请求；导出器源码不含 `fetch`/`XMLHttpRequest` 指向非本机地址。

## 12. 验证方案

| 类型 | 内容 |
| --- | --- |
| 单元 | `preview_job_fields` 的模型输出解析、非法 JSON 回落、空文本；新增 prompt 契约测试（参照既有 `tests/unit/test_prompt_files.py`） |
| 集成 | `tests/integration/test_profiles_jobs_api.py` 增加：预览不写库、确认后写入、重复提示、跨用户隔离 |
| 边界 | `test_product_boundaries.py` 现有 12 个测试**必须全部保持通过**；新增 §11-M3 的断言 |
| 静态 | Ruff、前端 ESLint、TypeScript/Vite build |
| 手工 | 用一份真实职位页文本跑通"粘贴 → 预览 → 修正 → 入库"，并核对岗位深度分析可正常使用该 JD |

## 13. 待决策的开放问题

1. **导出器形态**：Chrome/Edge MV3 扩展（稳定，可读 DOM）／书签脚本（零安装，受 CSP 限制）／暂不做（仅靠 Ctrl+A、Ctrl+C）。
2. **数据通路**：剪贴板中转（零边界变更，推荐）／扩展直连 `127.0.0.1:8000`（需新增 `CORSMiddleware` 并限定来源）／两者都做。
3. **prompt 命名**：§6.4 的方式甲（推荐）还是方式乙。
4. **薪资**：BOSS 页面的薪资是否要结构化保存？若要，`jobs` 表需加列 + Alembic 迁移，且需评估它是否会诱导"匹配分"类展示——后者被 `docs/CLAUDE.md` 明确禁止。
5. **是否接受灰区**：单页、用户触发、个人使用的导出，仍然可能被认为不符合 BOSS 直聘的 ToS。这是用户必须自己承担的判断，方案不代为背书。
6. **`source_kind` 取值**：复用 `user_import`，还是新增 `page_capture`（无需迁移，但会让来源更可追溯）。

## 14. 若采纳，必须完成的治理动作

依据 `docs/agent-expansion-plan.md:50`（"若未来要接入外部动作，必须先修改 `docs/CLAUDE.md`、产品说明和回归测试，再单独采纳 ADR"）与 `docs/change-safety.md`：

1. 按 §5 固化范围矩阵，并逐项验证每个保留能力仍有入口。
2. 同步 `docs/CLAUDE.md` 产品边界段、`PRODUCT.md`、`README.md`、`docs/architecture.md:18`、`docs/AI-Job-Radar-Prompt.md:30`、`prompts/agent_tasks.txt:13` 的口径。
3. 新增 `docs/decisions/ADR-003-*.md`，记录：决策、robots/ToS 风险自认、声明"单页用户触发"的边界、以及 §10 的否决清单。
4. 若选 §6.4 方式乙，改写 `test_product_boundaries.py:163-164` 并补新断言。
5. 跑 Ruff、Pytest、前端 ESLint 与生产构建，并完成 §12 的手工验收。
6. 交付说明中明确：**未接入任何真实抓取、未修改数据库结构、未新增外部依赖**。
