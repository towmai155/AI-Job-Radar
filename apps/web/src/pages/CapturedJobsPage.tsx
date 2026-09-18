import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  BadgeCheck,
  CircleSlash2,
  LoaderCircle,
  MapPin,
  Search,
  Sparkles,
  Trash2,
  UserRoundCheck,
} from "lucide-react";
import { Badge, Button, EmptyState, ErrorNote, Panel, SkeletonRows } from "../components/ui";
import { api } from "../lib/api";
import type { JobCapture, JobCaptureStatus } from "../types";

const fieldClass = "min-h-10 rounded-md border border-[#242e47] bg-[#080b16] px-3 text-sm text-slate-100 focus:border-[#5965f3] focus:outline-none";
const statusCopy: Record<JobCaptureStatus, string> = {
  captured: "已收录",
  recommended: "推荐",
  contacted: "已手动联系",
  ignored: "已忽略",
};

export function CapturedJobsPage({ userId }: { userId: string }) {
  const [captures, setCaptures] = useState<JobCapture[]>([]);
  const [query, setQuery] = useState("");
  const [minimumScore, setMinimumScore] = useState("0");
  const [sortBy, setSortBy] = useState<"composite_score" | "match_score">("composite_score");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        user_id: userId,
        limit: "100",
        minimum_score: minimumScore,
        sort_by: sortBy,
      });
      if (query.trim()) params.set("query", query.trim());
      setCaptures(await api<JobCapture[]>(`/api/v1/job-captures?${params}`));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setLoading(false);
    }
  }, [minimumScore, query, sortBy, userId]);

  useEffect(() => {
    const timeout = window.setTimeout(() => void load(), 180);
    return () => window.clearTimeout(timeout);
  }, [load]);

  const metrics = useMemo(() => ({
    total: captures.length,
    recommended: captures.filter((item) => item.composite_score >= 70 && item.status !== "ignored").length,
    activeHr: captures.filter((item) => (item.hr_active_score ?? 0) >= 65).length,
  }), [captures]);

  async function updateStatus(capture: JobCapture, status: JobCaptureStatus) {
    setBusyId(capture.id);
    setError(null);
    try {
      const updated = await api<JobCapture>(`/api/v1/job-captures/${capture.id}/status`, {
        method: "POST",
        body: JSON.stringify({ user_id: userId, status }),
      });
      setCaptures((current) => current.map((item) => item.id === updated.id ? updated : item));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function deleteCapture(capture: JobCapture) {
    if (!window.confirm(`删除“${capture.job_title}”的岗位雷达记录？此操作不能撤销。`)) return;
    setBusyId(capture.id);
    setError(null);
    try {
      await api<void>(`/api/v1/job-captures/${capture.id}?user_id=${encodeURIComponent(userId)}`, {
        method: "DELETE",
      });
      setCaptures((current) => current.filter((item) => item.id !== capture.id));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-5">
      <section className="relative overflow-hidden rounded-[12px] border border-[#26304c] bg-[#0a0f1d] p-5 md:p-6">
        <div aria-hidden="true" className="absolute -right-20 -top-28 size-72 rounded-full bg-[#5965f3]/12 blur-3xl" />
        <div className="relative grid gap-6 xl:grid-cols-[1fr_auto] xl:items-end">
          <div className="max-w-2xl">
            <div className="flex items-center gap-2 text-[11px] font-semibold tracking-[0.18em] text-[#8791ff]">
              <Sparkles className="size-4" /> CAPTURE RADAR
            </div>
            <h2 className="mt-3 text-2xl font-semibold tracking-[-0.02em] text-white">把浏览器里值得看的岗位，收进一张可解释的优先级地图</h2>
            <p className="mt-2 max-w-xl text-sm leading-6 text-[#8d97ad]">匹配分来自候选人资料与 JD，HR 活跃度仅在页面明确显示时参与综合指数。所有联系动作仍由你手动完成。</p>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <Metric label="当前结果" value={metrics.total} />
            <Metric label="优先关注" value={metrics.recommended} />
            <Metric label="活跃 HR" value={metrics.activeHr} />
          </div>
        </div>
      </section>

      <Panel className="border-[#26304c] bg-[#0b0f1d] p-4">
        <div className="grid gap-3 md:grid-cols-[minmax(16rem,1fr)_11rem_12rem_auto]">
          <label className="relative">
            <span className="sr-only">搜索职位或公司</span>
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[#667087]" />
            <input className={`${fieldClass} w-full pl-9`} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索职位或公司" />
          </label>
          <label>
            <span className="sr-only">最低分数</span>
            <select className={`${fieldClass} w-full`} value={minimumScore} onChange={(event) => setMinimumScore(event.target.value)}>
              <option value="0">全部分数</option>
              <option value="55">55 分以上</option>
              <option value="70">70 分以上</option>
              <option value="85">85 分以上</option>
            </select>
          </label>
          <label>
            <span className="sr-only">排序方式</span>
            <select className={`${fieldClass} w-full`} value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)}>
              <option value="composite_score">综合指数排序</option>
              <option value="match_score">匹配分排序</option>
            </select>
          </label>
          <Button onClick={() => void load()} disabled={loading} className="bg-[#151c32] ring-1 ring-[#303b60] hover:bg-[#1b2340]">
            {loading && <LoaderCircle className="size-4 animate-spin" />}刷新
          </Button>
        </div>
      </Panel>

      <ErrorNote message={error} />
      {loading ? <Panel><SkeletonRows /></Panel> : !captures.length ? (
        <Panel><EmptyState title="还没有捕获岗位" detail="安装 extension 目录中的浏览器插件，在岗位详情页点击“分析当前岗位”，结果会出现在这里。" /></Panel>
      ) : (
        <div className="grid gap-4 2xl:grid-cols-2">
          {captures.map((capture, index) => (
            <CaptureCard key={capture.id} capture={capture} index={index} busy={busyId === capture.id} onStatus={updateStatus} onDelete={deleteCapture} />
          ))}
        </div>
      )}
    </div>
  );
}

function CaptureCard({ capture, index, busy, onStatus, onDelete }: { capture: JobCapture; index: number; busy: boolean; onStatus: (capture: JobCapture, status: JobCaptureStatus) => Promise<void>; onDelete: (capture: JobCapture) => Promise<void> }) {
  const matched = capture.score_breakdown.skills?.matched ?? [];
  const missing = capture.score_breakdown.skills?.missing ?? [];
  return (
    <article className="group overflow-hidden rounded-[12px] border border-[#242e47] bg-[#0b0f1d] transition-colors hover:border-[#3b4770]">
      <div className="grid grid-cols-[5.5rem_1fr]">
        <div className="flex flex-col items-center justify-center border-r border-[#222b43] bg-[#080c18] px-3 py-5">
          <span className="font-mono text-[10px] text-[#606b84]">#{String(index + 1).padStart(2, "0")}</span>
          <span className="mt-2 text-4xl font-semibold tabular-nums tracking-[-0.06em] text-white">{capture.composite_score}</span>
          <span className="mt-1 text-[10px] font-semibold text-[#7a84ff]">综合指数</span>
          <div className="mt-4 h-1.5 w-full overflow-hidden rounded-full bg-[#1a2236]">
            <div className="h-full rounded-full bg-[#6873ff]" style={{ width: `${capture.composite_score}%` }} />
          </div>
        </div>
        <div className="min-w-0 p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="truncate text-lg font-semibold text-white">{capture.job_title}</h3>
                <Badge tone={capture.composite_score >= 70 ? "green" : "stone"}>{statusCopy[capture.status]}</Badge>
              </div>
              <p className="mt-1 text-sm text-[#9aa4b9]">{companyLabel(capture.company)} · {salaryLabel(capture.salary)}</p>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#707b93]">
                <span className="inline-flex items-center gap-1"><MapPin className="size-3.5" />{capture.location || "地点未知"}</span>
                <span className="inline-flex items-center gap-1"><Activity className="size-3.5" />{capture.hr_status || "HR 活跃度未知"}</span>
                <span>匹配分 {capture.match_score}</span>
              </div>
            </div>
            {capture.job_url && <a className="inline-flex min-h-9 items-center gap-1 rounded-md border border-[#2c3653] px-3 text-xs font-semibold text-[#b4bcff] hover:bg-[#151c32]" href={capture.job_url} target="_blank" rel="noreferrer">打开原岗位<ArrowUpRight className="size-3.5" /></a>}
          </div>

          <p className="mt-4 border-l-2 border-[#5965f3] pl-3 text-sm leading-6 text-[#bdc5d6]">{capture.recommendation}</p>
          <div className="mt-4 flex flex-wrap gap-1.5">
            {matched.slice(0, 5).map((tag) => <Badge key={tag} tone="green">{tag}</Badge>)}
            {missing.slice(0, 4).map((tag) => <Badge key={tag} tone="orange">缺 {tag}</Badge>)}
            {!matched.length && !missing.length && capture.job_tags.slice(0, 6).map((tag) => <Badge key={tag}>{tag}</Badge>)}
          </div>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-[#202941] pt-4">
            <span className="text-xs text-[#667087]">{capture.hr_name ? `${capture.hr_name} · ` : ""}{new Date(capture.updated_at).toLocaleString("zh-CN")}</span>
            <div className="flex flex-wrap gap-2">
              <StatusButton disabled={busy} active={capture.status === "recommended"} onClick={() => void onStatus(capture, "recommended")} icon={<BadgeCheck className="size-3.5" />}>推荐</StatusButton>
              <StatusButton disabled={busy} active={capture.status === "contacted"} onClick={() => void onStatus(capture, "contacted")} icon={<UserRoundCheck className="size-3.5" />}>标记已联系</StatusButton>
              <StatusButton disabled={busy} active={capture.status === "ignored"} onClick={() => void onStatus(capture, "ignored")} icon={<CircleSlash2 className="size-3.5" />}>忽略</StatusButton>
              <button type="button" disabled={busy} onClick={() => void onDelete(capture)} className="inline-flex min-h-9 items-center gap-1.5 rounded-md border border-[#633044] px-3 text-xs font-semibold text-[#ff9ab0] hover:bg-[#2d111d] disabled:cursor-not-allowed disabled:opacity-50" aria-label={`删除岗位：${capture.job_title}`}>
                <Trash2 aria-hidden="true" className="size-3.5" />删除
              </button>
            </div>
          </div>
        </div>
      </div>
    </article>
  );
}

function StatusButton({ active, icon, children, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { active: boolean; icon: React.ReactNode }) {
  return <button type="button" className={`inline-flex min-h-9 items-center gap-1.5 rounded-md border px-3 text-xs font-semibold ${active ? "border-[#5965f3] bg-[#151c32] text-white" : "border-[#29334c] text-[#8d97ad] hover:bg-[#111629] hover:text-white"}`} {...props}>{icon}{children}</button>;
}

function Metric({ label, value }: { label: string; value: number }) {
  return <div className="min-w-24 rounded-lg border border-[#29334c] bg-[#080c18]/85 px-4 py-3"><p className="text-2xl font-semibold tabular-nums text-white">{value}</p><p className="mt-0.5 text-[10px] text-[#707b93]">{label}</p></div>;
}

function companyLabel(value: string) {
  return value === "公司" ? "公司信息待确认" : value;
}

function salaryLabel(value: string | null) {
  return !value || /[\uE000-\uF8FF]/.test(value) ? "薪资待确认" : value;
}
