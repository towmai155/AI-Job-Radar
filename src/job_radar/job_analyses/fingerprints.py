"""Stable snapshots used to prevent stale professional-result commits."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def analysis_input_fingerprint(job: Any, profile: Any) -> str:
    """Hash every persisted input consumed by job-analysis generation."""
    payload = {
        "job": {
            "company": job.company, "title": job.title, "city": job.city,
            "raw_text": job.raw_text, "requirements": list(job.requirements),
            "responsibilities": list(job.responsibilities),
        },
        "profile": {
            "target_roles": list(profile.target_roles), "target_cities": list(profile.target_cities),
            "skills": list(profile.skills), "experience_keywords": list(profile.experience_keywords),
            "availability": profile.availability,
        },
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()
