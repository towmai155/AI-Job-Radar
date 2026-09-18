import { useCallback, useEffect, useMemo, useState } from "react";
import { BriefcaseBusiness, Search } from "lucide-react";
import { Badge, Button, EmptyState, ErrorNote, Panel } from "../components/ui";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { api } from "../lib/api";
import type { Job } from "../types";

const fieldClass = "min-h-10 w-full rounded-md border border-[#242e47] bg-[#080b16] px-3 py-2 text-sm text-slate-100 placeholder:text-[#667087] focus:border-[#5965f3] focus:outline-none";

export function LocalJobsPage({ userId }: { userId: string }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [jobDetail, setJobDetail] = useState<Job | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({ user_id: userId, limit: "100" });
      if (query.trim()) params.set("query", query.trim());
      const nextJobs = await api<Job[]>(`/api/v1/jobs?${params}`);
      setJobs(nextJobs);
      setSelectedJobId((current) => nextJobs.some((job) => job.id === current) ? current : nextJobs[0]?.id || "");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, [query, userId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!selectedJobId) { setJobDetail(null); return; }
    let active = true;
    setDetailLoading(true);
    api<Job>(`/api/v1/jobs/${selectedJobId}?user_id=${userId}`)
      .then((result) => { if (active) setJobDetail(result); })
      .catch((reason: Error) => { if (active) setError(reason.message); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [selectedJobId, userId]);

  const cities = useMemo(
    () => new Set(jobs.map((job) => job.city).filter(Boolean)).size,
    [jobs],
  );
  const selectedJob = jobs.find((job) => job.id === selectedJobId) || null;

  async function deleteJob(job: Job) {
    setBusy(true);
    setError(null);
    try {
      await api<void>(`/api/v1/jobs/${job.id}?user_id=${userId}`, { method: "DELETE" });
      setJobDetail(null);
      setSelectedJobId("");
      setNotice("职位已删除。");
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function refreshTags(job: Job) {
    setBusy(true);
    setError(null);
    try {
      const refreshed = await api<Job>(
        `/api/v1/jobs/${job.id}/extract-fields?user_id=${userId}`,
        { method: "POST" },
      );
      setJobs((current) => current.map((item) => item.id === refreshed.id ? refreshed : item));
      setJobDetail(refreshed);
      setNotice("已重新提取技能标签和职责。");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }


  return (
    <div className="space-y-5">
      <div className="grid max-w-xl grid-cols-2 gap-3">
        <Metric label="本地职位" value={jobs.length} />
        <Metric label="覆盖城市" value={cities} />
      </div>

      <ErrorNote message={error} />
      {notice && <div className="rounded-md border border-emerald-800/60 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-300">{notice}</div>}

      <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">本地职位库</h2>
            <p className="mt-1 text-xs text-[#7f899f]">搜索和查看已导入的职位、职责与技术要求。</p>
          </div>
          <label className="relative w-full sm:w-72">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[#667087]" />
            <input className={`${fieldClass} pl-9`} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索职位或公司" />
          </label>
        </div>
        {!jobs.length ? (
          <div className="mt-5"><EmptyState title="职位库还是空的" detail="通过浏览器插件捕获岗位后，结构化 JD 会自动出现在这里，可继续用于岗位分析与模拟面试。" /></div>
        ) : (
          <div className="mt-5 grid gap-3 xl:grid-cols-2">
            {jobs.map((job) => (
                <button key={job.id} onClick={() => setSelectedJobId(job.id)} aria-pressed={selectedJobId === job.id} className={`cursor-pointer rounded-lg border bg-[#080b16] p-4 text-left ${selectedJobId === job.id ? "border-[#5965f3]" : "border-[#222b43]"}`}>
                  <div className="flex items-start justify-between gap-4">
                    <div className="min-w-0">
                      <h3 className="truncate font-semibold text-white">{job.title}</h3>
                      <p className="mt-1 text-sm text-[#8d97ad]">{job.company} · {job.city || "城市未填写"}</p>
                    </div>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {job.requirements.slice(0, 6).map((item) => <Badge key={item} tone="stone">{item}</Badge>)}
                  </div>
                  <div className="mt-4 border-t border-[#202941] pt-3 text-xs leading-5 text-[#7f899f]">
                    {job.responsibilities[0] || "暂无结构化职责，请在岗位深度分析中查看完整 JD。"}
                  </div>
                </button>
            ))}
          </div>
        )}
      </Panel>
      {selectedJob && <><div className="flex justify-end"><Button onClick={() => void refreshTags(selectedJob)} disabled={busy || detailLoading} className="bg-[#151c32] ring-1 ring-[#303b60] hover:bg-[#1b2340]">重新提取标签</Button></div><JobDetail job={jobDetail?.id === selectedJob.id ? jobDetail : selectedJob} loading={detailLoading} deleting={busy} onDelete={() => void deleteJob(selectedJob)} /></>}
    </div>
  );
}

function JobDetail({ job, loading, deleting, onDelete }: { job: Job; loading: boolean; deleting: boolean; onDelete: () => void }) {
  return <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100" aria-busy={loading || deleting}><div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs text-[#7f899f]">职位详情</p><h2 className="mt-1 text-xl font-semibold text-balance">{job.title}</h2><p className="mt-1 text-sm text-[#9ca6bb]">{job.company} · {job.city || "城市未填写"}</p></div><div className="flex items-center gap-3">{job.source_url && <a href={job.source_url} target="_blank" rel="noreferrer" className="text-sm font-medium text-[#8c97ff] underline decoration-[#46538c] underline-offset-4 hover:text-white">打开职位来源</a>}<ConfirmDialog trigger={<Button disabled={deleting} className="bg-[#d94464] hover:bg-[#c63757]">删除职位</Button>} title="删除这个职位？" detail="将永久删除该职位及其关联的投递、分析与其他级联数据，无法恢复。" confirmLabel="确认删除" onConfirm={onDelete} /></div></div><div className="mt-5 grid gap-5 border-t border-[#222b43] pt-5 lg:grid-cols-2"><section><h3 className="text-sm font-semibold">技术要求</h3><div className="mt-3 flex flex-wrap gap-2">{job.requirements.length ? job.requirements.map((item) => <Badge key={item} tone="stone">{item}</Badge>) : <p className="text-sm text-[#7f899f]">暂无结构化要求</p>}</div></section><section><h3 className="text-sm font-semibold">职责</h3><ul className="mt-3 space-y-2 text-sm leading-6 text-[#b8c0d1]">{job.responsibilities.length ? job.responsibilities.map((item) => <li key={item}>• {item}</li>) : <li className="text-[#7f899f]">暂无结构化职责</li>}</ul></section></div><section className="mt-5 border-t border-[#222b43] pt-5"><h3 className="text-sm font-semibold">原始 JD</h3><p className="mt-3 max-h-80 overflow-y-auto whitespace-pre-wrap rounded-md bg-[#080b16] p-4 text-sm leading-6 text-[#b8c0d1]">{loading ? "正在读取完整 JD…" : job.raw_text}</p></section></Panel>;
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-[#26304c] bg-[#0b0f1d] p-5">
      <BriefcaseBusiness className="size-4 text-[#7a84ff]" />
      <p className="mt-4 text-3xl font-semibold tabular-nums text-white">{value}</p>
      <p className="mt-1 text-xs text-[#7f899f]">{label}</p>
    </div>
  );
}
