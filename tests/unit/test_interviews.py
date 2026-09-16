"""Deterministic Phase 4 interview tests."""

from __future__ import annotations

import uuid

import pytest

from job_radar.interviews.domain import DimensionScores, InterviewQuestion
from job_radar.interviews.model import EvaluationPayload, ReportPayload
from job_radar.interviews.scoring import aggregate_score, average_dimensions, rank_questions
from job_radar.interviews.seed import QUESTIONS
from job_radar.llm.deterministic import DeterministicModel


def test_seed_contains_30_curated_questions() -> None:
    assert len(QUESTIONS) == 30
    assert len({item.question for item in QUESTIONS}) == 30


def test_four_dimension_score_is_calculated_in_python() -> None:
    scores = DimensionScores(technical=8, communication=7, evidence=6, job_fit=9)

    assert aggregate_score(scores) == 74
    assert average_dimensions([scores, DimensionScores(6, 5, 4, 7)]) == DimensionScores(7, 6, 5, 8)
    with pytest.raises(ValueError):
        aggregate_score(DimensionScores(11, 5, 5, 5))


def test_report_payload_accepts_provider_metadata_but_keeps_summary_contract() -> None:
    report = ReportPayload.model_validate(
        {"summary": "继续补充量化项目证据。", "total_score": 72, "strengths": ["表达清楚"]}
    )

    assert report.summary == "继续补充量化项目证据。"


def test_weak_category_changes_question_priority_and_excludes_asked() -> None:
    rag = InterviewQuestion(uuid.UUID(int=1), "RAG", "解释 RAG", "medium", (), (), ())
    python = InterviewQuestion(uuid.UUID(int=2), "Python", "解释 asyncio", "medium", (), (), ())

    ranked = rank_questions(
        [python, rag], "后端开发", weak_categories=("RAG",), excluded_ids=(python.id,)
    )

    assert ranked == [rag]


async def test_deterministic_interview_llm_returns_valid_structured_scores() -> None:
    llm = DeterministicModel()
    raw = await llm.generate_json(
        "score",
        {
            "operation": "evaluate_answer",
            "answer": "我负责实现 FastAPI 接口，并把延迟优化了 30%。",
            "reference_points": ["FastAPI", "量化结果"],
            "job_context": "FastAPI Python",
            "depth": 0,
            "suggested_follow_up": "具体如何优化？",
        },
    )

    result = EvaluationPayload.model_validate(raw)
    assert result.evidence > 4
    assert result.is_off_topic is False
    assert result.follow_up == "具体如何优化？"


@pytest.mark.asyncio
async def test_deterministic_interview_marks_unrelated_answer_off_topic() -> None:
    result = EvaluationPayload.model_validate(
        await DeterministicModel().generate_json(
            "score",
            {
                "operation": "evaluate_answer",
                "answer": "今天天气不错。",
                "reference_points": ["FastAPI", "异步数据库"],
                "job_context": "Python FastAPI PostgreSQL",
                "depth": 0,
            },
        )
    )

    assert result.is_off_topic is True
    assert result.relevance < 2
