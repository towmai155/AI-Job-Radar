import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { ConfirmDialog } from "./ConfirmDialog";
import { Badge, Button, ErrorNote, Panel, SkeletonRows } from "./ui";

type Preview = { id: string; tool?: string; status: string; expires_at: string; arguments: { job_id: string; content?: string; reason?: string; artifact_id?: string }; result: { application_id?: string; job_analysis_id?: string; version?: number; reason?: string; content?: { summary?: string; matched_strengths?: string[]; skill_gaps?: string[] }; job?: { id: string; company: string; title: string } } };
type Pending = { id: string; kind: "question" | "confirmation"; question?: string; preview?: Preview };
type Trace = { kind: "model" | "tool"; name: string; status: "complete" | "failed" | "cached"; active_seconds: number; input_chars: number; output_chars: number; tokens: number | null; input_tokens: number | null; output_tokens: number | null; usage_state: "known" | "unknown" | "partial" | "none"; error?: string | null };
type Task = {
  id: string; goal: string; status: string;
  result: {
    summary?: string; error?: string; issues?: string[]; pending?: Pending[];
    artifacts?: { agent: string; summary: string; evidence: string[]; gaps: string[] }[];
    memories?: { id: string; kind: string; content: string }[];
    observability?: { traces: Trace[]; model_attempts: number; tool_attempts: number; failures: number; cached_steps: number; active_seconds: number; model_active_seconds: number; tool_active_seconds: number; tokens: number | null; input_tokens: number | null; output_tokens: number | null; usage_state: "known" | "unknown" | "partial" | "none"; memory_count: number };
    budget?: { tool_calls: number; tool_limit: number; model_calls: number; model_limit: number; active_seconds: number };
  };
  steps?: { agent: string; tool: string; status: string; result: unknown }[];
  events?: { kind: string; detail: unknown; created_at: string }[];
  previews?: Preview[];
};
const roles: Record<string, string> = { interview_prep: "面试准备", resume_evidence: "简历证据", application_planner: "投递规划" };
const statuses: Record<string, string> = { running: "执行中", waiting_user: "等待你的回复", complete: "已结束", failed: "执行中断", executed: "已保存", rejected: "已拒绝", expired: "已过期", stale_preview: "预览已失效", pending: "待确认", started: "已开始", cached: "已复用" };
const memoryKinds: Record<string, string> = { profile: "个人信息", preference: "偏好", goal: "目标", skill: "技能", constraint: "约束", other: "其他" };
const usageStates: Record<string, string> = { known: "供应商已返回", partial: "部分已返回", unknown: "未返回", none: "无调用" };

