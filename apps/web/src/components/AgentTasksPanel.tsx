import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { Badge, Button, ErrorNote, Panel, SkeletonRows } from "./ui";

type Preview = { id: string; status: string; expires_at: string; arguments: { job_id: string; content: string; reason: string }; result: { application_id?: string } };
type Pending = { id: string; kind: "question" | "confirmation"; question?: string; preview?: Preview };
type Task = {
  id: string; goal: string; status: string;
  result: {
    summary?: string; error?: string; issues?: string[]; pending?: Pending[];
    artifacts?: { agent: string; summary: string; evidence: string[]; gaps: string[] }[];
    budget?: { tool_calls: number; tool_limit: number; model_calls: number; model_limit: number; active_seconds: number };
  };
  steps?: { agent: string; tool: string; status: string; result: unknown }[];
  events?: { kind: string; detail: unknown; created_at: string }[];
  previews?: Preview[];
};
const roles: Record<string, string> = { interview_prep: "面试准备", resume_evidence: "简历证据", application_planner: "投递规划" };
const statuses: Record<string, string> = { running: "执行中", waiting_user: "等待你的回复", complete: "已结束", failed: "执行中断", executed: "已保存", rejected: "已拒绝", expired: "已过期", pending: "待确认", started: "已开始" };

export function AgentTasksPanel({ userId }: { userId: string }) {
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

  const pending = task?.result.pending?.[0];
  const budget = task?.result.budget;
  const currentPreview = task?.previews?.find((p) => p.id === pending?.preview?.id) ?? pending?.preview;

  return <Panel className="text-slate-100">
    <details>
      <summary className="cursor-pointer text-base font-semibold text-balance">协作任务 <span className="ml-2 text-xs font-normal text-slate-400">面试准备 · 简历证据 · 本地草稿</span></summary>
      <div className="mt-5 space-y-5">
        <p className="text-sm text-pretty text-slate-400">描述求职准备目标，查看每一步的证据和结果。保存本地草稿前会请你核对全文。</p>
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
              <div className="flex flex-wrap items-center gap-3"><h3 className="text-base font-semibold text-balance">{task.goal}</h3><Badge>{statuses[task.status] ?? task.status}</Badge></div>
              {budget && <p className="text-xs text-slate-400 tabular-nums">工具 {budget.tool_calls}/{budget.tool_limit} · 模型 {budget.model_calls}/{budget.model_limit} · 执行 {budget.active_seconds.toFixed(1)} 秒</p>}
              <ErrorNote message={task.result.error ?? null} />
              {task.result.issues?.map((issue, index) => <p key={index} className="text-sm text-amber-200">{issue}</p>)}
              {pending?.kind === "question" && <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void submit(`${base}/${task.id}/resume`, { interrupt_id: pending.id, answer: answer.trim() }); }}>
                <label htmlFor="agent-task-answer" className="block text-sm">{pending.question}</label>
                <textarea id="agent-task-answer" required maxLength={3000} value={answer} disabled={busy} onChange={(event) => setAnswer(event.target.value)} className="w-full rounded-md border border-slate-700 bg-slate-950 p-3 text-sm" />
                <Button disabled={busy || !answer.trim()}>提交回复并继续</Button>
              </form>}
              {pending?.kind === "confirmation" && currentPreview && <section className="space-y-3 rounded-md border border-amber-800 p-4" aria-label="本地草稿确认">
                <h4 className="font-semibold text-balance">核对后保存本地草稿</h4>
                <p className="text-sm text-pretty text-slate-300">{currentPreview.arguments.reason}</p>
                <p className="break-all text-xs text-slate-400">目标职位：{currentPreview.arguments.job_id}</p>
                <p className="whitespace-pre-wrap break-words rounded bg-slate-950 p-3 text-sm leading-6">{currentPreview.arguments.content}</p>
                <p className="text-xs text-slate-400">有效期至 {new Date(currentPreview.expires_at).toLocaleString()}。保存后暂不提供撤销入口。</p>
                {currentPreview.status !== "pending" && <p className="text-sm">预览状态：{statuses[currentPreview.status]}</p>}
                <div className="flex flex-wrap gap-3"><Button disabled={busy} onClick={() => void submit(`${base}/${task.id}/resume`, { interrupt_id: pending.id, preview_id: currentPreview.id, approved: true })}>确认保存</Button><Button disabled={busy} onClick={() => void submit(`${base}/${task.id}/resume`, { interrupt_id: pending.id, preview_id: currentPreview.id, approved: false })}>拒绝并继续</Button></div>
              </section>}
              {(task.status === "failed" || task.status === "running") && !pending && <Button disabled={busy} onClick={() => void submit(`${base}/${task.id}/resume`, {})}>从已保存步骤恢复</Button>}
              {task.result.artifacts?.map((artifact) => <section key={artifact.agent} className="space-y-2 border-t border-slate-700 pt-3"><h4 className="text-sm font-semibold text-balance">{roles[artifact.agent]}</h4><p className="whitespace-pre-wrap text-sm leading-6 text-pretty">{artifact.summary}</p>{artifact.gaps.length > 0 && <ul className="list-disc space-y-1 pl-5 text-sm text-amber-200">{artifact.gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul>}{artifact.evidence.length > 0 && <details><summary className="cursor-pointer text-xs text-slate-400">证据引用</summary><ul className="mt-2 space-y-1 break-all text-xs text-slate-400">{artifact.evidence.map((id) => <li key={id}>{id}</li>)}</ul></details>}</section>)}
              {task.previews?.filter((p) => p.status !== "pending").map((preview) => <p key={preview.id} className="break-all text-sm">本地草稿：{statuses[preview.status]}{preview.result.application_id ? ` · ${preview.result.application_id}` : ""}</p>)}
              {!!task.steps?.length && <details><summary className="cursor-pointer text-sm">执行步骤与工具结果</summary><ol className="mt-3 space-y-3">{task.steps.map((step, index) => <li key={index} className="text-sm"><span>{index + 1}. {roles[step.agent] ?? step.agent} · {step.tool} · {statuses[step.status] ?? step.status}</span><pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded bg-slate-950 p-2 text-xs text-slate-400">{JSON.stringify(step.result, null, 2)}</pre></li>)}</ol></details>}
              {!!task.events?.length && <details><summary className="cursor-pointer text-sm">任务事件</summary><ol className="mt-2 space-y-2 text-xs text-slate-400">{task.events.map((event, i) => <li key={i}>{new Date(event.created_at).toLocaleString()} · {event.kind}</li>)}</ol></details>}
            </>}
          </div>
        </div>}
      </div>
    </details>
  </Panel>;
}
