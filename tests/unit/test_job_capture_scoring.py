"""Transparent scoring and browser capture boundary tests."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from apps.api.main import create_app
from job_radar.core.config import Settings
from job_radar.job_captures.domain import CaptureInput
from job_radar.job_captures.parser import hr_activity_score, normalized_tags, stable_job_key
from job_radar.job_captures.scoring import score_capture
from job_radar.profiles.domain import CandidateProfile


def _profile(*, skills: tuple[str, ...] = ("Python", "FastAPI", "RAG")) -> CandidateProfile:
    user_id = uuid.uuid4()
    return CandidateProfile(
        id=uuid.uuid4(),
        user_id=user_id,
        target_roles=("AI Agent 开发实习生",),
        target_cities=("上海",),
        skills=skills,
        experience_keywords=("LangGraph", "RAG"),
        availability="可实习 3 个月",
    )


def test_capture_score_is_explainable_and_does_not_penalize_unknown_hr() -> None:
    profile = _profile()
    kwargs = {
        "profile": profile,
        "title": "AI Agent 开发实习生",
        "location": "上海",
        "description": "使用 Python、FastAPI、LangGraph 和 RAG 开发 Agent 平台。",
        "tags": ("python", "fastapi", "rag", "docker"),
    }

    without_hr = score_capture(**kwargs, hr_score=None)
    with_hr = score_capture(**kwargs, hr_score=85)

    assert without_hr.match_score == 86
    assert without_hr.composite_score == without_hr.match_score
    assert without_hr.breakdown["hr_activity"]["included_in_composite"] is False
    assert with_hr.composite_score == 86
    assert with_hr.breakdown["skills"]["missing"] == ["docker"]


def test_low_required_skill_coverage_applies_a_hard_cap() -> None:
    result = score_capture(
        _profile(skills=("Python",)),
        title="AI Agent 开发实习生",
        location="上海",
        description="LangGraph RAG 平台开发",
        tags=("python", "fastapi", "rag", "docker"),
        hr_score=100,
    )

    assert result.match_score <= 60
    assert result.breakdown["skills"]["coverage"] == 25


def test_hr_labels_and_job_keys_are_conservative_and_stable() -> None:
    capture = CaptureInput(
        user_id=uuid.uuid4(),
        source_site="boss",
        company="豹亮科技",
        job_title="AI Agent 开发实习生",
        salary="200-300元/天",
        location="上海",
        job_url="https://www.zhipin.com/job_detail/example.html",
        captured_page_url="https://www.zhipin.com/web/geek/jobs",
        job_description="参与 Agent 平台开发、性能优化和稳定性保障。",
        raw_job_text="参与 Agent 平台开发、性能优化和稳定性保障。",
        job_tags=("LLM", "ReAct"),
        hr_name="招聘者",
        hr_status="3日内活跃",
        card_index=None,
        job_unique_key="example",
        scan_session_id=None,
    )

    assert hr_activity_score(capture.hr_status) == 85
    assert hr_activity_score("近期活跃") is None
    assert stable_job_key(capture) == stable_job_key(capture)

    tags = normalized_tags(
        CaptureInput(
            **{
                **capture.__dict__,
                "job_tags": ("机器学习", "Python", "五险一金", "本科"),
            }
        )
    )
    assert tags == ("机器学习", "python")


def test_capture_routes_and_extension_keep_communication_manual() -> None:
    app = create_app(Settings())
    paths = set(app.openapi()["paths"])
    extension_root = Path(__file__).parents[2] / "extension"
    manifest = json.loads((extension_root / "manifest.json").read_text(encoding="utf-8"))
    content_script = (extension_root / "content.js").read_text(encoding="utf-8")
    scanner = (extension_root / "scanner.js").read_text(encoding="utf-8")

    assert "/api/v1/job-captures/capture" in paths
    assert "/api/v1/job-captures/ocr-field" in paths
    assert "/api/v1/job-captures/{capture_id}/status" in paths
    assert manifest["permissions"] == ["activeTab", "scripting", "storage"]
    assert "scrollBy(" not in content_script
    assert ".click()" not in content_script
    for marker in (
        "MAX_SCAN_JOBS = 10",
        "MIN_DELAY_MS = 1500",
        "MAX_DELAY_MS = 3000",
        "MAX_CONSECUTIVE_FAILURES = 3",
        "makeProgressKey(userId, pageUrl)",
        "pageRestriction()",
    ):
        assert marker in scanner
    assert "communicate" not in scanner
    for marker in ("cleanTitle", "cleanCompany", "cleanJobDescription", "enrichOcrFallback"):
        assert marker in content_script
