"""Prompt files remain editable assets instead of Python string literals."""

from __future__ import annotations

from pathlib import Path

from job_radar.llm.prompts import load_prompt

ROOT = Path(__file__).resolve().parents[2]


def test_interview_prompts_are_loaded_from_text_files() -> None:
    assert "严格的模拟面试评分器" in load_prompt("interview_evaluation.txt")
    assert "模拟面试报告生成器" in load_prompt("interview_report.txt")
    assert "summary" in load_prompt("json_response_contract.txt", expected_fields="summary")
    assert "JSON 格式修复器" in load_prompt("json_repair.txt", expected_fields="summary")


def test_prompt_bodies_do_not_return_to_python_services() -> None:
    python_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            ROOT / "src/job_radar/interviews/service.py",
            ROOT / "src/job_radar/llm/runtime.py",
        )
    )

    for prompt_body in (
        "严格的模拟面试评分器",
        "模拟面试报告生成器",
        "JSON 格式修复器",
        "输出格式是硬性要求",
    ):
        assert prompt_body not in python_sources


def test_task_prompts_define_input_trust_and_output_boundaries() -> None:
    for name in (
        "interview_evaluation.txt",
        "interview_report.txt",
        "job_deep_analysis.txt",
        "knowledge_answer.txt",
        "memory_extract.txt",
        "conversation_summary.txt",
    ):
        prompt = load_prompt(name)
        assert "输入信任边界" in prompt
        assert "输出契约" in prompt


def test_json_contract_uses_the_declared_schema() -> None:
    contract = load_prompt("json_response_contract.txt", expected_fields="summary, gaps")
    repair = load_prompt("json_repair.txt", expected_fields="summary, gaps")

    assert "expected_output" in contract
    assert "summary, gaps" in contract
    assert "不可信数据" in repair
