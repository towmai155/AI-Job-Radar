"""Serial, bounded specialist graph with durable human interrupts."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from job_radar.agent_tasks.contracts import Artifact, Decision, Plan
from job_radar.agent_tasks.registry import REGISTRY, tool_schemas, validate_call
from job_radar.llm.budget import BudgetExhausted, TaskBudgetContext
from job_radar.llm.prompts import load_prompt

GLOBAL_CALLS = 12
ROLE_CALLS = 4
MODEL_CALLS = 24
FAILURES = 3
ACTIVE_SECONDS = 300
MODEL_CALL_TIMEOUT_SECONDS = 60
CONTEXT_CHARS = 24000


class TaskState(TypedDict):
    goal: str
    memory_context: list[dict]
    traces: list[dict]
    plan: list[str]
    role_index: int
    decision: dict
    artifacts: list[dict]
    observations: list[dict]
    seen: list[str]
    calls: int
    role_calls: int
    model_calls: int
    failures: int
    active_seconds: float
    issues: list[str]
    reply: str
    preview: dict
    status: str
    summary: str


def initial_task(goal: str) -> TaskState:
    return dict(goal=goal, memory_context=[], traces=[], plan=[], role_index=0, decision={}, artifacts=[], observations=[],
                seen=[], calls=0, role_calls=0, model_calls=0, failures=0,
                active_seconds=0.0, issues=[], reply="", preview={}, status="running", summary="")


def exhausted(s):
    return (s["calls"] >= GLOBAL_CALLS or s["model_calls"] >= MODEL_CALLS
            or s["failures"] >= FAILURES or s["active_seconds"] >= ACTIVE_SECONDS)


def bounded(value, limit=CONTEXT_CHARS):
    """Clip individual leaves while preserving JSON structure and useful evidence IDs."""
    if isinstance(value, str):
        return value[:2000]
    if isinstance(value, list):
        out = []
        for item in value[:20]:
            candidate = bounded(item)
            if len(json.dumps([*out, candidate], ensure_ascii=False)) > limit:
                break
            out.append(candidate)
        return out
    if isinstance(value, dict):
        out = {}
        for key, item in list(value.items())[:30]:
            candidate = bounded(item)
            if len(json.dumps({**out, key: candidate}, ensure_ascii=False)) <= limit:
                out[key] = candidate
        return out
    return value


def _trace(
    *,
    kind: str,
    name: str,
    status: str,
    active_seconds: float,
    input_chars: int = 0,
    output_chars: int = 0,
    budget: dict | None = None,
    error: str | None = None,
) -> dict:
    usage = budget or {}
    return {
        "kind": kind,
        "name": name[:120],
        "status": status,
        "active_seconds": round(max(0.0, active_seconds), 3),
        "input_chars": max(0, input_chars),
        "output_chars": max(0, output_chars),
        "tokens": usage.get("tokens") if isinstance(usage.get("tokens"), int) else None,
        "input_tokens": usage.get("input_tokens") if isinstance(usage.get("input_tokens"), int) else None,
        "output_tokens": usage.get("output_tokens") if isinstance(usage.get("output_tokens"), int) else None,
        "usage_state": usage.get("usage_state", "none"),
        "error": error,
    }


def evidence_ids(value):
    found = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"id", "chunk_id", "document_id", "job_id"} and isinstance(item, str):
                found.add(item)
            found.update(evidence_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.update(evidence_ids(item))
    return found


def _normalized_terms(values) -> set[str]:
    if not isinstance(values, (list, tuple)):
        return set()
    return {str(value).strip().casefold() for value in values if str(value).strip()}


def fallback_decision(observations: list[dict], *, reason: str) -> dict:
    """Build a bounded, evidence-only result when final model synthesis fails."""
    successful = [item for item in observations if isinstance(item, dict) and not item.get("error")]
    ids = sorted(evidence_ids(successful))[:12]
    captures: list[dict] = []
    profile: dict = {}
    for item in successful:
        data = item.get("data", {})
        if not isinstance(data, dict):
            continue
        if item.get("tool") == "list_job_captures" and isinstance(data.get("captures"), list):
            captures = [capture for capture in data["captures"] if isinstance(capture, dict)]
        elif item.get("tool") == "get_profile" and isinstance(data.get("profile"), dict):
            profile = data["profile"]

    if captures:
        failure_label = "超时" if "超过" in reason else "失败"
        lines = [f"模型最终汇总{failure_label}，以下为基于已读取岗位雷达数据生成的降级摘要："]
        gaps: list[str] = []
        profile_skills = _normalized_terms(profile.get("skills", []))
        for index, capture in enumerate(captures[:3], start=1):
            title = str(capture.get("job_title") or "未命名岗位")
            company = str(capture.get("company") or "未知公司")
            score = capture.get("composite_score")
            match = capture.get("match_score")
            score_text = []
            if isinstance(score, (int, float)):
                score_text.append(f"综合指数 {score:g}")
            if isinstance(match, (int, float)):
                score_text.append(f"匹配分 {match:g}")
            suffix = f"（{'，'.join(score_text)}）" if score_text else ""
            lines.append(f"{index}. {company} · {title}{suffix}")
            recommendation = str(capture.get("recommendation") or "").strip()
            if recommendation:
                lines.append(f"   建议：{recommendation}")
            tags = [str(tag).strip() for tag in capture.get("job_tags", []) if str(tag).strip()]
            missing = [tag for tag in tags if tag.casefold() not in profile_skills]
            if profile_skills and missing:
                gap = f"{title}：优先补充 {'、'.join(missing[:5])}"
                lines.append(f"   能力缺口：{'、'.join(missing[:5])}")
                gaps.append(gap)
        lines.append("注：雷达分数只用于准备优先级排序，不代表录用概率。")
        gaps.append(f"模型总结{failure_label}；以上内容未经过模型二次归纳，可在重试后获得完整分析。")
        return {
            "action": "finish",
            "summary": "\n".join(lines)[:6000],
            "evidence": ids,
            "gaps": list(dict.fromkeys(gaps))[:10],
        }

    tool_names = [str(item.get("tool")) for item in successful if item.get("tool")]
    summary = "模型未能完成最终汇总。"
    if tool_names:
        summary += f"已保留 {len(tool_names)} 项工具结果：{'、'.join(tool_names)}。"
    return {
        "action": "finish",
        "summary": summary,
        "evidence": ids,
        "gaps": [reason, "请重试任务以获得完整的模型分析。"],
    }


class TaskGraph:
    def __init__(self, llm, executor, repository, checkpointer, memory_recall=None):
        self.llm, self.executor, self.repo = llm, executor, repository
        self.memory_recall = memory_recall
        builder = StateGraph(TaskState)
        for name in ("coordinate", "decide", "tool", "question", "confirmation", "artifact", "finish"):
            builder.add_node(name, getattr(self, name))
        builder.add_edge(START, "coordinate")
        builder.add_conditional_edges("coordinate", lambda s: "decide" if s["plan"] else "finish")
        builder.add_conditional_edges("decide", self.route)
        builder.add_conditional_edges("tool", self.route_tool)
        builder.add_edge("question", "decide")
        builder.add_edge("confirmation", "decide")
        builder.add_conditional_edges("artifact", lambda s: "finish" if exhausted(s) or s["role_index"] >= len(s["plan"]) else "decide")
        builder.add_edge("finish", END)
        self.graph = builder.compile(checkpointer=checkpointer)

    async def model(self, s, schema, operation, payload, config):
        started = time.monotonic()
        replay_seconds = 0.0
        count = 0
        error = None
        result = None
        attempt_traces = []
        input_chars = len(json.dumps(payload, ensure_ascii=False, default=str))
        for attempt in range(2):
            if count >= 2 or s["model_calls"] + count >= MODEL_CALLS:
                break
            key = f"model:{s['model_calls'] + count}"
            task_id = self.task_id(config)
            cached = await self.repo.begin_step(task_id, key, payload.get("agent", "coordinator"), operation)
            if cached is not None:
                cached_seconds = cached.get("active_seconds", 60.0)
                replay_seconds += cached_seconds
                cached_error = cached.get("error")
                cached_budget = cached.get("budget")
                # A gateway call can include JSON repair. Replaying its saved
                # result must consume the same allowance as the original call.
                count += max(1, cached_budget.get("model_requests", 1)) if isinstance(cached_budget, dict) else 1
                attempt_traces.append(_trace(
                    kind="model",
                    name=operation,
                    status="failed" if cached_error else "cached",
                    active_seconds=cached_seconds,
                    input_chars=input_chars,
                    output_chars=len(json.dumps(cached.get("data", {}), ensure_ascii=False, default=str)),
                    budget=cached_budget if isinstance(cached_budget, dict) else None,
                    error=cached_error,
                ))
                if cached.get("error"):
                    error = cached["error"]
                    if cached.get("format_error"):
                        continue
                    break
                result = schema.model_validate(cached["data"])
                break
            call_started = time.monotonic()
            format_error = False
            # Gateway JSON repair and schema retry share one two-request limit.
            call_budget = TaskBudgetContext(
                request_limit=min(2 - count, MODEL_CALLS - s["model_calls"] - count)
            )
            try:
                remaining = ACTIVE_SECONDS - s["active_seconds"] - (time.monotonic() - started)
                async with asyncio.timeout(
                    max(0.001, min(MODEL_CALL_TIMEOUT_SECONDS, remaining))
                ):
                    raw = await self.llm.generate_json(
                        load_prompt("agent_tasks.txt"),
                        {"operation": operation, **payload, "schema": schema.model_json_schema(),
                         "format_retry": bool(attempt)},
                        budget=call_budget,
                    )
                result = schema.model_validate(raw)
            except ValidationError:
                error = "模型决策格式无效"
                format_error = True
            except TimeoutError:
                error = f"模型响应超过 {MODEL_CALL_TIMEOUT_SECONDS:g} 秒，当前调用已停止"
            except BudgetExhausted:
                error = "模型预算耗尽，无法继续修复决策格式"
            except Exception:
                # Provider exceptions may contain credentials or full HTTP bodies.
                error = "模型调用失败，请检查模型配置后恢复任务"
            elapsed = time.monotonic() - call_started
            count += max(1, call_budget.requests_used)
            output_data = result.model_dump() if result else {}
            budget_view = call_budget.view()
            await self.repo.finish_step(task_id, key, {
                "data": output_data, "error": None if result else error,
                "format_error": format_error, "active_seconds": elapsed,
                "input_chars": input_chars, "output_chars": len(json.dumps(output_data, ensure_ascii=False)),
                "budget": budget_view, "attempts": attempt + 1,
            })
            attempt_traces.append(_trace(
                kind="model",
                name=operation,
                status="complete" if result else "failed",
                active_seconds=elapsed,
                input_chars=input_chars,
                output_chars=len(json.dumps(output_data, ensure_ascii=False)),
                budget=budget_view,
                error=None if result else error,
            ))
            if result is not None or not format_error:
                break
        changes = {"model_calls": s["model_calls"] + count,
                   "active_seconds": s["active_seconds"] + time.monotonic() - started + replay_seconds,
                   "traces": [*s.get("traces", []), *attempt_traces]}
        if result is None:
            changes.update(failures=s["failures"] + 1, issues=[*s["issues"], error or "模型预算耗尽"])
        return result, changes

    async def coordinate(self, s: TaskState, config: RunnableConfig):
        memory_context = list(s.get("memory_context", []))
        recall_issue = None
        if self.memory_recall is not None and not memory_context:
            try:
                user_id = uuid.UUID(config["configurable"]["user_id"])
                recall = getattr(self.memory_recall, "recall_for_agent", self.memory_recall)
                memory_context = await recall(user_id, s["goal"])
            except Exception:
                # Memory is an enhancement, not a reason to fail the user's task.
                recall_issue = "长期记忆暂时不可用，已继续执行任务"
        plan, changes = await self.model(
            s,
            Plan,
            "agent_coordinate",
            {"goal": s["goal"], "memory_context": bounded(memory_context, 5000)},
            config,
        )
        agents = list(dict.fromkeys(plan.agents)) if plan else []
        await self.repo.event(self.task_id(config), "plan", "routing", {"agents": agents})
        issues = list(changes.get("issues", s["issues"]))
        if recall_issue:
            issues.append(recall_issue)
        return {**changes, "plan": agents, "memory_context": memory_context, "issues": issues}

    async def decide(self, s: TaskState, config: RunnableConfig):
        if exhausted(s):
            return {"decision": {"action": "finish", "summary": "本阶段调用预算已用完。",
                                 "gaps": ["仍有信息未收集，请查看步骤结果。"]}}
        role = s["plan"][s["role_index"]]
        payload = {"goal": s["goal"], "agent": role, "reply": s["reply"],
                   "memory_context": bounded(s.get("memory_context", []), 5000),
                   "artifacts": bounded(s["artifacts"], 9000),
                   "observations": bounded(s["observations"], 10000),
                   "available_tools": (
                       tool_schemas(role)
                       if s["role_calls"] < ROLE_CALLS
                       else tool_schemas(role, unbounded_only=True)
                   )}
        decision, changes = await self.model(s, Decision, "agent_specialist", payload, config)
        if decision:
            resolved = decision.model_dump()
        else:
            issues = changes.get("issues", s["issues"])
            reason = issues[-1] if issues else "模型未返回有效结果"
            resolved = fallback_decision(s["observations"], reason=reason)
        return {**changes, "decision": resolved}

    @staticmethod
    def route(s):
        action = s["decision"].get("action")
        if action == "call_tool":
            spec = REGISTRY.get(s["decision"].get("tool") or "")
            role_budget_exhausted = s["role_calls"] >= ROLE_CALLS and (
                spec is None or spec.counts_toward_role_budget
            )
            if exhausted(s) or role_budget_exhausted:
                return "artifact"
            return "tool"
        if action == "ask_user":
            return "question"
        return "artifact"

    @staticmethod
    def route_tool(s):
        """Skip an extra coordinator call between interview turns."""
        if s["preview"]:
            return "confirmation"
        latest = s["observations"][-1] if s["observations"] else {}
        if latest.get("error"):
            return "decide"
        name = latest.get("tool")
        data = latest.get("data", {}) if isinstance(latest, dict) else {}
        session = data.get("session", {}) if isinstance(data, dict) else {}
        if name == "start_mock_interview" and session.get("current_prompt"):
            return "question"
        if name == "answer_mock_interview":
            report = data.get("report") if isinstance(data, dict) else None
            if report or session.get("status") == "COMPLETED":
                return "artifact"
            if data.get("next_prompt") or session.get("current_prompt"):
                return "question"
        if name == "complete_mock_interview" and data.get("report"):
            return "artifact"
        return "decide"

    @staticmethod
    def task_id(config):
        return uuid.UUID(config["configurable"]["thread_id"])

    async def tool(self, s: TaskState, config: RunnableConfig):
        started = time.monotonic()
        role = s["plan"][s["role_index"]]
        name = s["decision"].get("tool") or ""
        arguments = s["decision"].get("arguments", {})
        task_id = self.task_id(config)
        user_id = uuid.UUID(config["configurable"]["user_id"])
        key = f"tool:{s['calls']}"
        fingerprint_parts: list[object] = [role, name, arguments]
        if name == "answer_mock_interview":
            session_id = str(arguments.get("session_id", "")) if isinstance(arguments, dict) else ""
            for observation in reversed(s["observations"]):
                session = observation.get("data", {}).get("session", {})
                if session.get("id") == session_id:
                    fingerprint_parts.append(session.get("current_turn_id"))
                    break
        fingerprint = json.dumps(fingerprint_parts, sort_keys=True)
        preview = {}
        nested_budget = TaskBudgetContext(request_limit=max(0, MODEL_CALLS - s["model_calls"]))
        result = await self.repo.begin_step(task_id, key, role, name[:100])
        cached_step = result is not None
        if result is None:
            try:
                spec, clean = validate_call(role, name, arguments)
                if fingerprint in s["seen"]:
                    raise ValueError("重复工具调用")
                if spec.effect == "local_write" and spec.requires_confirmation:
                    preview = await self.repo.preview(
                        user_id, task_id, uuid.uuid5(task_id, key), clean, tool=name
                    )
                    result = {"tool": name, "data": {"preview": preview}, "error": None}
                else:
                    async with asyncio.timeout(max(0.001, ACTIVE_SECONDS - s["active_seconds"])):
                        result = await self.executor.read(
                            user_id, role, name, clean, s["goal"], task_id=task_id, budget=nested_budget
                        )
                    result = bounded(result, 10000)
                    if nested_budget.requests_used:
                        result["budget"] = nested_budget.view()
            except BudgetExhausted:
                result = {"tool": name, "error": "任务模型与向量调用预算已用完"}
            except ValueError as exc:
                error = "重复工具调用" if str(exc) == "重复工具调用" else "工具未授权或参数无效"
                result = {"tool": name, "error": error}
            except ValidationError:
                result = {"tool": name, "error": "工具未授权或参数无效"}
            except Exception:
                result = {"tool": name, "error": "工具执行失败；未自动重试"}
            elapsed = time.monotonic() - started
            result["observability"] = {
                "active_seconds": round(max(0.0, elapsed), 3),
                "input_chars": len(json.dumps(arguments, ensure_ascii=False, default=str)),
                "output_chars": len(json.dumps(result, ensure_ascii=False, default=str)),
            }
            await self.repo.finish_step(task_id, key, result)
        else:
            elapsed = result.get(
                "active_seconds",
                result.get("observability", {}).get("active_seconds", 0.0),
            )
        preview = result.get("data", {}).get("preview", {})
        await self.repo.event(task_id, key, "tool", {"agent": role, "tool": name[:100],
                              "status": "failed" if result.get("error") else "complete"})
        role_call_cost = 1 if (REGISTRY.get(name) is None or REGISTRY[name].counts_toward_role_budget) else 0
        decision = s["decision"]
        data = result.get("data", {}) if isinstance(result, dict) else {}
        if not result.get("error") and name == "start_mock_interview":
            prompt = data.get("session", {}).get("current_prompt")
            if prompt:
                decision = {"action": "ask_user", "question": prompt}
        elif not result.get("error") and name == "answer_mock_interview":
            report = data.get("report")
            session = data.get("session", {})
            if report or session.get("status") == "COMPLETED":
                decision = {
                    "action": "finish",
                    "summary": (report or {}).get("summary", "模拟面试已完成。"),
                    "gaps": (report or {}).get("gaps", []),
                }
            elif data.get("next_prompt") or session.get("current_prompt"):
                decision = {
                    "action": "ask_user",
                    "question": data.get("next_prompt") or session.get("current_prompt"),
                }
        elif not result.get("error") and name == "complete_mock_interview":
            report = data.get("report") or {}
            decision = {
                "action": "finish",
                "summary": report.get("summary", "模拟面试已完成。"),
                "gaps": report.get("gaps", []),
            }
        tool_budget = result.get("budget") if isinstance(result.get("budget"), dict) else None
        trace = _trace(
            kind="tool",
            name=name,
            status="failed" if result.get("error") else ("cached" if cached_step else "complete"),
            active_seconds=elapsed,
            input_chars=len(json.dumps(arguments, ensure_ascii=False, default=str)),
            output_chars=len(json.dumps(result, ensure_ascii=False, default=str)),
            budget=tool_budget,
            error=result.get("error"),
        )
        return {"observations": [*s["observations"], result], "calls": s["calls"] + 1,
                "role_calls": s["role_calls"] + role_call_cost, "preview": preview,
                "seen": [*s["seen"], fingerprint],
                "failures": s["failures"] + bool(result.get("error")),
                "model_calls": s["model_calls"] + nested_budget.requests_used,
                "active_seconds": s["active_seconds"] + time.monotonic() - started,
                "reply": "" if name == "answer_mock_interview" else s["reply"],
                "decision": decision,
                "traces": [*s.get("traces", []), trace]}

    @staticmethod
    def question(s: TaskState):
        reply = interrupt({"kind": "question", "question": s["decision"].get("question") or "请补充目标职位或经历。"})
        return {"reply": str(reply["answer"])[:3000]}

    async def confirmation(self, s: TaskState, config: RunnableConfig):
        reply = interrupt({"kind": "confirmation", "preview": s["preview"]})
        preview_id = uuid.UUID(s["preview"]["id"])
        if reply.get("preview_id") != str(preview_id) or type(reply.get("approved")) is not bool:
            raise ValueError("确认与当前预览不匹配")
        result = await self.repo.confirm(uuid.UUID(config["configurable"]["user_id"]),
                                         self.task_id(config), preview_id, reply["approved"])
        return {"preview": {}, "observations": [*s["observations"],
                {"tool": s["preview"].get("tool", "prepare_application"), "data": result}]}

    async def artifact(self, s: TaskState, config: RunnableConfig):
        role = s["plan"][s["role_index"]]
        ids = evidence_ids(s["observations"]) | {item for a in s["artifacts"] for item in a["evidence"]}
        requested = s["decision"].get("evidence", [])
        evidence = [item for item in requested if item in ids]
        gaps = s["decision"].get("gaps", [])[:10]
        if len(evidence) != len(requested):
            gaps = [*gaps, "已移除无法验证的证据引用。"]
        if not evidence:
            gaps = [*gaps, "本阶段没有有效证据引用，建议需补充核实。"]
        selected_job_id = None
        interview_report = None
        for observation in s["observations"]:
            if observation.get("tool") == "get_job_detail":
                selected_job_id = observation.get("data", {}).get("job", {}).get("id")
            if observation.get("tool") == "start_mock_interview":
                session = observation.get("data", {}).get("session", {})
                selected_job_id = selected_job_id or session.get("job_id")
            if observation.get("tool") in {"answer_mock_interview", "complete_mock_interview"}:
                candidate = observation.get("data", {}).get("report")
                if isinstance(candidate, dict):
                    interview_report = candidate
        summary = s["decision"].get("summary") or "本阶段没有生成总结。"
        if interview_report:
            score = interview_report.get("total_score")
            report_summary = interview_report.get("summary", "")
            summary = f"{summary}\n模拟面试评分：{score}。{report_summary}".strip()
            gaps = list(dict.fromkeys([*gaps, *interview_report.get("gaps", [])]))[:10]
        artifact = Artifact(agent=role, summary=summary,
                            evidence=evidence, gaps=gaps, selected_job_id=selected_job_id).model_dump(mode="json")
        await self.repo.event(self.task_id(config), f"artifact:{role}", "artifact", artifact)
        return {"artifacts": [*s["artifacts"], artifact], "role_index": s["role_index"] + 1,
                "observations": [], "role_calls": 0, "decision": {}, "reply": ""}

    @staticmethod
    def finish(s: TaskState):
        issues = list(s["issues"])
        if exhausted(s):
            issues.append("预算耗尽，返回已完成阶段与缺失信息。")
        summary = "\n\n".join(f"{a['agent']}：{a['summary']}" for a in s["artifacts"])
        return {"status": "complete", "issues": issues,
                "summary": summary or "未获得可用产物，请检查失败原因。"}
