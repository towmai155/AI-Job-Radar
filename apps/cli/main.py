"""Thin JSON CLI: every command calls FastAPI and prints one JSON document."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from typing import Any

import httpx


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="job-radar")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")

    jobs = commands.add_parser("jobs")
    jobs_sub = jobs.add_subparsers(dest="jobs_command", required=True)
    jobs_list = jobs_sub.add_parser("list")
    jobs_list.add_argument("--user-id", required=True)
    jobs_list.add_argument("--query")
    jobs_list.add_argument("--city")
    jobs_detail = jobs_sub.add_parser("detail")
    jobs_detail.add_argument("job_id")
    jobs_detail.add_argument("--user-id", required=True)

    rag = commands.add_parser("rag-search")
    rag.add_argument("query")
    rag.add_argument("--user-id", required=True)
    rag.add_argument("--top-k", type=int, default=5)

    interview = commands.add_parser("interview")
    interview_sub = interview.add_subparsers(dest="interview_command", required=True)
    interview_start = interview_sub.add_parser("start")
    interview_start.add_argument("--user-id", required=True)
    interview_start.add_argument("--job-id")
    interview_start.add_argument("--target-role")
    interview_start.add_argument("--max-questions", type=int, default=5)
    for name in ("get", "report"):
        item = interview_sub.add_parser(name)
        item.add_argument("session_id")
        item.add_argument("--user-id", required=True)
    interview_answer = interview_sub.add_parser("answer")
    interview_answer.add_argument("session_id")
    interview_answer.add_argument("answer")
    interview_answer.add_argument("--user-id", required=True)

    return parser


def _call(client: httpx.Client, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    response = client.request(method, path, **kwargs)
    try:
        payload = response.json()
    except ValueError:
        payload = {"detail": response.text}
    if response.is_error:
        return {"ok": False, "status_code": response.status_code, "error": payload}
    return {"ok": True, "status_code": response.status_code, "data": payload}


def execute(args: argparse.Namespace, client: httpx.Client) -> dict[str, Any]:
    if args.command == "status":
        return _call(client, "GET", "/health/ready")
    if args.command == "jobs":
        if args.jobs_command == "list":
            params = {"user_id": args.user_id, "query": args.query, "city": args.city}
            return _call(client, "GET", "/api/v1/jobs", params=params)
        return _call(
            client,
            "GET",
            f"/api/v1/jobs/{args.job_id}",
            params={"user_id": args.user_id},
        )
    if args.command == "rag-search":
        return _call(
            client,
            "POST",
            "/api/v1/rag/search",
            json={"user_id": args.user_id, "query": args.query, "top_k": args.top_k},
        )
    if args.command == "interview":
        if args.interview_command == "start":
            return _call(
                client,
                "POST",
                "/api/v1/interviews",
                json={
                    "user_id": args.user_id,
                    "job_id": args.job_id,
                    "target_role": args.target_role,
                    "max_questions": args.max_questions,
                },
            )
        if args.interview_command == "answer":
            return _call(
                client,
                "POST",
                f"/api/v1/interviews/{args.session_id}/answers",
                json={"user_id": args.user_id, "answer": args.answer},
            )
        suffix = "/report" if args.interview_command == "report" else ""
        return _call(
            client,
            "GET",
            f"/api/v1/interviews/{args.session_id}{suffix}",
            params={"user_id": args.user_id},
        )
    raise AssertionError("unreachable command")


def run(argv: Sequence[str] | None = None, client: httpx.Client | None = None) -> int:
    args = build_parser().parse_args(argv)
    owns_client = client is None
    api_client = client or httpx.Client(base_url=args.api_url, timeout=30)
    try:
        result = execute(args, api_client)
    except httpx.HTTPError as exc:
        result = {"ok": False, "status_code": 1, "error": {"detail": str(exc)}}
    finally:
        if owns_client:
            api_client.close()
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0 if result.get("ok") else 1


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
