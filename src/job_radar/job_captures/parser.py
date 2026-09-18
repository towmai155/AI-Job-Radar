"""Conservative normalization for data visibly exposed by a recruiting page."""

from __future__ import annotations

import hashlib
import re

from job_radar.job_captures.domain import CaptureInput
from job_radar.jobs.normalization import KNOWN_SKILLS, extract_known_skills, normalized_terms

_NON_SKILL_LABELS = (
    "五险",
    "双休",
    "餐补",
    "年终奖",
    "团建",
    "学历",
    "经验",
    "薪资",
    "带薪",
    "福利",
    "补助",
    "奖金",
    "晋升",
    "全勤",
    "加班",
    "旅游",
    "下午茶",
    "交通",
    "住房",
    "节日",
    "免费",
    "员工",
    "股票",
    "期权",
    "体检",
    "本科",
    "硕士",
    "应届",
)


def clean_text(value: str) -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


def normalized_tags(capture: CaptureInput) -> tuple[str, ...]:
    supplied = tuple(
        tag
        for tag in normalized_terms(list(capture.job_tags))
        if _looks_like_skill_label(tag)
    )
    detected = extract_known_skills(capture.job_description)
    return (supplied or detected)[:40]


def hr_activity_score(status: str | None) -> int | None:
    if not status:
        return None
    normalized = re.sub(r"\s+", "", status).casefold()
    mappings = (
        (("当前在线", "在线", "刚刚活跃", "刚刚"), 100),
        (("今日活跃", "今天活跃"), 95),
        (("3日内活跃", "三日内活跃"), 85),
        (("本周活跃", "7日内活跃", "七日内活跃"), 70),
        (("两周内活跃", "14日内活跃"), 60),
        (("本月活跃", "月内活跃", "30日内活跃"), 50),
        (("两月内活跃", "2月内活跃"), 30),
        (("3月内活跃", "三月内活跃"), 15),
        (("半年前活跃",), 5),
    )
    for labels, score in mappings:
        if any(label in normalized for label in labels):
            return score
    return None


def stable_job_key(capture: CaptureInput) -> str:
    provided = (capture.job_unique_key or "").strip()
    if provided:
        payload = f"{capture.source_site.casefold()}|{provided}"
    else:
        payload = "|".join(
            (
                capture.source_site,
                capture.company,
                capture.job_title,
                capture.location or "",
                clean_text(capture.job_description),
            )
        ).casefold()
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _looks_like_skill_label(value: str) -> bool:
    if any(label in value for label in _NON_SKILL_LABELS):
        return False
    if value in KNOWN_SKILLS:
        return True
    if bool(re.search(r"[a-z]", value)) and 1 < len(value) <= 30:
        return True
    return bool(re.fullmatch(r"[\u4e00-\u9fff+#.]{2,12}", value))
