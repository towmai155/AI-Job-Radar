"""Regression guardrails for product-scope changes."""

from pathlib import Path

from apps.api.main import create_app
from job_radar.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def test_browser_capture_stays_user_triggered_and_does_not_automate_sites() -> None:
    route_paths = set(create_app(Settings()).openapi()["paths"])
    extension = ROOT / "extension"
    content_script = (extension / "content.js").read_text(encoding="utf-8")
    scanner = (extension / "scanner.js").read_text(encoding="utf-8")

    assert not any(path.startswith("/api/v1/browser") for path in route_paths)
    assert "/api/v1/job-captures/capture" in route_paths
    assert (extension / "manifest.json").exists()
    assert ".click()" not in content_script
    assert "scrollBy(" not in content_script
    assert "MAX_SCAN_JOBS = 10" in scanner
    assert "MAX_CONSECUTIVE_FAILURES = 3" in scanner
    assert "communicate" not in scanner
    background = (extension / "background.js").read_text(encoding="utf-8")
    assert "captureVisibleTab" in background
    assert "ocrJobField" in background
    assert "tab.active" in background

    assert not (ROOT / "apps/api/routers/browser.py").exists()
    assert not (ROOT / "src/job_radar/browser/playwright.py").exists()
    assert not (ROOT / "apps/mock_boss/main.py").exists()


def test_cli_has_been_removed_from_the_product_surface() -> None:
    assert not (ROOT / "apps/cli/main.py").exists()
    assert "apps.cli" not in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_model_settings_remain_a_protected_capability() -> None:
    settings_page = (ROOT / "apps/web/src/pages/SettingsPage.tsx").read_text(encoding="utf-8")

    required_contract = (
        'const SETTINGS_KEY = "job-radar-console-settings"',
        "chatProvider: string",
        "chatApiKey: string",
        "chatBaseUrl: string",
        "chatModel: string",
        "embeddingProvider: string",
        "embeddingModel: string",
        "deepseek: { label:",
        "dashscope: { label:",
        "moonshot: { label:",
        "zhipu: { label:",
        "siliconflow: { label:",
        "minimax: { label:",
        "openai: { label:",
        "openrouter: { label:",
        "ollama: { label:",
        "Object.entries(CHAT_PROVIDERS)",
        "Object.entries(EMBEDDING_PROVIDERS)",
        "模型配置",
        "API Key",
        "Base URL",
        "/api/v1/model-settings",
        "重建 RAG 向量",
    )
    for marker in required_contract:
        assert marker in settings_page, f"protected model setting is missing: {marker}"


def test_knowledge_import_keeps_file_ocr_and_domain_filters() -> None:
    page = (ROOT / "apps/web/src/pages/KnowledgePage.tsx").read_text(encoding="utf-8")
    agent_page = (ROOT / "apps/web/src/pages/KnowledgeQaPage.tsx").read_text(encoding="utf-8")
    router = (ROOT / "apps/api/routers/rag_documents.py").read_text(encoding="utf-8")

    for marker in (
        "technical_knowledge",
        "interview_question",
        "company_research",
        ".md,.markdown,.txt,.pdf",
        "enable_ocr",
    ):
        assert marker in page, f"knowledge import capability is missing: {marker}"
    assert "document_types: selectedTypes" in agent_page
    assert '"/documents/upload"' in router


def test_removed_hr_draft_module_does_not_return() -> None:
    route_paths = {
        path for route in create_app(Settings()).routes if (path := getattr(route, "path", None))
    }
    assert not any(path.startswith("/api/v1/conversations") for path in route_paths)

    app_source = (ROOT / "apps/web/src/App.tsx").read_text(encoding="utf-8")
    assert "HR 草稿" not in app_source
    assert "ConversationsPage" not in app_source
    assert not (ROOT / "apps/api/routers/conversations.py").exists()
    assert not (ROOT / "apps/web/src/pages/ConversationsPage.tsx").exists()
    assert not (ROOT / "src/job_radar/conversations/service.py").exists()
    assert "/api/v1/conversations" not in (ROOT / "scripts/seed_demo.py").read_text(
        encoding="utf-8"
    )


def test_interview_page_keeps_job_library_linkage() -> None:
    page = (ROOT / "apps/web/src/pages/InterviewPage.tsx").read_text(encoding="utf-8")
    for marker in (
        "selectedJobId",
        "/api/v1/jobs?",
        "job_id",
        "mode",
        "Hybrid",
        "选择职位库岗位",
    ):
        assert marker in page, f"interview/job linkage is missing: {marker}"
    assert (ROOT / "prompts/interview_question_generation.txt").exists()


