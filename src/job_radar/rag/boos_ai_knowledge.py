"""MIT-licensed interview QA seed adapted from zxtshine/boos-ai."""

from __future__ import annotations

import uuid
from typing import NamedTuple

from job_radar.rag.domain import KnowledgeDocumentInput

UPSTREAM_URL = "https://github.com/zxtshine/boos-ai"


class ExternalQA(NamedTuple):
    category: str
    question: str
    answer: str
    difficulty: str
    skills: str


BOOS_AI_QA: tuple[ExternalQA, ...] = (
    ExternalQA(
        "RAG",
        "请详细说说RAG（检索增强生成）的工作原理和核心流程",
        "RAG的核心流程：1) 文档分块，将文档切分成合适大小的块；2) 向量化，用embedding模型将文本转向量；3) 向量存储，存入向量数据库；4) 检索，用户查询时先向量化并做相似度搜索；5) 生成，将检索结果和原始问题一起送入LLM。关键点包括chunk大小、重叠、混合检索和rerank。",
        "hard",
        "RAG,embedding,向量数据库,chunking",
    ),
    ExternalQA(
        "RAG",
        "RAG和微调有什么区别？什么时候用RAG，什么时候用微调？",
        "RAG无需训练、知识可随时更新、来源可追溯，适合公司文档和产品知识等频繁变化的知识型任务。微调更适合改变模型行为、输出风格或强化稳定任务能力。实际项目可以组合使用：微调负责行为和格式，RAG负责动态事实。",
        "medium",
        "RAG,微调,finetuning",
    ),
    ExternalQA(
        "RAG",
        "RAG系统中chunk大小怎么设计？有什么策略？",
        "常见策略包括固定大小、按标题段落的语义分块和递归分块。大块上下文丰富但检索精度可能下降，小块更精准但容易丢失上下文。可加入10%-20%重叠、metadata过滤和多粒度索引；具体大小应通过真实评测集选择，而不是只依赖固定经验值。",
        "hard",
        "RAG,chunking,分块策略",
    ),
    ExternalQA(
        "RAG",
        "RAG系统中有哪些检索策略？各自的优缺点是什么？",
        "向量检索适合语义匹配，BM25适合关键词和专有名词；混合检索可用RRF融合两路结果。MMR用于兼顾相关性与多样性，rerank则对较大的候选集精排。更复杂的链路通常质量更好但延迟和成本更高，应按数据规模和评测结果取舍。",
        "hard",
        "RAG,检索策略,BM25,MMR,rerank",
    ),
    ExternalQA(
        "RAG",
        "生产环境中RAG系统有哪些落地挑战？如何解决？",
        "主要挑战包括检索漏召回和误召回、链路延迟、知识增量更新、幻觉以及多轮上下文漂移。可分别采用混合检索与重排、缓存与并行召回、增量索引、引用证据与事实校验、查询重写与上下文压缩，并通过固定评测集持续验证。",
        "hard",
        "RAG,生产环境,工程化",
    ),
    ExternalQA(
        "RAG",
        "什么是HyDE（假设文档嵌入）？它怎么提升检索效果？",
        "HyDE先让LLM根据问题生成一段假设文档，再使用该文档的embedding检索真实语料。假设文档通常比短查询更接近目标文档的表达空间，可缓解query-document语义差距；代价是增加一次模型调用、延迟和生成偏差风险。",
        "hard",
        "RAG,HyDE,检索优化",
    ),
    ExternalQA(
        "Agent",
        "什么是AI Agent？和普通的LLM调用有什么区别？",
        "AI Agent通常由LLM、工具、记忆、状态和控制循环组成。普通LLM调用主要完成一次输入输出；Agent能够根据观察规划步骤、调用API或数据库等工具、读取结果并继续决策，直到完成任务或触发预算与人工确认边界。",
        "medium",
        "Agent,function calling,ReAct",
    ),
    ExternalQA(
        "Agent",
        "Agent的ReAct模式是怎么工作的？画一下它的循环流程",
        "ReAct循环可表示为 Thought/决策 → Action/工具调用 → Observation/工具结果 → 下一轮决策，直到完成。工程实现需要结构化工具描述、参数校验、失败重试或降级、循环次数和超时预算，并保留可审计轨迹。",
        "medium",
        "Agent,ReAct,循环推理",
    ),
    ExternalQA(
        "Agent",
        "Multi-Agent架构有哪些常见模式？分别在什么场景使用？",
        "常见模式包括Supervisor调度多个专业Agent、Pipeline按固定流程传递、Debate从多个视角讨论，以及共享工作区协作。流程稳定时适合Pipeline，任务需要动态分解时适合Supervisor，需要多角度审查时可采用Debate；多Agent会增加协调和可观测性成本。",
        "hard",
        "Agent,多智能体,架构设计",
    ),
    ExternalQA(
        "Agent",
        "Agent的工具调用(Function Calling)怎么设计？有什么最佳实践？",
        "工具名称和描述应明确，参数使用JSON Schema或Pydantic校验，输出保持结构化，并区分只读、本地写入和外部副作用。写操作应考虑幂等性和显式确认；错误结果要包含可理解的错误码与是否可重试，方便Agent重新规划。",
        "hard",
        "Agent,function calling,tool use",
    ),
    ExternalQA(
        "Agent",
        "Agent的记忆(Memory)有哪几种？怎么设计？",
        "短期记忆保存当前对话，可用滑动窗口和摘要控制长度；长期记忆持久化关键事实并通过检索召回；工作记忆记录任务步骤、中间结果和状态。设计重点是写入条件、检索时机、来源证据、更新冲突和淘汰策略。",
        "hard",
        "Agent,记忆,memory",
    ),
    ExternalQA(
        "大模型",
        "说一下Transformer的核心结构和自注意力机制的原理",
        "自注意力将输入映射为Q、K、V，通过softmax(QKᵀ/√d)得到权重并加权V。多头注意力在不同子空间建模关系，位置编码注入顺序信息，残差连接和归一化帮助训练稳定，前馈网络完成逐位置非线性变换。现代LLM通常使用decoder-only Transformer。",
        "hard",
        "Transformer,attention,深度学习",
    ),
    ExternalQA(
        "大模型",
        "Prompt Engineering有哪些核心技巧？",
        "核心技巧包括明确角色、目标与约束，提供少量示例，拆分复杂任务，指定结构化输出并给出校验规则。精确任务使用较低temperature，创造性任务可适当提高。重要业务应结合工具、检索、输出校验和测试集，而不是仅依赖提示词。",
        "medium",
        "prompt,prompt engineering",
    ),
    ExternalQA(
        "大模型",
        "NLU微调和Chat微调有什么区别？分别怎么操作？",
        "传统NLU微调通常为分类、序列标注等任务增加任务头并使用标注数据训练；Chat SFT把多轮指令与回复格式化为对话模板，训练自回归生成。资源受限时可使用LoRA等参数高效方法，之后还可用偏好优化改善回答行为。",
        "hard",
        "微调,SFT,LoRA,finetuning",
    ),
    ExternalQA(
        "工程化",
        "FastAPI中怎么整合大模型接口？需要注意什么？",
        "I/O型模型调用使用async端点和可复用的httpx.AsyncClient，配置连接池、超时、有限重试与错误映射；流式输出可用SSE或WebSocket。请求和模型结构化输出使用Pydantic校验，同时增加并发控制、日志、指标和可取消机制。",
        "medium",
        "FastAPI,API设计,流式输出",
    ),
    ExternalQA(
        "工程化",
        "AI应用的Docker部署有什么最佳实践？",
        "使用精简基础镜像和多阶段构建，锁定依赖，将模型与运行数据放在volume而非镜像中，通过环境变量注入配置。提供健康检查、资源限制和标准输出日志；本地多服务可用Docker Compose，GPU部署还需匹配驱动与容器运行时。",
        "medium",
        "Docker,部署,运维",
    ),
    ExternalQA(
        "Python",
        "Python异步编程(asyncio)在AI应用中怎么用？",
        "asyncio适合并发调用模型API、异步数据库和流式输出。可用asyncio.gather并发独立I/O，用Semaphore限制并发，并正确设置超时与取消。CPU密集型计算不会因asyncio加速，应交给线程池、进程池或独立计算服务。",
        "medium",
        "Python,asyncio,异步编程",
    ),
)


async def ingest_boos_ai_knowledge(service: object, user_id: uuid.UUID) -> tuple[int, int]:
    """Ingest all vendored QA documents through the normal RAG service."""
    created = 0
    for item in BOOS_AI_QA:
        document = KnowledgeDocumentInput(
            user_id=user_id,
            document_type="interview_question",
            title=f"[{item.category}] {item.question}",
            content=f"问题：{item.question}\n参考答案：{item.answer}",
            source=f"{UPSTREAM_URL}/blob/main/interview/seed_data.py",
            metadata={
                "upstream": "zxtshine/boos-ai",
                "license": "MIT",
                "category": item.category,
                "difficulty": item.difficulty,
                "skills": item.skills.split(","),
            },
        )
        _, deduplicated = await service.ingest(document)  # type: ignore[attr-defined]
        created += int(not deduplicated)
    return created, len(BOOS_AI_QA)
