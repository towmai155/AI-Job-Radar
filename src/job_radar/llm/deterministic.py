"""Offline deterministic model for local development and tests."""

from __future__ import annotations

import re
from typing import Any

from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.port import LLMPort


class DeterministicModel(LLMPort):
    """Offline stand-in that keeps the complete structured LLM path testable."""

    async def generate_json(self, system_prompt: str, payload: dict[str, Any], *, budget: TaskBudgetContext | None = None) -> dict[str, Any]:
        if budget is not None:
            budget.reserve(str(payload.get("operation", "generation")))
        operation = payload.get("operation")
        if operation == "agent_coordinate":
            goal = str(payload.get("goal", ""))
            agents = ["interview_prep", "resume_evidence"]
            if any(word in goal for word in ("模拟面试", "开始面试", "逐题面试", "面试官")):
                agents = ["interview_prep"]
            elif any(word in goal for word in ("投递", "草稿")):
                agents = ["application_planner"]
            return {"agents": agents}
        if operation == "agent_specialist":
            return self._agent_specialist(payload)
        if operation == "evaluate_answer":
            return self._evaluate(payload)
        if operation == "generate_interview_question":
            return self._generate_interview_question(payload)
        if operation == "build_report":
            return self._report(payload)
        if operation == "analyze_job":
            return self._analyze_job(payload)
        if operation == "optimize_resume":
            return self._optimize_resume(payload)
        if operation == "extract_job_requirements":
            return self._extract_job_requirements(payload)
        if operation == "select_read_tools":
            return self._select_read_tools(payload)
        if operation == "interview_prep_decide":
            return self._interview_prep_decide(payload)
        if operation == "answer_knowledge":
            return self._answer_knowledge(payload)
        if operation == "extract_memory":
            return self._extract_memory(payload)
        if operation == "summarize_conversation":
            return self._summarize_conversation(payload)
        raise ValueError(f"unsupported interview operation: {operation}")

    @staticmethod
    def _agent_specialist(payload: dict[str, Any]) -> dict[str, Any]:
        observations = payload.get("observations", [])
        by_tool = {o.get("tool"): o for o in observations}
        role = payload["agent"]
        if "list_jobs" not in by_tool:
            return {"action": "call_tool", "tool": "list_jobs"}
        jobs = by_tool["list_jobs"].get("data", {}).get("jobs", [])
        text = f"{payload.get('goal', '')} {payload.get('reply', '')}"
        matches = [j for j in jobs if j["id"] in text or j.get("title", "__missing__") in text]
        job = matches[0] if len(matches) == 1 else (jobs[0] if len(jobs) == 1 else None)
        if job is None:
            if payload.get("reply"):
                return {"action": "finish", "summary": "尚未确定目标职位。", "gaps": ["请先导入或明确一个职位。"]}
            return {"action": "ask_user", "question": "请确认一个已导入职位的名称或 ID。"}
        live_interview = role == "interview_prep" and any(
            term in text for term in ("模拟面试", "开始面试", "逐题面试", "面试官", "真实面试")
        )
        if live_interview:
            start_result = by_tool.get("start_mock_interview", {})
            latest = observations[-1] if observations else {}
            latest_tool = latest.get("tool")
            latest_data = latest.get("data", {}) if isinstance(latest, dict) else {}
            if not start_result:
                return {
                    "action": "call_tool",
                    "tool": "start_mock_interview",
                    "arguments": {"job_id": job["id"], "mode": "hybrid", "max_questions": 3},
                }
            start_data = start_result.get("data", {})
            session = start_data.get("session", {}) if isinstance(start_data, dict) else {}
            session_id = start_data.get("session_id") or session.get("id")
            if not session_id:
                return {"action": "finish", "summary": "模拟面试未能建立会话。", "gaps": ["缺少面试会话 ID。"]}
            reply = str(payload.get("reply", "")).strip()
            if latest_tool == "complete_mock_interview":
                report = latest_data.get("report", {}) if isinstance(latest_data, dict) else {}
                return {
                    "action": "finish",
                    "summary": str(report.get("summary", "模拟面试已完成，请查看本次评分和改进建议。")),
                    "gaps": [str(item) for item in report.get("gaps", [])[:5]],
                }
            if reply and any(term in reply for term in ("结束面试", "结束", "停止面试", "先到这里")):
                return {
                    "action": "call_tool",
                    "tool": "complete_mock_interview",
                    "arguments": {"session_id": session_id},
                }
            if latest_tool == "answer_mock_interview" and not reply:
                latest_report = latest_data.get("report") if isinstance(latest_data, dict) else None
                latest_session = latest_data.get("session", {}) if isinstance(latest_data, dict) else {}
                if latest_report or latest_session.get("status") == "COMPLETED":
                    report = latest_report or {}
                    return {
                        "action": "finish",
                        "summary": str(report.get("summary", "模拟面试已完成，请查看本次评分和改进建议。")),
                        "gaps": [str(item) for item in report.get("gaps", [])[:5]],
                    }
                return {
                    "action": "ask_user",
                    "question": str(latest_data.get("next_prompt") or latest_session.get("current_prompt") or "请继续回答下一题。"),
                }
            if not reply:
                return {
                    "action": "ask_user",
                    "question": str(session.get("current_prompt") or "请回答当前面试问题。"),
                }
            return {
                "action": "call_tool",
                "tool": "answer_mock_interview",
                "arguments": {"session_id": session_id, "answer": reply},
            }
        if "get_job_detail" not in by_tool:
            return {"action": "call_tool", "tool": "get_job_detail", "arguments": {"job_id": job["id"]}}
        if "get_profile" not in by_tool:
            return {"action": "call_tool", "tool": "get_profile"}
        if role == "application_planner":
            if "prepare_application" not in by_tool:
                return {"action": "call_tool", "tool": "prepare_application", "arguments": {
                    "job_id": job["id"], "content": f"希望了解 {job['title']} 岗位。个人经历与项目证据待补充。",
                    "reason": "根据用户目标整理本地草稿，供用户核对。"}}
            return {"action": "finish", "summary": "已处理本地草稿预览，请以确认结果为准。", "evidence": [job["id"]]}
        wants_job_analysis = any(term in text for term in ("岗位分析", "分析岗位", "分析", "JD"))
        if role == "resume_evidence" and wants_job_analysis:
            if "generate_job_analysis" not in by_tool:
                return {"action": "call_tool", "tool": "generate_job_analysis", "arguments": {"job_id": job["id"]}}
            if "save_job_analysis" not in by_tool:
                artifact = by_tool["generate_job_analysis"].get("data", {}).get("artifact", {})
                artifact_id = artifact.get("id")
                if artifact_id:
                    return {"action": "call_tool", "tool": "save_job_analysis", "arguments": {
                        "job_id": job["id"], "artifact_id": artifact_id}}
            return {"action": "finish", "summary": "岗位分析预览已处理，请以确认结果为准。", "evidence": [job["id"]]}
        if "search_knowledge" not in by_tool:
            return {"action": "call_tool", "tool": "search_knowledge", "arguments": {"query": f"{job['title']} 项目经历 面试准备"}}
        return {"action": "finish", "summary": "围绕岗位要求准备项目证据和练习清单。",
                "evidence": [job["id"]], "gaps": ["请核实个人经历，补充可验证的项目成果。"]}

    @staticmethod
    def _select_read_tools(payload: dict[str, Any]) -> dict[str, Any]:
        question = str(payload.get("question", ""))
        if "简历" in question and any(
            term in question for term in ("优化", "改写", "修改", "针对")
        ):
            return {"calls": [{"name": "optimize_resume_for_job", "arguments": {}}]}
        identifier = re.search(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            question,
            re.IGNORECASE,
        )
        if identifier and any(
            term in question.casefold() for term in ("jd", "职位", "岗位", "job")
        ):
            return {
                "calls": [{"name": "get_job_detail", "arguments": {"job_id": identifier.group()}}]
            }
        if any(term in question for term in ("职位列表", "岗位列表", "已导入职位", "有哪些职位")):
            return {"calls": [{"name": "list_jobs", "arguments": {}}]}
        if any(term in question for term in ("投递记录", "投递进度", "投递草稿")):
            return {"calls": [{"name": "list_applications", "arguments": {}}]}
        if any(term in question for term in ("面试复盘", "面试表现", "面试弱项", "历史面试")):
            return {"calls": [{"name": "list_interview_reports", "arguments": {}}]}
        if any(term in question for term in ("求职目标", "我的技能", "城市偏好", "经历关键词")):
            return {"calls": [{"name": "get_profile", "arguments": {}}]}
        if any(term in question for term in ("哪些岗位", "岗位分析", "能力缺口")):
            return {"calls": [{"name": "list_job_analyses", "arguments": {}}]}
        if any(term in question for term in ("长期记忆", "记住了什么", "我的偏好")):
            return {"calls": [{"name": "list_memories", "arguments": {}}]}
        return {"calls": []}

    @staticmethod
    def _interview_prep_decide(payload: dict[str, Any]) -> dict[str, Any]:
        results = [item for item in payload.get("tool_results", []) if isinstance(item, dict)]
        by_tool = {str(item.get("tool", "")): item for item in results}
        if "list_jobs" not in by_tool:
            return {"action": "call_tool", "tool": "list_jobs", "arguments": {}}
        jobs = by_tool["list_jobs"].get("jobs", [])
        if not isinstance(jobs, list) or not jobs:
            return {
                "action": "ask_user",
                "question": "当前没有已导入职位。请先在本地职位库导入目标 JD，再继续准备面试。",
            }
        if "get_job_detail" not in by_tool:
            goal = str(payload.get("goal", "")).casefold()
            messages = payload.get("messages", [])
            recent = " ".join(
                str(item.get("content", "")) for item in messages if isinstance(item, dict)
            ).casefold()
            matched = [
                item
                for item in jobs
                if isinstance(item, dict)
                and (
                    str(item.get("title", "")).casefold() in f"{goal} {recent}"
                    or str(item.get("company", "")).casefold() in f"{goal} {recent}"
                )
            ]
            candidates = matched or jobs
            if len(candidates) != 1:
                options = "；".join(
                    f"{item.get('title', '')} · {item.get('company', '')}"
                    for item in candidates[:5]
                    if isinstance(item, dict)
                )
                return {"action": "ask_user", "question": f"请确认要准备哪一个职位：{options}？"}
            return {
                "action": "call_tool",
                "tool": "get_job_detail",
                "arguments": {"job_id": str(candidates[0].get("id", ""))},
            }
        if "get_profile" not in by_tool:
            return {"action": "call_tool", "tool": "get_profile", "arguments": {}}
        if "search_knowledge" not in by_tool:
            detail = by_tool["get_job_detail"].get("job", {})
            title = detail.get("title", "目标职位") if isinstance(detail, dict) else "目标职位"
            return {
                "action": "call_tool",
                "tool": "search_knowledge",
                "arguments": {"query": str(title)},
            }
        detail = by_tool["get_job_detail"].get("job", {})
        profile = by_tool["get_profile"].get("profile")
        title = detail.get("title", "目标职位") if isinstance(detail, dict) else "目标职位"
        requirements = detail.get("requirements", []) if isinstance(detail, dict) else []
        skills = profile.get("skills", []) if isinstance(profile, dict) else []
        hits = by_tool["search_knowledge"].get("hits", [])
        citations = [str(item.get("chunk_id", "")) for item in hits[:2] if isinstance(item, dict)]
        return {
            "action": "finish",
            "answer": (
                f"面试准备目标：{title}。\n"
                f"岗位重点：{'、'.join(str(item) for item in requirements[:4]) or '请阅读职位 JD 的核心职责'}。\n"
                f"已有资料：{'、'.join(str(item) for item in skills[:4]) or '尚未保存候选人资料，请用真实项目经历补充'}。\n"
                "待补充证据：为每项岗位重点准备一个具体项目案例，说明本人负责部分、技术取舍和可验证结果。\n"
                "练习问题：1. 介绍最相关项目。2. 你如何处理其中的技术难题？3. 如何验证方案有效？"
            ),
            "cited_chunk_ids": citations,
            "insufficient_evidence": not bool(citations),
        }

    @staticmethod
    def _answer_knowledge(payload: dict[str, Any]) -> dict[str, Any]:
        evidence = [item for item in payload.get("evidence", []) if isinstance(item, dict)]
        tool_results = [item for item in payload.get("tool_results", []) if isinstance(item, dict)]
        memories = [item for item in payload.get("memories", []) if isinstance(item, dict)]
        optimization_result = next(
            (item for item in tool_results if item.get("tool") == "optimize_resume_for_job"),
            None,
        )
        if optimization_result is not None:
            if optimization_result.get("error"):
                answer = str(optimization_result.get("message", "需要选择简历和目标职位。"))
                available_jobs = optimization_result.get("available_jobs", [])
                if available_jobs:
                    answer += "\n可选职位：\n" + "\n".join(f"- {item}" for item in available_jobs)
            else:
                optimization = optimization_result.get("optimization", {})
                suggestions = (
                    optimization.get("suggestions", []) if isinstance(optimization, dict) else []
                )
                answer = str(optimization.get("summary", "已生成简历优化建议。"))
                if suggestions:
                    answer += "\n\n改写建议：\n" + "\n".join(
                        f"- {item.get('suggested', '')}"
                        for item in suggestions[:5]
                        if isinstance(item, dict)
                    )
                answer += "\n\n本次结果未保存为新简历版本，也未保存优化历史。"
            return {
                "answer": answer,
                "cited_chunk_ids": [],
                "used_memory_ids": [],
                "used_tools": ["optimize_resume_for_job"],
                "insufficient_evidence": False,
                "follow_up_questions": [],
            }
        if not evidence and tool_results:
            result = tool_results[0]
            if result.get("tool") == "list_jobs":
                jobs = result.get("jobs", [])
                answer = (
                    "当前没有已导入职位。"
                    if not jobs
                    else "已导入职位：\n"
                    + "\n".join(
                        f"- {item.get('title', '')} · {item.get('company', '')}" for item in jobs
                    )
                )
            elif result.get("tool") == "get_job_detail":
                job = result.get("job", {})
                answer = f"职位：{job.get('title', '')} · {job.get('company', '')}\n技能要求：{', '.join(job.get('requirements', []))}"
            elif result.get("tool") == "list_applications":
                applications = result.get("applications", [])
                answer = (
                    "当前没有投递记录。"
                    if not applications
                    else "投递记录：\n"
                    + "\n".join(
                        f"- {item.get('status', '')} · 职位 {item.get('job_id', '')}"
                        for item in applications
                    )
                )
            elif result.get("tool") == "list_interview_reports":
                reports = result.get("reports", [])
                answer = (
                    "当前没有已完成的面试复盘。"
                    if not reports
                    else "面试复盘：\n"
                    + "\n".join(
                        f"- {item.get('target_role', '')}：{item.get('total_score', '')} 分；弱项：{', '.join(item.get('weak_categories', []))}"
                        for item in reports
                    )
                )
            elif result.get("tool") == "get_profile":
                profile = result.get("profile")
                answer = (
                    "当前还没有保存求职资料。"
                    if profile is None
                    else f"目标岗位：{', '.join(profile.get('target_roles', []))}\n目标城市：{', '.join(profile.get('target_cities', []))}\n技能：{', '.join(profile.get('skills', []))}"
                )
            elif result.get("tool") == "list_memories":
                memories = result.get("memories", [])
                answer = (
                    "当前没有已保存的长期记忆。"
                    if not memories
                    else "已保存的长期记忆：\n"
                    + "\n".join(f"- {item.get('content', '')}" for item in memories)
                )
            elif result.get("tool") == "list_job_analyses":
                analyses = result.get("analyses", [])
                answer = (
                    "当前没有已生成的岗位分析。"
                    if not analyses
                    else "已生成岗位分析：\n"
                    + "\n".join(f"- 职位 {item.get('job_id', '')}" for item in analyses)
                )
            else:
                answer = "未能读取请求的职位数据。"
            return {
                "answer": answer,
                "cited_chunk_ids": [],
                "used_memory_ids": [],
                "used_tools": [str(result.get("tool", ""))],
                "insufficient_evidence": False,
                "follow_up_questions": [],
            }
        if not evidence:
            question = str(payload.get("question", ""))
            if memories and any(
                term in question for term in ("我", "我的", "记得", "目标", "偏好")
            ):
                selected_memories = memories[:5]
                return {
                    "answer": "根据你保存的长期记忆：\n"
                    + "\n".join(f"- {item.get('content', '')}" for item in selected_memories),
                    "cited_chunk_ids": [],
                    "used_memory_ids": [str(item.get("id", "")) for item in selected_memories],
                    "insufficient_evidence": False,
                    "follow_up_questions": [],
                }
            return {
                "answer": "当前知识库中没有足够证据回答这个问题。",
                "cited_chunk_ids": [],
                "used_memory_ids": [],
                "insufficient_evidence": True,
                "follow_up_questions": [],
            }
        selected = evidence[:2]
        content = "\n\n".join(str(item.get("content", "")) for item in selected).strip()
        return {
            "answer": content[:1600] or "当前知识库中没有足够证据回答这个问题。",
            "cited_chunk_ids": [str(item.get("chunk_id", "")) for item in selected],
            "used_memory_ids": [],
            "insufficient_evidence": not bool(content),
            "follow_up_questions": [],
        }

    @staticmethod
    def _extract_memory(payload: dict[str, Any]) -> dict[str, Any]:
        message = str(payload.get("message", "")).strip()
        patterns = (
            ("goal", r"我的目标(?:岗位|职位)是([^。！？\n]{2,100})"),
            ("goal", r"我想找([^。！？\n]{2,100})"),
            ("skill", r"我(?:会|熟悉|擅长)([^。！？\n]{2,120})"),
            ("preference", r"我(?:偏好|更喜欢)([^。！？\n]{2,100})"),
            ("constraint", r"我(?:每周|只能|可以)([^。！？\n]{2,100})"),
            ("other", r"记住[：:]([^。！？\n]{2,200})"),
        )
        memories = []
        for kind, pattern in patterns:
            match = re.search(pattern, message)
            if match:
                memories.append({"kind": kind, "content": match.group(1).strip(" ，,；;")})
        return {"memories": memories[:5]}

    @staticmethod
    def _extract_job_requirements(payload: dict[str, Any]) -> dict[str, Any]:
        from job_radar.jobs.normalization import extract_known_skills, extract_responsibilities

        text = str(payload.get("job_description", ""))
        return {
            "skill_tags": list(extract_known_skills(text)),
            "responsibilities": list(extract_responsibilities(text)),
        }

    @staticmethod
    def _summarize_conversation(payload: dict[str, Any]) -> dict[str, Any]:
        parts = [str(payload.get("existing_summary", "")).strip()]
        for item in payload.get("messages", []):
            if isinstance(item, dict):
                parts.append(f"{item.get('role', '')}: {item.get('content', '')}")
        return {"summary": "\n".join(part for part in parts if part)[-3000:]}

    def _evaluate(self, payload: dict[str, Any]) -> dict[str, Any]:
        answer = str(payload.get("answer", "")).strip()
        reference_points = [str(item).casefold() for item in payload.get("reference_points", [])]
        answer_lower = answer.casefold()
        length = len(answer)
        hits = sum(
            1 for point in reference_points if any(token in answer_lower for token in _terms(point))
        )
        technical = min(9.5, 3.0 + length / 45 + hits * 0.8)
        communication = min(
            9.0, 3.5 + length / 55 + (1.0 if "，" in answer or "," in answer else 0)
        )
        evidence_markers = len(re.findall(r"\d+%?|例如|项目|负责|实现|优化|结果", answer_lower))
        evidence = min(9.0, 2.5 + length / 70 + evidence_markers * 0.8)
        context_terms = _terms(str(payload.get("job_context", "")))
        job_hits = sum(1 for term in context_terms[:20] if term in answer_lower)
        job_fit = min(9.0, 3.5 + job_hits * 0.4 + hits * 0.3)
        relevance = min(10.0, hits * 2.0 + job_hits * 0.8)
        is_off_topic = relevance < 2.0
        should_follow_up = length < 100 and int(payload.get("depth", 0)) < 2
        suggested = str(payload.get("suggested_follow_up", "")).strip()
        return {
            "relevance": round(relevance, 1),
            "is_off_topic": is_off_topic,
            "technical": round(technical, 1),
            "communication": round(communication, 1),
            "evidence": round(evidence, 1),
            "job_fit": round(job_fit, 1),
            "feedback": "回答已覆盖部分关键点；继续补充具体做法、取舍和可验证结果。",
            "strengths": ["回答与问题相关"] if answer and not is_off_topic else [],
            "gaps": ["缺少具体项目证据"] if evidence < 6 else [],
            "should_follow_up": should_follow_up and bool(suggested),
            "follow_up": suggested or None,
        }

    @staticmethod
    def _generate_interview_question(payload: dict[str, Any]) -> dict[str, Any]:
        """Keep local/fake mode on the same structured path as a real model."""
        fallback = str(payload.get("fallback_question", "请介绍一个与你目标岗位最相关的项目。"))
        role = str(payload.get("target_role", "目标岗位"))
        phase = str(payload.get("phase", "base"))
        question = f"结合你应聘{role}的经历，{fallback.rstrip('？?')}，请说明你的具体做法和结果。"
        if phase == "follow_up":
            question = f"你刚才提到“{fallback.rstrip('？?')}”。请进一步说明你如何验证这个决定的效果。"
        category = str(payload.get("fallback_category", "通用"))
        skills = [str(item) for item in payload.get("fallback_skills", [])][:8]
        reference_points = [str(item) for item in payload.get("fallback_reference_points", [])][:8]
        return {
            "question": question,
            "category": category,
            "difficulty": str(payload.get("fallback_difficulty", "medium")),
            "skills": skills,
            "reference_points": reference_points or ["背景、个人职责、技术取舍和可验证结果"],
            "follow_ups": ["你如何验证这个方案的效果？"],
        }

    @staticmethod
    def _report(payload: dict[str, Any]) -> dict[str, Any]:
        total = payload.get("total_score", 0)
        gaps = payload.get("gaps", [])
        gap_text = "、".join(str(item) for item in gaps[:3]) or "继续保持当前练习节奏"
        return {"summary": f"本次模拟面试总分 {total}。下一步重点改进：{gap_text}。"}

    @staticmethod
    def _analyze_job(payload: dict[str, Any]) -> dict[str, Any]:
        job = payload.get("job", {})
        candidate = payload.get("candidate", {})
        company = str(job.get("company", "目标公司"))
        title = str(job.get("title", "目标岗位"))
        skills = [str(item) for item in candidate.get("skills", [])]
        normalized_skills = {item.casefold() for item in skills}
        gaps = [
            str(item)
            for item in job.get("requirements", [])
            if str(item).casefold() not in normalized_skills
        ]
        strengths = skills[:4] or ["候选人资料已建立，可继续补充项目证据"]
        gap_items = gaps[:5] or ["JD 中的关键能力需要用具体项目结果进一步证明"]
        return {
            "summary": f"{company} 的 {title} 与当前资料存在可验证的匹配点。优先强化与 JD 直接相关的项目证据，并针对缺口准备学习和回答方案。",
            "matched_strengths": [f"已提供相关能力：{item}" for item in strengths],
            "skill_gaps": gap_items,
            "resume_suggestions": [
                "把最贴近 JD 的项目提前，并在每条经历中写清任务、技术选择和结果。",
                "用 JD 中出现的准确技术名称描述已有能力，但不要添加未做过的经历。",
                "为核心项目补充可验证的性能、质量或效率指标。",
            ],
            "self_introduction": f"您好，我希望应聘{company}的{title}。我的主要能力集中在{'、'.join(skills[:4]) or '目标岗位相关的项目实践'}。我会重点介绍与岗位职责最相关的项目、其中承担的具体工作，以及遇到问题时的分析和取舍。对于目前资料中尚未充分体现的能力，我已经整理了补强计划，希望在面试中结合具体问题进一步说明。",
            "project_pitch": [
                "按“背景—任务—方案—取舍—结果”组织最相关项目。",
                "明确说明个人负责的部分，避免只介绍团队整体成果。",
                "准备一个失败或优化案例，说明定位问题和验证结果的过程。",
            ],
            "interview_focus": [
                f"围绕 {title} 的核心职责准备基础原理与实际落地问题。",
                *[f"准备缺口项“{item}”的基础知识、学习进度和迁移经验。" for item in gaps[:3]],
                "准备对最相关项目的架构、关键决策、异常处理和测试策略追问。",
            ],
        }

    @staticmethod
    def _optimize_resume(payload: dict[str, Any]) -> dict[str, Any]:
        resume = payload.get("resume", {})
        job = payload.get("job", {})
        chunks = [item for item in resume.get("chunks", []) if isinstance(item, dict)]
        original = str(chunks[0].get("content", ""))[:240] if chunks else "简历内容"
        requirement = str((job.get("requirements") or [job.get("title", "目标岗位")])[0])
        return {
            "summary": "当前建议只基于所选简历原文与目标 JD，优先强化已有项目证据和岗位关键词。",
            "covered_requirements": [requirement],
            "missing_evidence": [],
            "suggestions": [
                {
                    "section": "项目或经历",
                    "original": original,
                    "issue": "与目标岗位的关联表达不够直接。",
                    "suggested": original,
                    "matched_requirement": requirement,
                    "evidence": [original],
                    "needs_confirmation": True,
                }
            ],
            "warnings": ["建议应用前请确认所有表述与实际经历一致。"],
        }


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]{2,}|[\u4e00-\u9fff]{2,}", text.casefold())
