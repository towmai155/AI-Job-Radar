"""Evidence-grounded answers built on top of hybrid RAG retrieval."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.rag.domain import RetrievalHit
from job_radar.rag.service import RagService
from job_radar.rag.tools import ReadOnlyQaTools, ToolCall, ToolPlan


class _GeneratedAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    answer: str = Field(min_length=1, max_length=8_000)
    cited_chunk_ids: list[str] = Field(default_factory=list, max_length=20)
    used_memory_ids: list[str] = Field(default_factory=list, max_length=20)
    insufficient_evidence: bool = False
    follow_up_questions: list[str] = Field(default_factory=list, max_length=3)
    used_tools: list[str] = Field(default_factory=list, max_length=2)


@dataclass(frozen=True)
class KnowledgeCitation:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_type: str
    title: str
    content: str
    score: float
    metadata: dict[str, object]


@dataclass(frozen=True)
class KnowledgeAnswer:
    question: str
    answer: str
    insufficient_evidence: bool
    rewritten_queries: tuple[str, ...]
    citations: tuple[KnowledgeCitation, ...]
    follow_up_questions: tuple[str, ...]
    memory_ids: tuple[uuid.UUID, ...] = ()
    tool_names: tuple[str, ...] = ()


class KnowledgeAnswerService:
    """Retrieve user-scoped evidence and ask the model for a cited answer."""

    def __init__(self, rag: RagService, llm: LLMPort, tools: ReadOnlyQaTools | None = None) -> None:
        self._rag = rag
        self._llm = llm
        self._tools = tools

    async def answer(
        self,
        user_id: uuid.UUID,
        question: str,
        *,
        document_types: tuple[str, ...] = (),
        top_k: int = 8,
        history: tuple[dict[str, str], ...] = (),
        memories: tuple[dict[str, str], ...] = (),
        conversation_summary: str = "",
        trace: Callable[[str, dict[str, object]], Awaitable[None]] | None = None,
    ) -> KnowledgeAnswer:
        await _trace(trace, "tools_started")
        tool_results = await self._run_tools(user_id, question)
        await _trace(trace, "tools_completed", count=len(tool_results))
        resume_optimization = next(
            (item for item in tool_results if item.get("tool") == "optimize_resume_for_job"),
            None,
        )
        if resume_optimization is not None:
            return self._resume_optimization_answer(question, resume_optimization)
        retrieval_query = self._contextual_query(question, history)
        await _trace(trace, "retrieval_started")
        retrieval = await self._rag.search(
            user_id,
            retrieval_query,
            document_types=document_types,
            top_k=top_k,
        )
        await _trace(
            trace,
            "retrieval_completed",
            evidence_count=len(retrieval.hits),
            rewritten_query_count=len(retrieval.rewritten_queries),
        )
        if not retrieval.hits and not memories and not tool_results:
            return KnowledgeAnswer(
                question=question,
                answer="当前知识库中没有检索到足以回答这个问题的资料。请先上传相关文档，或换一个更具体的问法。",
                insufficient_evidence=True,
                rewritten_queries=retrieval.rewritten_queries,
                citations=(),
                follow_up_questions=(),
            )

        evidence = [
            {
                "chunk_id": str(hit.chunk_id),
                "document_id": str(hit.document_id),
                "document_type": hit.document_type,
                "score": round(hit.score, 6),
                "content": hit.content,
            }
            for hit in retrieval.hits
        ]
        await _trace(trace, "generation_started")
        raw = await self._llm.generate_json(
            load_prompt("knowledge_answer.txt"),
            {
                "operation": "answer_knowledge",
                "question": question,
                "conversation_history": list(history[-8:]),
                "conversation_summary": conversation_summary,
                "memories": list(memories),
                "evidence": evidence,
                "tool_results": tool_results,
                "expected_output": {
                    "answer": "string",
                    "cited_chunk_ids": ["chunk UUID from evidence"],
                    "used_memory_ids": ["memory UUID from memories"],
                    "insufficient_evidence": "boolean",
                    "follow_up_questions": ["string"],
                    "used_tools": ["tool name from tool_results"],
                },
            },
        )
        generated = _GeneratedAnswer.model_validate(raw)
        hit_by_id = {str(hit.chunk_id): hit for hit in retrieval.hits}
        cited_ids = tuple(
            dict.fromkeys(item for item in generated.cited_chunk_ids if item in hit_by_id)
        )
        memory_by_id = {item["id"]: item for item in memories}
        memory_ids = tuple(
            uuid.UUID(item)
            for item in dict.fromkeys(generated.used_memory_ids)
            if item in memory_by_id
        )
        insufficient = generated.insufficient_evidence
        answer = generated.answer
        used_tools = tuple(
            dict.fromkeys(
                item
                for item in generated.used_tools
                if any(result.get("tool") == item for result in tool_results)
            )
        )
        if not insufficient and not cited_ids and not memory_ids and not used_tools:
            insufficient = True
            answer = "检索到了相关资料，但模型没有返回可验证的引用。请缩小问题范围后重试。"

        citations = tuple(self._citation(hit_by_id[item]) for item in cited_ids)
        await _trace(trace, "citations_validated", citation_count=len(citations))
        return KnowledgeAnswer(
            question=question,
            answer=answer,
            insufficient_evidence=insufficient,
            rewritten_queries=retrieval.rewritten_queries,
            citations=citations,
            follow_up_questions=tuple(generated.follow_up_questions),
            memory_ids=memory_ids,
            tool_names=used_tools,
        )

    async def _run_tools(self, user_id: uuid.UUID, question: str) -> list[dict[str, object]]:
        if self._tools is None:
            return []
        resume_intent = "简历" in question and any(
            term in question for term in ("优化", "改写", "修改", "针对")
        )
        try:
            raw = await self._llm.generate_json(
                load_prompt("read_only_tool_selection.txt"),
                {
                    "operation": "select_read_tools",
                    "question": question,
                    "expected_output": {"calls": []},
                },
            )
            plan = ToolPlan.model_validate(raw)
            calls = plan.calls
            if resume_intent and not any(call.name == "optimize_resume_for_job" for call in calls):
                calls = [*calls[:1], ToolCall(name="optimize_resume_for_job")]
            return [await self._tools.execute(user_id, call) for call in calls]
        except (ValueError, RuntimeError):
            if resume_intent:
                return [
                    await self._tools.execute(
                        user_id,
                        ToolCall(name="optimize_resume_for_job"),
                    )
                ]
            return []

    @staticmethod
    def _citation(hit: RetrievalHit) -> KnowledgeCitation:
        metadata = hit.metadata
        title = str(
            metadata.get("file_name")
            or metadata.get("title")
            or metadata.get("company")
            or hit.document_type
        )
        return KnowledgeCitation(
            chunk_id=hit.chunk_id,
            document_id=hit.document_id,
            document_type=hit.document_type,
            title=title,
            content=hit.content,
            score=hit.score,
            metadata=metadata,
        )

    @staticmethod
    def _resume_optimization_answer(question: str, result: dict[str, object]) -> KnowledgeAnswer:
        if result.get("error"):
            answer = str(result.get("message", "需要选择简历和目标职位。"))
            available_resumes = result.get("available_resumes", [])
            available_jobs = result.get("available_jobs", [])
            if isinstance(available_resumes, list) and available_resumes:
                answer += "\n可选简历：\n" + "\n".join(f"- {item}" for item in available_resumes)
            if isinstance(available_jobs, list) and available_jobs:
                answer += "\n可选职位：\n" + "\n".join(f"- {item}" for item in available_jobs)
            return KnowledgeAnswer(
                question=question,
                answer=answer,
                insufficient_evidence=False,
                rewritten_queries=(),
                citations=(),
                follow_up_questions=(),
                tool_names=("optimize_resume_for_job",),
            )

        optimization = result.get("optimization", {})
        if not isinstance(optimization, dict):
            optimization = {}
        answer = str(optimization.get("summary", "已生成简历优化建议。"))
        suggestions = optimization.get("suggestions", [])
        if isinstance(suggestions, list) and suggestions:
            answer += "\n\n改写建议：\n" + "\n".join(
                f"- {item.get('suggested', '')}"
                for item in suggestions[:8]
                if isinstance(item, dict)
            )
        missing_evidence = optimization.get("missing_evidence", [])
        if isinstance(missing_evidence, list) and missing_evidence:
            answer += "\n\n简历未体现：\n" + "\n".join(f"- {item}" for item in missing_evidence[:8])
        answer += "\n\n本次结果未保存为新简历版本，也未保存优化历史。"
        return KnowledgeAnswer(
            question=question,
            answer=answer,
            insufficient_evidence=False,
            rewritten_queries=(),
            citations=(),
            follow_up_questions=(),
            tool_names=("optimize_resume_for_job",),
        )

    @staticmethod
    def _contextual_query(question: str, history: tuple[dict[str, str], ...]) -> str:
        needs_context = len(question) < 24 or any(
            term in question for term in ("它", "这个", "那个", "上面", "刚才", "继续")
        )
        if not needs_context:
            return question
        previous_user = next(
            (item["content"] for item in reversed(history) if item.get("role") == "user"), ""
        )
        return f"{previous_user} {question}".strip()[:1000]


async def _trace(
    callback: Callable[[str, dict[str, object]], Awaitable[None]] | None,
    stage: str,
    **detail: object,
) -> None:
    if callback is not None:
        await callback(stage, detail)
