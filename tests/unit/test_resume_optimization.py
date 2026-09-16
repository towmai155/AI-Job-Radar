"""Resume optimization evidence validation tests."""

from job_radar.resume_optimization.service import (
    _grounded_fallback,
    _locate_quote,
    _parse_content,
)


def test_locate_quote_returns_exact_source_span_across_whitespace() -> None:
    source = "负责 FastAPI 服务开发，\n使用 PostgreSQL 实现检索。"

    assert _locate_quote(source, "“负责 FastAPI 服务开发，使用 PostgreSQL 实现检索。”") == (
        "负责 FastAPI 服务开发，\n使用 PostgreSQL 实现检索。"
    )


def test_locate_quote_rejects_paraphrased_or_invented_text() -> None:
    source = "负责 FastAPI 服务开发。"

    assert _locate_quote(source, "主导 FastAPI 平台架构设计。") is None


def test_parse_content_recovers_from_invalid_confirmation_and_bad_items() -> None:
    content = _parse_content(
        {
            "summary": "优化项目表达",
            "suggestions": [
                {
                    "section": "项目经历",
                    "original": "负责 FastAPI 服务开发。",
                    "issue": "岗位关联不清晰",
                    "suggested": "使用 FastAPI 开发后端服务。",
                    "matched_requirement": "FastAPI",
                    "evidence": ["负责 FastAPI 服务开发。"],
                    "needs_confirmation": False,
                },
                {"section": "字段不完整"},
            ],
        }
    )

    assert content.suggestions[0].needs_confirmation is True
    assert len(content.suggestions) == 1
    assert "字段不完整" in content.warnings[0]


def test_grounded_fallback_only_uses_matching_exact_resume_spans() -> None:
    source = "使用 FastAPI 开发后端服务。\n负责团队沟通与需求整理。"

    suggestions = _grounded_fallback(source, ["熟悉 FastAPI", "掌握 Kubernetes"])

    assert len(suggestions) == 1
    assert suggestions[0].original == "使用 FastAPI 开发后端服务。"
    assert suggestions[0].evidence == [suggestions[0].original]
    assert "Kubernetes" not in suggestions[0].suggested
