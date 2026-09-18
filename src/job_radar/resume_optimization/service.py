"""Generate evidence-bound resume advice without saving a new resume version."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable

from fastapi import HTTPException, status
from pydantic import ValidationError

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.jobs.repository import JobRepository
from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.llm.runtime import ModelProviderError
from job_radar.rag.domain import StoredChunk
from job_radar.rag.repository import RagRepository
from job_radar.resume_optimization.domain import (
    ResumeOptimizationContent,
    ResumeOptimizationResult,
    ResumeRewriteSuggestion,
)
from job_radar.resume_optimization.selection import is_resume_file

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class ResumeOptimizationService:
    def __init__(self, uow_factory: UnitOfWorkFactory, llm: LLMPort) -> None:
        self._uow_factory = uow_factory
        self._llm = llm

    async def list_candidates(self, user_id: uuid.UUID) -> list[dict[str, str]]:
        """Only expose explicitly-labelled resume documents to an Agent."""
        async with self._uow_factory() as uow:
            assert uow.session is not None
            documents = await RagRepository(uow.session).list_documents(user_id)
        return [
            {"id": str(document.id), "title": document.title}
            for document in documents
            if document.document_type == "resume" and is_resume_file(document.title, document.metadata)
        ]

    async def generate(
        self,
        user_id: uuid.UUID,
        resume_document_id: uuid.UUID,
        job_id: uuid.UUID,
        *,
        budget: TaskBudgetContext | None = None,
    ) -> ResumeOptimizationResult:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            rag = RagRepository(uow.session)
            resume = await rag.get_document(user_id, resume_document_id)
            chunks = await rag.list_document_chunks(user_id, resume_document_id)
            job = await JobRepository(uow.session).get_for_user(user_id, job_id)

        if (
            resume is None
            or resume.document_type != "resume"
            or not is_resume_file(resume.title, resume.metadata)
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="未找到文件名含“简历”的简历文档。",
            )
        if not chunks:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="所选简历没有可分析的文本片段。",
            )
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="未找到所选职位，或该职位不属于当前用户。",
            )

        raw = await self._llm.generate_json(
            load_prompt("resume_optimization.txt"),
            {
                "operation": "optimize_resume",
                "resume": {
                    "title": resume.title,
                    "chunks": _bounded_chunks(chunks),
                },
                "job": {
                    "company": job.company,
                    "title": job.title,
                    "city": job.city,
                    "requirements": list(job.requirements),
                    "responsibilities": list(job.responsibilities),
                    "raw_text": job.raw_text[:16_000],
                },
                "expected_output": {
                    "summary": "string",
                    "covered_requirements": ["string"],
                    "missing_evidence": ["string"],
                    "suggestions": [
                        {
                            "section": "string",
                            "original": "exact quote from resume",
                            "issue": "string",
                            "suggested": "string",
                            "matched_requirement": "string",
                            "evidence": ["facts supporting the rewrite"],
                            "needs_confirmation": True,
                        }
                    ],
                    "warnings": ["string"],
                },
            }, budget=budget,
        )
        content = _parse_content(raw)

        resume_text = "\n".join(chunk.content for chunk in chunks)
        verified = []
        for item in content.suggestions:
            exact_quote = next(
                (
                    located
                    for candidate in [item.original, *item.evidence]
                    if (located := _locate_quote(resume_text, candidate)) is not None
                ),
                None,
            )
            if exact_quote is not None:
                verified.append(item.model_copy(update={"original": exact_quote}))
        used_fallback = False
        if not verified:
            verified = _grounded_fallback(resume_text, list(job.requirements))
            used_fallback = bool(verified)
        if used_fallback or len(verified) != len(content.suggestions):
            warning = "部分改写建议因无法在简历原文中定位证据，已自动移除。"
            if used_fallback:
                warning += "已改用仅重排原文的安全建议。"
            content = content.model_copy(
                update={
                    "suggestions": verified,
                    "warnings": [
                        *content.warnings,
                        warning,
                    ][:8],
                }
            )

        return ResumeOptimizationResult(
            user_id=user_id,
            resume_document_id=resume_document_id,
            job_id=job_id,
            content=content,
            persisted=False,
        )


def _bounded_chunks(chunks: list[StoredChunk], max_chars: int = 24_000) -> list[dict[str, object]]:
    output: list[dict[str, object]] = []
    used = 0
    for chunk in chunks:
        remaining = max_chars - used
        if remaining <= 0:
            break
        content = chunk.content[:remaining]
        output.append(
            {
                "chunk_id": str(chunk.id),
                "position": chunk.position,
                "content": content,
            }
        )
        used += len(content)
    return output


def _locate_quote(source: str, candidate: str) -> str | None:
    """Return the exact source span while tolerating model-only whitespace changes."""
    candidate = candidate.strip().strip("\"'“”‘’")
    if not candidate:
        return None
    if candidate in source:
        return candidate

    source_chars: list[str] = []
    source_positions: list[int] = []
    for index, character in enumerate(source):
        if not character.isspace():
            source_chars.append(character)
            source_positions.append(index)
    normalized_candidate = "".join(character for character in candidate if not character.isspace())
    start = "".join(source_chars).find(normalized_candidate)
    if start < 0:
        return None
    end = start + len(normalized_candidate) - 1
    return source[source_positions[start] : source_positions[end] + 1]


def _parse_content(raw: object) -> ResumeOptimizationContent:
    if not isinstance(raw, dict):
        raise ModelProviderError("简历优化模型没有返回 JSON 对象。")

    suggestions: list[ResumeRewriteSuggestion] = []
    raw_suggestions = raw.get("suggestions", [])
    dropped = 0
    if isinstance(raw_suggestions, list):
        for item in raw_suggestions[:12]:
            if not isinstance(item, dict):
                dropped += 1
                continue
            try:
                original = item.get("original")
                suggested = item.get("suggested")
                if not isinstance(original, str) or not original.strip():
                    raise ValueError("missing original")
                if not isinstance(suggested, str) or not suggested.strip():
                    raise ValueError("missing suggested")
                suggestions.append(
                    ResumeRewriteSuggestion.model_validate(
                        {
                            **item,
                            "section": item.get("section") or "简历内容",
                            "issue": item.get("issue") or "与目标岗位的关联不够清晰。",
                            "matched_requirement": item.get("matched_requirement")
                            or "目标岗位要求",
                            "evidence": _string_list(item.get("evidence"), 6),
                            "needs_confirmation": True,
                        }
                    )
                )
            except (ValidationError, ValueError):
                dropped += 1

    warnings = _string_list(raw.get("warnings"), 7)
    if dropped:
        warnings.append("部分建议因字段不完整，已自动移除。")

    summary = raw.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        summary = "已根据所选简历原文与目标 JD 生成证据约束的优化分析。"

    return ResumeOptimizationContent(
        summary=summary[:2000],
        covered_requirements=_string_list(raw.get("covered_requirements"), 10),
        missing_evidence=_string_list(raw.get("missing_evidence"), 10),
        suggestions=suggestions,
        warnings=warnings,
    )


def _string_list(value: object, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()][:limit]


def _grounded_fallback(resume_text: str, requirements: list[str]) -> list[ResumeRewriteSuggestion]:
    """Build conservative rewrites only when a JD term occurs in an exact resume span."""
    spans = [
        span.strip()
        for span in re.split(r"(?<=[。！？!?])|\n+", resume_text)
        if 12 <= len(span.strip()) <= 600
    ]
    output: list[ResumeRewriteSuggestion] = []
    used_spans: set[str] = set()
    for requirement in requirements:
        terms = re.findall(r"[a-z][a-z0-9+#.]{1,}", requirement.casefold())
        matched = next(
            (
                span
                for span in spans
                if span not in used_spans and any(term in span.casefold() for term in terms)
            ),
            None,
        )
        if matched is None:
            continue
        used_spans.add(matched)
        output.append(
            ResumeRewriteSuggestion(
                section="相关经历",
                original=matched,
                issue=f"与 JD 要求“{requirement}”的关联不够突出。",
                suggested=f"{requirement}相关经历：{matched}",
                matched_requirement=requirement,
                evidence=[matched],
                needs_confirmation=True,
            )
        )
        if len(output) == 3:
            break
    return output
