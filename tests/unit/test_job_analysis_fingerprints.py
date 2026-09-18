from types import SimpleNamespace

from job_radar.job_analyses.fingerprints import analysis_input_fingerprint


def _job(**changes):
    values = {"company": "Example", "title": "Backend", "city": "Shanghai", "raw_text": "FastAPI and PostgreSQL", "requirements": ["Python"], "responsibilities": ["Build APIs"]}
    return SimpleNamespace(**(values | changes))


def _profile(**changes):
    values = {"target_roles": ["Backend"], "target_cities": ["Shanghai"], "skills": ["Python"], "experience_keywords": ["RAG"], "availability": "immediately"}
    return SimpleNamespace(**(values | changes))


def test_analysis_input_fingerprint_changes_for_jd_or_candidate_profile_updates():
    original = analysis_input_fingerprint(_job(), _profile())
    assert original != analysis_input_fingerprint(_job(raw_text="FastAPI and Redis"), _profile())
    assert original != analysis_input_fingerprint(_job(), _profile(skills=["Python", "FastAPI"]))
