"""Task persistence and atomic confirmation of immutable local action previews."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert

from job_radar.agent_tasks.contracts import DraftArgs, SaveJobAnalysisArgs
from job_radar.applications.repository import ApplicationRepository
from job_radar.db.models import (
    AgentActionPreviewRecord,
    AgentTaskEventRecord,
    AgentTaskRecord,
    AgentTaskStepRecord,
    CandidateProfileRecord,
    JobAnalysisRecord,
    JobRecord,
    KnowledgeConversationRecord,
    ProfessionalArtifactRecord,
    UserRecord,
)
from job_radar.job_analyses.fingerprints import analysis_input_fingerprint


class TaskRepository:
    _preview_schemas = {
        "prepare_application": DraftArgs,
        "save_job_analysis": SaveJobAnalysisArgs,
    }

    def __init__(self, uow_factory):
        self.uow = uow_factory

    async def create(self, user_id, request_id, goal, conversation_id):
        async with self.uow() as uow:
            s = uow.session
            await s.execute(insert(UserRecord).values(id=user_id).on_conflict_do_nothing())
            if conversation_id is not None:
                conversation = await s.scalar(select(KnowledgeConversationRecord.id).where(
                    KnowledgeConversationRecord.id == conversation_id,
                    KnowledgeConversationRecord.user_id == user_id))
                if conversation is None:
                    raise HTTPException(404, "会话不存在")
            await s.execute(insert(AgentTaskRecord).values(
                id=uuid.uuid4(), user_id=user_id, request_id=request_id, goal=goal,
                conversation_id=conversation_id, status="running", result={}
            ).on_conflict_do_nothing(index_elements=["user_id", "request_id"]))
            task = await s.scalar(select(AgentTaskRecord).where(
                AgentTaskRecord.user_id == user_id, AgentTaskRecord.request_id == request_id))
            if task.goal != goal or task.conversation_id != conversation_id:
                raise HTTPException(409, "请求 ID 已用于不同任务")
            return self.task_dict(task)

    @staticmethod
    def task_dict(task):
        return {"id": str(task.id), "goal": task.goal, "status": task.status,
                "conversation_id": str(task.conversation_id) if task.conversation_id else None,
                "result": task.result, "created_at": task.created_at.isoformat()}

    async def get(self, user_id, task_id, detail=True):
        async with self.uow() as uow:
            task = await uow.session.scalar(select(AgentTaskRecord).where(
                AgentTaskRecord.id == task_id, AgentTaskRecord.user_id == user_id))
            if task is None:
                raise HTTPException(404, "任务不存在")
            result = self.task_dict(task)
            if detail:
                events = (await uow.session.scalars(select(AgentTaskEventRecord).where(
                    AgentTaskEventRecord.task_id == task_id).order_by(AgentTaskEventRecord.created_at))).all()
                steps = (await uow.session.scalars(select(AgentTaskStepRecord).where(
                    AgentTaskStepRecord.task_id == task_id).order_by(AgentTaskStepRecord.created_at))).all()
                previews = (await uow.session.scalars(select(AgentActionPreviewRecord).where(
                    AgentActionPreviewRecord.task_id == task_id))).all()
                result["events"] = [{"kind": e.kind, "detail": e.detail,
                                     "created_at": e.created_at.isoformat()} for e in events]
                result["steps"] = [{"agent": r.agent, "tool": r.tool, "status": r.status,
                                    "result": r.result} for r in steps]
                result["previews"] = [self.preview_dict(p) for p in previews]
            return result

    async def list(self, user_id, limit=30, offset=0):
        async with self.uow() as uow:
            rows = await uow.session.scalars(select(AgentTaskRecord).where(
                AgentTaskRecord.user_id == user_id).order_by(AgentTaskRecord.created_at.desc())
                .limit(limit).offset(offset))
            return [self.task_dict(row) for row in rows]

    async def delete_terminal(
        self, user_id, task_id, *, delete_checkpoint: Callable[[], Awaitable[None]]
    ) -> None:
        """Delete a finished task and its task-scoped records.

        The advisory lock covers checkpoint cleanup and the business deletion;
        database cascades remove steps, events and previews. Generated artifacts
        use SET NULL for their task FK, so they are explicitly removed here too.
        """
        async with self.uow() as uow:
            session = uow.session
            lock_key = int.from_bytes(task_id.bytes[:8], "big", signed=True)
            acquired = await session.scalar(
                text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": lock_key}
            )
            if not acquired:
                raise HTTPException(409, "任务正在执行，请稍后再试")
            row = await session.scalar(
                select(AgentTaskRecord).where(
                    AgentTaskRecord.id == task_id,
                    AgentTaskRecord.user_id == user_id,
                ).with_for_update()
            )
            if row is None:
                raise HTTPException(404, "任务不存在")
            if row.status not in {"complete", "failed"}:
                raise HTTPException(409, "只有已结束或失败的任务可以删除")
            await delete_checkpoint()
            await session.execute(delete(ProfessionalArtifactRecord).where(
                ProfessionalArtifactRecord.task_id == task_id,
                ProfessionalArtifactRecord.user_id == user_id,
            ))
            await session.delete(row)

    async def save(self, task_id, status, result):
        async with self.uow() as uow:
            row = await uow.session.get(AgentTaskRecord, task_id)
            row.status, row.result = status, result

    async def event(self, task_id, key, kind, detail):
        async with self.uow() as uow:
            await uow.session.execute(insert(AgentTaskEventRecord).values(
                id=uuid.uuid4(), task_id=task_id, event_key=key, kind=kind, detail=detail
            ).on_conflict_do_nothing(index_elements=["task_id", "event_key"]))

    async def get_event(self, task_id, key):
        async with self.uow() as uow:
            row = await uow.session.scalar(select(AgentTaskEventRecord).where(
                AgentTaskEventRecord.task_id == task_id, AgentTaskEventRecord.event_key == key))
            return row.detail if row else None

    async def begin_step(self, task_id, key, agent, tool):
        async with self.uow() as uow:
            inserted = await uow.session.scalar(insert(AgentTaskStepRecord).values(
                id=uuid.uuid4(), task_id=task_id, step_key=key, agent=agent, tool=tool,
                status="started", result={}
            ).on_conflict_do_nothing(index_elements=["task_id", "step_key"]).returning(AgentTaskStepRecord.id))
            row = await uow.session.scalar(select(AgentTaskStepRecord).where(
                AgentTaskStepRecord.task_id == task_id, AgentTaskStepRecord.step_key == key))
            if inserted is not None:
                return None
            if row.status == "started":
                if tool in self._preview_schemas:
                    # Preview creation is idempotent; it never performs the write.
                    return None
                row.status = "failed"
                row.result = {"tool": tool, "error": "上次调用在保存结果前中断，未自动重试。"}
            return row.result

    async def finish_step(self, task_id, key, result):
        async with self.uow() as uow:
            row = await uow.session.scalar(select(AgentTaskStepRecord).where(
                AgentTaskStepRecord.task_id == task_id, AgentTaskStepRecord.step_key == key))
            row.status = "failed" if result.get("error") else "complete"
            row.result = result

    @staticmethod
    def preview_dict(row):
        return {"id": str(row.id), "tool": row.tool, "arguments": row.arguments,
                "status": row.status, "expires_at": row.expires_at.isoformat(),
                "reversible": False, "result": row.result}

    async def preview(self, user_id, task_id, preview_id, arguments, *, tool="prepare_application"):
        """Create an immutable, tool-neutral confirmation envelope.

        Target validation remains command-specific; this is deliberately not a
        generic write executor.  New write commands must add their own commit
        handler before they can be registered.
        """
        schema = self._preview_schemas.get(tool)
        if schema is None:
            raise ValueError("该预览命令尚未注册提交处理器")
        clean = schema.model_validate(arguments).model_dump(mode="json")
        async with self.uow() as uow:
            s = uow.session
            job = await s.scalar(select(JobRecord).where(
                JobRecord.id == uuid.UUID(clean["job_id"]), JobRecord.user_id == user_id))
            if job is None:
                raise HTTPException(404, "目标职位不存在")
            preview_result = {}
            if tool == "save_job_analysis":
                artifact = await s.scalar(select(ProfessionalArtifactRecord).where(
                    ProfessionalArtifactRecord.id == uuid.UUID(clean["artifact_id"]),
                    ProfessionalArtifactRecord.user_id == user_id,
                    ProfessionalArtifactRecord.task_id == task_id,
                    ProfessionalArtifactRecord.kind == "job_analysis"))
                if artifact is None or artifact.target.get("job_id") != clean["job_id"]:
                    raise HTTPException(409, "岗位分析产物不属于当前任务或目标职位")
                clean["content_hash"] = artifact.content_hash
                clean["input_fingerprint"] = artifact.target.get("input_fingerprint")
                preview_result = {"artifact_id": str(artifact.id), "content": artifact.content,
                    "job": {"id": str(job.id), "company": job.company, "title": job.title}}
            await s.execute(insert(AgentActionPreviewRecord).values(
                id=preview_id, task_id=task_id, user_id=user_id,
                tool=tool, arguments=clean, status="pending", result=preview_result,
                expires_at=(await s.scalar(select(func.clock_timestamp()))) + timedelta(hours=24)
            ).on_conflict_do_nothing(index_elements=["id"]))
            row = await s.get(AgentActionPreviewRecord, preview_id)
            if row.arguments != clean or row.user_id != user_id or row.task_id != task_id:
                raise HTTPException(409, "预览内容不一致")
            return self.preview_dict(row)

    async def confirm(self, user_id, task_id, preview_id, approved):
        async with self.uow() as uow:
            s = uow.session
            row = await s.scalar(select(AgentActionPreviewRecord).where(
                AgentActionPreviewRecord.id == preview_id,
                AgentActionPreviewRecord.task_id == task_id,
                AgentActionPreviewRecord.user_id == user_id).with_for_update())
            if row is None:
                raise HTTPException(404, "预览不存在")
            if row.status == "pending":
                if row.expires_at <= await s.scalar(select(func.clock_timestamp())):
                    row.status = "expired"
                elif not approved:
                    row.status = "rejected"
                else:
                    handler = {
                        "prepare_application": self._commit_application,
                        "save_job_analysis": self._commit_job_analysis,
                    }.get(row.tool)
                    if handler is None:
                        raise HTTPException(409, "该预览没有已注册的提交处理器")
                    await handler(s, row)
                s.add(AgentTaskEventRecord(task_id=task_id, event_key=f"confirm:{row.id}",
                      kind="confirmation", detail={"preview_id": str(row.id), "status": row.status}))
            return self.preview_dict(row)

    @staticmethod
    async def _commit_application(s, row) -> None:
        args = DraftArgs.model_validate(row.arguments)
        application, _ = await ApplicationRepository(s).prepare(
            row.user_id, args.job_id, {"content": args.content}, f"agent-preview:{row.id}"
        )
        row.status = "executed"
        row.result = {"application_id": str(application.id)}

    @staticmethod
    async def _commit_job_analysis(s, row) -> None:
        args = row.arguments
        artifact = await s.scalar(select(ProfessionalArtifactRecord).where(
            ProfessionalArtifactRecord.id == uuid.UUID(args["artifact_id"]),
            ProfessionalArtifactRecord.user_id == row.user_id,
            ProfessionalArtifactRecord.task_id == row.task_id,
            ProfessionalArtifactRecord.kind == "job_analysis").with_for_update())
        job = await s.scalar(select(JobRecord).where(
            JobRecord.id == uuid.UUID(args["job_id"]), JobRecord.user_id == row.user_id).with_for_update())
        profile = await s.scalar(select(CandidateProfileRecord).where(CandidateProfileRecord.user_id == row.user_id))
        if artifact is None or job is None or profile is None or artifact.content_hash != args.get("content_hash"):
            row.status = "stale_preview"
            row.result = {**row.result, "reason": "产物或目标岗位已变化，请重新生成预览。"}
            return
        if analysis_input_fingerprint(job, profile) != args["input_fingerprint"]:
            row.status = "stale_preview"
            row.result = {**row.result, "reason": "JD 已变化，请重新生成预览。"}
            return
        content = artifact.content
        record = await s.scalar(select(JobAnalysisRecord).where(
            JobAnalysisRecord.user_id == row.user_id, JobAnalysisRecord.job_id == job.id).with_for_update())
        if record is None:
            record = JobAnalysisRecord(user_id=row.user_id, job_id=job.id, content=content)
            s.add(record)
        else:
            record.version += 1
            record.content = content
        await s.flush()
        artifact.business_record_id = record.id
        row.status = "executed"
        row.result = {**row.result, "job_analysis_id": str(record.id), "version": record.version}
