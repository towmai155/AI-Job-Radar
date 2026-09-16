"""Load editable prompt templates from the project prompt directory."""

from __future__ import annotations

from pathlib import Path

PROMPT_DIRECTORY = Path(__file__).resolve().parents[3] / "prompts"


def load_prompt(name: str, **variables: str) -> str:
    """Read a prompt on every call so local edits apply without restarting the API."""
    path = PROMPT_DIRECTORY / Path(name).name
    try:
        template = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(f"PROMPT_NOT_FOUND:{path.name}") from exc
    if not template:
        raise RuntimeError(f"PROMPT_EMPTY:{path.name}")
    return template.format(**variables)