def test_job_analysis_replaces_application_draft_product_entry() -> None:
    app_source = (ROOT / "apps/web/src/App.tsx").read_text(encoding="utf-8")
    page = (ROOT / "apps/web/src/pages/JobAnalysisPage.tsx").read_text(encoding="utf-8")
    assert "岗位深度分析" in app_source
    assert "申请草稿" not in app_source
    for marker in (
        "/api/v1/job-analyses",
        "resume_suggestions",
        "self_introduction",
        "interview_focus",
    ):
        assert marker in page


def test_professional_agent_generation_keeps_artifacts_budget_and_confirmed_writes_separate() -> None:
    registry = (ROOT / "src/job_radar/agent_tasks/registry.py").read_text(encoding="utf-8")
    repository = (ROOT / "src/job_radar/agent_tasks/repository.py").read_text(encoding="utf-8")
    artifacts = (ROOT / "src/job_radar/agent_tasks/artifacts.py").read_text(encoding="utf-8")
    rag = (ROOT / "src/job_radar/rag/service.py").read_text(encoding="utf-8")
    for marker in ("generate_job_analysis", "generate_resume_optimization", "list_resume_candidates", "save_job_analysis"):
        assert marker in registry
    assert "stale_preview" in repository
    assert "analysis_input_fingerprint" in repository
    assert "business_record_id" in artifacts
    assert "budget: TaskBudgetContext" in rag
    assert "list_job_captures" in registry
    prompt = (ROOT / "prompts/agent_tasks.txt").read_text(encoding="utf-8")
    assert "generate_job_analysis" in prompt
    assert "save_job_analysis" in prompt
    assert "list_job_captures" in prompt


def test_retired_job_match_feature_does_not_return() -> None:
    route_paths = {
        path for route in create_app(Settings()).routes if (path := getattr(route, "path", None))
    }
    local_jobs = (ROOT / "apps/web/src/pages/LocalJobsPage.tsx").read_text(encoding="utf-8")
    assert "/api/v1/jobs/{job_id}/match" not in route_paths
    assert "/match" not in local_jobs
    assert "计算匹配" not in local_jobs
    assert not (ROOT / "src/job_radar/jobs/matching.py").exists()


def test_agent_workbench_is_grounded_knowledge_qa_and_is_last_navigation_item() -> None:
    app_source = (ROOT / "apps/web/src/App.tsx").read_text(encoding="utf-8")
    page = (ROOT / "apps/web/src/pages/KnowledgeQaPage.tsx").read_text(encoding="utf-8")
    router = (ROOT / "apps/api/routers/rag_queries.py").read_text(encoding="utf-8")
    answering = (ROOT / "src/job_radar/rag/answering.py").read_text(encoding="utf-8")
    assert app_source.index('id: "agent"') > app_source.index('id: "interview"')
    for marker in (
        "/api/v1/rag/answer",
        "document_types: selectedTypes",
        "本轮证据",
        "证据不足",
        "cited_chunk_ids",
    ):
        assert marker in f"{page}\n{router}\n{answering}"
    assert 'id: "knowledge-qa"' not in app_source


def test_legacy_agent_runtime_does_not_return() -> None:
    route_paths = {
        path for route in create_app(Settings()).routes if (path := getattr(route, "path", None))
    }
    assert not any(path.startswith("/api/v1/agent/tasks") for path in route_paths)
    assert not any(path.startswith("/api/v1/agent/research") for path in route_paths)
    assert not (ROOT / "src/job_radar/agent/service.py").exists()


def test_architecture_names_and_dependency_direction_stay_aligned() -> None:
    python_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for root in (ROOT / "src", ROOT / "apps")
        for path in root.rglob("*.py")
    )
    runtime = (ROOT / "src/job_radar/llm/runtime.py").read_text(encoding="utf-8")

    assert "job_radar.users" not in python_sources
    assert "job_radar.analyses" not in python_sources
    assert "job_radar.interviews" not in runtime
    assert (ROOT / "src/job_radar/profiles/service.py").exists()
    assert (ROOT / "src/job_radar/job_analyses/service.py").exists()
    assert not (ROOT / "prompts/job_page_extract.txt").exists()
    assert not (ROOT / "prompts/job_search_structure.txt").exists()


def test_context_management_keeps_budgets_and_compression_prompt() -> None:
    config = (ROOT / "src/job_radar/core/config.py").read_text(encoding="utf-8")
    memory_service = (ROOT / "src/job_radar/memory/service.py").read_text(encoding="utf-8")
    for marker in (
        "context_recent_messages",
        "context_compression_trigger",
        "context_max_chars",
        "context_summary_max_chars",
    ):
        assert marker in config
    assert "summarize_conversation" in memory_service
    assert (ROOT / "prompts/conversation_summary.txt").exists()


def test_change_safety_rules_keep_the_scope_matrix_and_protected_features() -> None:
    rules = (ROOT / "docs/change-safety.md").read_text(encoding="utf-8")
    for marker in ("删除", "保留", "待确认", "模型配置", "job-radar-console-settings"):
        assert marker in rules
