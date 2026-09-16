from __future__ import annotations

import pytest

from evals.ragas.evaluate import METRIC_NAMES, _summarize, _validate_samples


def test_validate_samples_accepts_ragas_schema() -> None:
    samples = _validate_samples(
        [
            {
                "id": "case-1",
                "user_input": "question",
                "response": "answer",
                "retrieved_contexts": ["evidence"],
                "reference": "expected answer",
            }
        ]
    )
    assert samples[0]["id"] == "case-1"


def test_validate_samples_rejects_empty_contexts() -> None:
    with pytest.raises(ValueError, match="retrieved_contexts"):
        _validate_samples(
            [
                {
                    "id": "case-1",
                    "user_input": "question",
                    "response": "answer",
                    "retrieved_contexts": [],
                    "reference": "expected answer",
                }
            ]
        )


def test_summarize_averages_all_metrics() -> None:
    results = [
        {"scores": {name: 0.2 for name in METRIC_NAMES}},
        {"scores": {name: 0.8 for name in METRIC_NAMES}},
    ]
    assert _summarize(results) == {name: 0.5 for name in METRIC_NAMES}
