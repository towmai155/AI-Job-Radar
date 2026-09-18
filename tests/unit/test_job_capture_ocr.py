"""Validation guardrails for ephemeral browser-field OCR."""

import pytest

from job_radar.job_captures.ocr import FieldOcrError, validate_ocr_field


def test_salary_ocr_accepts_only_known_user_facing_formats() -> None:
    assert validate_ocr_field("salary", "\u200b 12 - 18 K / 14薪") == "12-18K/14薪"
    assert validate_ocr_field("salary", "薪资：260 - 320 元/天") == "260-320元/天"
    assert validate_ocr_field("salary", "面议") == "面议"
    with pytest.raises(FieldOcrError, match="有效薪资"):
        validate_ocr_field("salary", "薪资优厚")


def test_company_ocr_rejects_placeholders_and_private_use_noise() -> None:
    assert validate_ocr_field("company", "示例科技 · 招聘经理") == "示例科技"
    with pytest.raises(FieldOcrError, match="有效公司名"):
        validate_ocr_field("company", "公司")
    with pytest.raises(FieldOcrError, match="有效公司名"):
        validate_ocr_field("company", "\ue012")
