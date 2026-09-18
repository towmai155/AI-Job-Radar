"""Explainable deterministic profile-to-job scoring."""

from __future__ import annotations

import re
from dataclasses import dataclass

from job_radar.job_captures.domain import CaptureScore
from job_radar.profiles.domain import CandidateProfile


@dataclass(frozen=True)
class _Dimension:
    key: str
    weight: int
    score: float


def score_capture(
    profile: CandidateProfile,
    *,
    title: str,
    location: str | None,
    description: str,
    tags: tuple[str, ...],
    hr_score: int | None,
) -> CaptureScore:
    dimensions: list[_Dimension] = []
    detail: dict[str, object] = {}
    profile_skills = tuple(_compact(item) for item in profile.skills if _compact(item))
    job_tags = tuple(_compact(item) for item in tags if _compact(item))

    matched_tags = tuple(
        tag for tag in job_tags if any(_terms_match(skill, tag) for skill in profile_skills)
    )
    missing_tags = tuple(tag for tag in job_tags if tag not in matched_tags)
    skill_coverage: float | None = None
    if job_tags and profile_skills:
        skill_coverage = len(matched_tags) / len(job_tags)
        dimensions.append(_Dimension("skills", 55, skill_coverage * 100))
    detail["skills"] = {
        "matched": list(matched_tags),
        "missing": list(missing_tags),
        "coverage": round(skill_coverage * 100) if skill_coverage is not None else None,
    }

    if profile.target_roles:
        role_scores = {
            role: round(_text_similarity(role, title) * 100) for role in profile.target_roles
        }
        best_role, best_role_score = max(role_scores.items(), key=lambda item: item[1])
        dimensions.append(_Dimension("target_role", 20, best_role_score))
        detail["target_role"] = {
            "best_match": best_role,
            "score": best_role_score,
        }
    else:
        detail["target_role"] = {"best_match": None, "score": None}

    normalized_description = _compact(f"{title} {description}")
    experience_hits = [
        item for item in profile.experience_keywords if _compact(item) in normalized_description
    ]
    if profile.experience_keywords:
        experience_score = len(experience_hits) / len(profile.experience_keywords) * 100
        dimensions.append(_Dimension("experience", 15, experience_score))
        detail["experience"] = {
            "matched": experience_hits,
            "missing": [
                item for item in profile.experience_keywords if item not in experience_hits
            ],
            "score": round(experience_score),
        }
    else:
        detail["experience"] = {"matched": [], "missing": [], "score": None}

    if profile.target_cities and location:
        city_matches = [city for city in profile.target_cities if _terms_match(city, location)]
        city_score = 100.0 if city_matches else 0.0
        dimensions.append(_Dimension("city", 10, city_score))
        detail["city"] = {
            "matched": city_matches,
            "job_location": location,
            "score": round(city_score),
        }
    else:
        detail["city"] = {"matched": [], "job_location": location, "score": None}

    total_weight = sum(item.weight for item in dimensions)
    match_score = (
        round(sum(item.weight * item.score for item in dimensions) / total_weight)
        if total_weight
        else 0
    )
    if skill_coverage is not None:
        if skill_coverage < 0.2:
            match_score = min(match_score, 45)
        elif skill_coverage < 0.4:
            match_score = min(match_score, 60)
        elif skill_coverage < 0.6:
            match_score = min(match_score, 75)

    composite_score = (
        round(match_score * 0.8 + hr_score * 0.2) if hr_score is not None else match_score
    )
    level, recommendation = _recommendation(match_score, matched_tags, missing_tags)
    detail["weights_used"] = {item.key: item.weight for item in dimensions}
    detail["hr_activity"] = {
        "score": hr_score,
        "included_in_composite": hr_score is not None,
    }
    return CaptureScore(
        match_score=match_score,
        composite_score=composite_score,
        score_level=level,
        recommendation=recommendation,
        breakdown=detail,
    )


def _recommendation(
    score: int, matched_tags: tuple[str, ...], missing_tags: tuple[str, ...]
) -> tuple[str, str]:
    matched = "、".join(matched_tags[:4]) or "候选人资料中的目标方向"
    missing = "、".join(missing_tags[:4])
    if score >= 85:
        return "strong", f"高度相关：已覆盖 {matched}，建议优先深入了解。"
    if score >= 70:
        suffix = f"；重点确认 {missing}" if missing else ""
        return "recommended", f"值得关注：已覆盖 {matched}{suffix}。"
    if score >= 55:
        suffix = f"，但仍缺少 {missing}" if missing else ""
        return "possible", f"部分相关：已有 {matched}{suffix}。"
    suffix = f"，主要缺口为 {missing}" if missing else ""
    return "low", f"当前资料与岗位相关度有限{suffix}。"


def _compact(value: str) -> str:
    return re.sub(r"[^\w+#.]", "", value, flags=re.UNICODE).casefold()


def _terms_match(left: str, right: str) -> bool:
    first, second = _compact(left), _compact(right)
    return bool(first and second and (first in second or second in first))


def _text_similarity(left: str, right: str) -> float:
    first, second = _compact(left), _compact(right)
    if not first or not second:
        return 0.0
    if first in second or second in first:
        return 1.0
    first_pairs = {first[index : index + 2] for index in range(len(first) - 1)} or {first}
    second_pairs = {second[index : index + 2] for index in range(len(second) - 1)} or {second}
    return len(first_pairs & second_pairs) / len(first_pairs | second_pairs)
