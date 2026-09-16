"""Deterministic interview score aggregation and question selection."""

from __future__ import annotations

from collections import Counter

from job_radar.interviews.domain import DimensionScores, InterviewQuestion
from job_radar.rag.scoring import tokenize

WEIGHTS = {
    "technical": 0.40,
    "communication": 0.20,
    "evidence": 0.25,
    "job_fit": 0.15,
}


def aggregate_score(scores: DimensionScores) -> int:
    values = (
        scores.technical,
        scores.communication,
        scores.evidence,
        scores.job_fit,
    )
    if any(value < 0 or value > 10 for value in values):
        raise ValueError("dimension scores must be between 0 and 10")
    weighted = (
        scores.technical * WEIGHTS["technical"]
        + scores.communication * WEIGHTS["communication"]
        + scores.evidence * WEIGHTS["evidence"]
        + scores.job_fit * WEIGHTS["job_fit"]
    )
    return round(weighted * 10)


def rank_questions(
    questions: list[InterviewQuestion],
    context: str,
    *,
    weak_categories: tuple[str, ...] = (),
    excluded_ids: tuple[object, ...] = (),
) -> list[InterviewQuestion]:
    context_terms = Counter(tokenize(context))
    weak = {item.casefold() for item in weak_categories}
    excluded = set(excluded_ids)

    def score(question: InterviewQuestion) -> tuple[float, str]:
        terms = set(tokenize(" ".join((question.category, question.question, *question.skills))))
        lexical = sum(context_terms[term] for term in terms)
        weakness = 5 if question.category.casefold() in weak else 0
        difficulty = {"easy": 0.0, "medium": 0.2, "hard": 0.1}.get(question.difficulty, 0.0)
        return lexical + weakness + difficulty, str(question.id)

    available = [question for question in questions if question.id not in excluded]
    return sorted(available, key=lambda item: (-score(item)[0], score(item)[1]))


def average_dimensions(scores: list[DimensionScores]) -> DimensionScores:
    if not scores:
        return DimensionScores(0, 0, 0, 0)
    count = len(scores)
    return DimensionScores(
        technical=round(sum(item.technical for item in scores) / count, 1),
        communication=round(sum(item.communication for item in scores) / count, 1),
        evidence=round(sum(item.evidence for item in scores) / count, 1),
        job_fit=round(sum(item.job_fit for item in scores) / count, 1),
    )