export function AgentTasksPanel({ userId, onOpenJobAnalysis }: { userId: string; onOpenJobAnalysis?: () => void }) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [task, setTask] = useState<Task | null>(null);
  const [goal, setGoal] = useState("");
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestIds = useRef(new Map<string, string>());
  const selection = useRef(0);
  const base = "/api/v1/agent-tasks";

  useEffect(() => {
    const controller = new AbortController();
    api<Task[]>(`${base}?user_id=${userId}`, { signal: controller.signal })
      .then(setTasks)
      .catch((e: Error) => { if (!controller.signal.aborted) setError(e.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [userId]);

  async function refresh() {
    setBusy(true); setError(null);
    try {
      const list = await api<Task[]>(`${base}?user_id=${userId}`);
      setTasks(list);
      if (task) setTask(await api<Task>(`${base}/${task.id}?user_id=${userId}`));
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function selectTask(id: string) {
    const version = ++selection.current;
    setTask(null); setAnswer(""); setError(null); setLoading(true);
    try {
      const detail = await api<Task>(`${base}/${id}?user_id=${userId}`);
      if (version === selection.current) setTask(detail);
    } catch (e) { if (version === selection.current) setError((e as Error).message); }
    finally { if (version === selection.current) setLoading(false); }
  }

  async function submit(path: string, payload: Record<string, unknown>) {
    setBusy(true); setError(null);
    const key = JSON.stringify([path, payload]);
    const requestId = requestIds.current.get(key) ?? crypto.randomUUID();
    requestIds.current.set(key, requestId);
    try {
      const result = await api<Task>(path, { method: "POST", body: JSON.stringify({ ...payload, user_id: userId, request_id: requestId }) });
      setTask(result); setAnswer("");
      setTasks((current) => [result, ...current.filter((item) => item.id !== result.id)].slice(0, 30));
      requestIds.current.delete(key);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function deleteTask(target: Task) {
    setBusy(true); setError(null);
    try {
      await api(`${base}/${target.id}?user_id=${userId}`, { method: "DELETE" });
      setTasks((current) => current.filter((item) => item.id !== target.id));
      if (task?.id === target.id) { setTask(null); setAnswer(""); }
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const pending = task?.result.pending?.[0];
  const budget = task?.result.budget;
  const currentPreview = task?.previews?.find((p) => p.id === pending?.preview?.id) ?? pending?.preview;

  return <Panel className="text-slate-100">
    <details>
      <summary className="cursor-pointer text-base font-semibold text-balance">协作任务 <span className="ml-2 text-xs font-normal text-slate-400">逐题模拟面试 · 简历证据 · 本地草稿</span></summary>
      <div className="mt-5 space-y-5">
        <p className="text-sm text-pretty text-slate-400">描述求职准备目标，或直接开始逐题模拟面试。系统会自动带入与目标相关的长期记忆；每轮会等待你的回答，保存本地草稿前会请你核对全文。</p>
        <form onSubmit={(event) => { event.preventDefault(); void submit(base, { goal: goal.trim() }); }} className="space-y-3">
          <label className="block text-sm" htmlFor="agent-task-goal">本次目标</label>
          <textarea id="agent-task-goal" value={goal} onChange={(event) => setGoal(event.target.value)} minLength={2} maxLength={3000} required rows={2} disabled={busy} placeholder="例如：结合我的项目经历，准备 Python 后端面试" className="w-full rounded-md border border-slate-700 bg-slate-950 p-3 text-sm" />
          <div className="flex flex-wrap gap-3"><Button type="submit" disabled={busy || loading || goal.trim().length < 2}>{busy ? "处理中…" : "开始协作任务"}</Button><Button type="button" disabled={busy || loading} onClick={() => void refresh()}>刷新任务</Button></div>
        </form>
        <ErrorNote message={error} />
        {loading && <SkeletonRows />}
        {!loading && !tasks.length && <p className="text-sm text-slate-400">还没有任务。在上方填写目标即可开始。</p>}
        {tasks.length > 0 && <div className="grid gap-5 lg:grid-cols-3">
          <nav aria-label="最近协作任务" className="max-h-96 space-y-2 overflow-y-auto">
            {tasks.map((item) => <button key={item.id} type="button" disabled={busy || loading} aria-current={task?.id === item.id ? "true" : undefined} onClick={() => void selectTask(item.id)} className="block w-full rounded-md border border-slate-700 p-3 text-left aria-current:border-slate-400"><span className="block truncate text-sm">{item.goal}</span><span className="mt-1 block text-xs text-slate-400">{statuses[item.status] ?? item.status}</span></button>)}
          </nav>
          <div className="min-w-0 space-y-4 lg:col-span-2" aria-live="polite" aria-busy={busy}>
            {!task && <p className="text-sm text-slate-400">选择一个任务查看结果或继续处理。</p>}
            {task && <>
              <div className="flex flex-wrap items-center gap-3"><h3 className="min-w-0 flex-1 text-base font-semibold text-balance">{task.goal}</h3><Badge>{statuses[task.status] ?? task.status}</Badge>{(task.status === "complete" || task.status === "failed") && <ConfirmDialog trigger={<Button disabled={busy} className="min-h-8 bg-[#d94464] px-3 text-xs hover:bg-[#c63757]">删除任务</Button>} title="删除这条协作任务？" detail="将删除任务记录、执行步骤、事件、预览、checkpoint 和任务产物，无法恢复。已写入岗位分析或投递业务记录不会被删除。" confirmLabel="确认删除" onConfirm={() => void deleteTask(task)} />}</div>
              {budget && <p className="text-xs text-slate-400 tabular-nums">工具 {budget.tool_calls}/{budget.tool_limit} · 模型 {budget.model_calls}/{budget.model_limit} · 执行 {budget.active_seconds.toFixed(1)} 秒</p>}
              {task.result.observability && <details className="rounded-md border border-slate-700 bg-slate-950/40 p-3" open>
                <summary className="cursor-pointer text-sm font-semibold text-balance">可观测性 <span className="ml-2 text-xs font-normal text-slate-400">{task.result.observability.model_attempts} 次模型 · {task.result.observability.tool_attempts} 次工具 · {task.result.observability.active_seconds.toFixed(1)} 秒</span></summary>
                <div className="mt-3 grid gap-2 text-xs text-slate-300 sm:grid-cols-2 lg:grid-cols-4">
                  <p className="tabular-nums">模型耗时：{task.result.observability.model_active_seconds.toFixed(1)} 秒</p>
                  <p className="tabular-nums">工具耗时：{task.result.observability.tool_active_seconds.toFixed(1)} 秒</p>
                  <p className="tabular-nums">失败：{task.result.observability.failures} 次 · 复用：{task.result.observability.cached_steps} 次</p>
                  <p className="tabular-nums">输入 Token：{task.result.observability.input_tokens ?? "未知"}</p>
                  <p className="tabular-nums">输出 Token：{task.result.observability.output_tokens ?? "未知"}</p>
                  <p className="tabular-nums">总 Token：{task.result.observability.tokens ?? "未知"}（{usageStates[task.result.observability.usage_state] ?? task.result.observability.usage_state}）</p>
                </div>
                {!!task.result.observability.traces.length && <ol className="mt-3 space-y-2 border-t border-slate-800 pt-3">{task.result.observability.traces.map((trace, index) => <li key={`${trace.kind}-${trace.name}-${index}`} className="text-xs text-slate-400"><div className="flex flex-wrap gap-x-2 gap-y-1"><span className="text-slate-200">{trace.kind === "model" ? "模型" : "工具"} · {trace.name}</span><span>{statuses[trace.status] ?? trace.status}</span><span className="tabular-nums">{trace.active_seconds.toFixed(3)} 秒</span><span className="tabular-nums">输入 {trace.input_chars} 字符 · 输出 {trace.output_chars} 字符</span>{trace.input_tokens != null && <span className="tabular-nums">输入 {trace.input_tokens} Token</span>}{trace.output_tokens != null && <span className="tabular-nums">输出 {trace.output_tokens} Token</span>}{trace.tokens != null && <span className="tabular-nums">合计 {trace.tokens} Token</span>}</div>{trace.error && <p className="mt-1 text-amber-200">{trace.error}</p>}</li>)}</ol>}
              </details>}
              {!!task.result.memories?.length && <section className="space-y-2 rounded-md border border-slate-700 bg-slate-950/40 p-3" aria-label="本次任务自动应用的长期记忆">
                <div className="flex items-center justify-between gap-3"><h4 className="text-sm font-semibold text-balance">已自动应用的长期记忆</h4><span className="text-xs text-slate-400 tabular-nums">{task.result.memories.length} 条</span></div>
                <ul className="space-y-1.5 text-sm text-slate-300">{task.result.memories.map((memory) => <li key={memory.id} className="break-words leading-5"><span className="mr-2 rounded border border-slate-700 px-1.5 py-0.5 text-xs text-slate-400">{memoryKinds[memory.kind] ?? memory.kind}</span>{memory.content}</li>)}</ul>
              </section>}
              <ErrorNote message={task.result.error ?? null} />
              {task.result.issues?.map((issue, index) => <p key={index} className="text-sm text-amber-200">{issue}</p>)}
              {pending?.kind === "question" && <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void submit(`${base}/${task.id}/resume`, { interrupt_id: pending.id, answer: answer.trim() }); }}>
                <label htmlFor="agent-task-answer" className="block text-sm">{pending.question}</label>
                <textarea id="agent-task-answer" required maxLength={3000} value={answer} disabled={busy} onChange={(event) => setAnswer(event.target.value)} className="w-full rounded-md border border-slate-700 bg-slate-950 p-3 text-sm" />
                <Button disabled={busy || !answer.trim()}>提交回复并继续</Button>
              </form>}
              {pending?.kind === "confirmation" && currentPreview && <section className="space-y-3 rounded-md border border-amber-800 p-4" aria-label={currentPreview.tool === "save_job_analysis" ? "岗位分析确认" : "本地草稿确认"}>
                <h4 className="font-semibold text-balance">{currentPreview.tool === "save_job_analysis" ? "确认保存岗位分析" : "核对后保存本地草稿"}</h4>
                <p className="text-sm text-pretty text-slate-300">{currentPreview.tool === "save_job_analysis" ? `${currentPreview.result.job?.company ?? ""} ${currentPreview.result.job?.title ?? ""}` : currentPreview.arguments.reason}</p>
                <p className="break-all text-xs text-slate-400">目标职位：{currentPreview.arguments.job_id}</p>
                <p className="whitespace-pre-wrap break-words rounded bg-slate-950 p-3 text-sm leading-6">{currentPreview.tool === "save_job_analysis" ? currentPreview.result.content?.summary : currentPreview.arguments.content}</p>
                {currentPreview.tool === "save_job_analysis" && <><div className="grid gap-2 text-sm text-slate-300 sm:grid-cols-2"><p>匹配优势：{currentPreview.result.content?.matched_strengths?.join("；") || "暂无"}</p><p>能力缺口：{currentPreview.result.content?.skill_gaps?.join("；") || "暂无"}</p></div><details><summary className="cursor-pointer text-xs text-slate-400">查看完整待保存内容</summary><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-slate-950 p-3 text-xs text-slate-300">{JSON.stringify(currentPreview.result.content, null, 2)}</pre></details></>}
                <p className="text-xs text-slate-400">有效期至 {new Date(currentPreview.expires_at).toLocaleString()}。保存后暂不提供撤销入口。</p>
                {currentPreview.status !== "pending" && <p className="text-sm">预览状态：{statuses[currentPreview.status]}</p>}
                <div className="flex flex-wrap gap-3"><Button disabled={busy} onClick={() => void submit(`${base}/${task.id}/resume`, { interrupt_id: pending.id, preview_id: currentPreview.id, approved: true })}>确认保存</Button><Button disabled={busy} onClick={() => void submit(`${base}/${task.id}/resume`, { interrupt_id: pending.id, preview_id: currentPreview.id, approved: false })}>拒绝并继续</Button></div>
              </section>}
              {(task.status === "failed" || task.status === "running") && !pending && <Button disabled={busy} onClick={() => void submit(`${base}/${task.id}/resume`, {})}>从已保存步骤恢复</Button>}
              {task.result.artifacts?.map((artifact) => <section key={artifact.agent} className="space-y-2 border-t border-slate-700 pt-3"><h4 className="text-sm font-semibold text-balance">{roles[artifact.agent]}</h4><p className="whitespace-pre-wrap text-sm leading-6 text-pretty">{artifact.summary}</p>{artifact.gaps.length > 0 && <ul className="list-disc space-y-1 pl-5 text-sm text-amber-200">{artifact.gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul>}{artifact.evidence.length > 0 && <details><summary className="cursor-pointer text-xs text-slate-400">证据引用</summary><ul className="mt-2 space-y-1 break-all text-xs text-slate-400">{artifact.evidence.map((id) => <li key={id}>{id}</li>)}</ul></details>}</section>)}
              {task.previews?.filter((p) => p.status !== "pending").map((preview) => preview.tool === "save_job_analysis" ? <div key={preview.id} className="flex flex-wrap items-center gap-2 text-sm"><span>岗位分析：{statuses[preview.status] ?? preview.status}{preview.result.job_analysis_id ? ` · ${preview.result.job_analysis_id} · v${preview.result.version}` : ""}{preview.result.reason ? ` · ${preview.result.reason}` : ""}</span>{preview.status === "executed" && onOpenJobAnalysis && <Button className="min-h-8 px-2 text-xs" onClick={onOpenJobAnalysis}>在岗位分析页查看</Button>}</div> : <p key={preview.id} className="break-all text-sm">本地草稿：{statuses[preview.status]}{preview.result.application_id ? ` · ${preview.result.application_id}` : ""}</p>)}
              {!!task.steps?.length && <details><summary className="cursor-pointer text-sm">执行步骤与工具结果</summary><ol className="mt-3 space-y-3">{task.steps.map((step, index) => <li key={index} className="text-sm"><span>{index + 1}. {roles[step.agent] ?? step.agent} · {step.tool} · {statuses[step.status] ?? step.status}</span><pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded bg-slate-950 p-2 text-xs text-slate-400">{JSON.stringify(step.result, null, 2)}</pre></li>)}</ol></details>}
              {!!task.events?.length && <details><summary className="cursor-pointer text-sm">任务事件</summary><ol className="mt-2 space-y-2 text-xs text-slate-400">{task.events.map((event, i) => <li key={i}>{new Date(event.created_at).toLocaleString()} · {event.kind}</li>)}</ol></details>}
            </>}
          </div>
        </div>}
      </div>
    </details>
  </Panel>;
}
