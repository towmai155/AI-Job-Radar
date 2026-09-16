import { useEffect, useState } from "react";
import { FileText, Sparkles } from "lucide-react";
import { Button, EmptyState, ErrorNote, Panel, SkeletonRows } from "../components/ui";
import { api } from "../lib/api";
import type { Job } from "../types";

type JobAnalysis = {
  id: string;
  job_id: string;
  content: {
    summary: string;
    matched_strengths: string[];
    skill_gaps: string[];
    resume_suggestions: string[];
    self_introduction: string;
    project_pitch: string[];
    interview_focus: string[];
  };
  version: number;
};

export function JobAnalysisPage({ userId }: { userId: string }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [analyses, setAnalyses] = useState<JobAnalysis[]>([]);
  const [selected, setSelected] = useState<JobAnalysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      api<Job[]>(`/api/v1/jobs?user_id=${userId}`),
      api<JobAnalysis[]>(`/api/v1/job-analyses?user_id=${userId}`),
    ])
      .then(([nextJobs, nextAnalyses]) => {
        if (!active) return;
        setJobs(nextJobs);
        setAnalyses(nextAnalyses);
        setSelected(nextAnalyses[0] || null);
      })
      .catch((reason: Error) => { if (active) setError(reason.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [userId]);

  const analysesByJob = Object.fromEntries(analyses.map((analysis) => [analysis.job_id, analysis]));
  const selectedJob = selected ? jobs.find((job) => job.id === selected.job_id) || null : null;

  async function generate(job: Job) {
    setBusyJobId(job.id);
    setError(null);
    setNotice(null);
    try {
      const result = await api<JobAnalysis>(`/api/v1/job-analyses/${job.id}/generate`, {
        method: "POST",
        body: JSON.stringify({ user_id: userId }),
      });
      setAnalyses((current) => [result, ...current.filter((item) => item.job_id !== result.job_id)]);
      setSelected(result);
      setNotice(result.version > 1 ? `岗位分析已更新至 v${result.version}。` : "岗位深度分析已生成并保存在本地。");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusyJobId(null);
    }
  }

  return <div className="space-y-4">
    <div aria-live="polite" aria-atomic="true">
      <ErrorNote message={error} />
      {notice && <p role="status" className="rounded-md border border-emerald-500/20 bg-emerald-500/10 p-3 text-sm text-emerald-300">{notice}</p>}
    </div>
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(22rem,0.8fr)]">
      <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100" aria-busy={loading}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h2 className="text-lg font-semibold text-balance">选择分析岗位</h2><p className="mt-1 text-sm text-pretty text-[#7f899f]">分析使用当前 JD 与候选人资料，不生成匹配分。</p></div>
          <p className="font-mono text-xs tabular-nums text-[#7f899f]">已分析 {analyses.length} 个岗位</p>
        </div>
        {loading ? <div className="mt-5"><SkeletonRows /></div> : !jobs.length ? <div className="mt-5"><EmptyState title="还没有职位" detail="先到职位库导入一条 JD，再回来进行深度分析。" /></div> : <ul className="mt-5 grid gap-3">
          {jobs.map((job) => {
            const analysis = analysesByJob[job.id];
            const isBusy = busyJobId === job.id;
            const isSelected = selected?.job_id === job.id;
            return <li key={job.id} className={`rounded-lg border bg-[#080b16] p-4 ${isSelected ? "border-[#5965f3]" : "border-[#222b43]"}`}>
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="min-w-0"><p className="truncate font-semibold">{job.title}</p><p className="mt-1 truncate text-sm text-[#8d97ad]">{job.company} · {job.city || "城市未填写"}</p></div>
                <div className="flex items-center gap-2">
                  {analysis && <Button onClick={() => { setSelected(analysis); setNotice(null); setError(null); }} className="bg-[#151c32] ring-1 ring-[#303b60] hover:bg-[#1b2340]"><FileText aria-hidden="true" className="size-4" />查看</Button>}
                  <Button onClick={() => void generate(job)} disabled={isBusy} aria-busy={isBusy}>
                    <Sparkles aria-hidden="true" className="size-4" />{isBusy ? "分析中…" : analysis ? "重新分析" : "深度分析"}
                  </Button>
                </div>
              </div>
            </li>;
          })}
        </ul>}
      </Panel>
      <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100">
        {!selected || !selectedJob ? <EmptyState title="选择一个岗位开始分析" detail="点击左侧“深度分析”，系统会结合 JD 与个人资料生成准备方案。" /> : <article>
          <div><p className="text-xs text-[#7f899f]">分析岗位</p><h2 className="mt-1 text-xl font-semibold text-balance">{selectedJob.title}</h2><p className="mt-1 text-sm text-[#9ca6bb]">{selectedJob.company} · {selectedJob.city || "城市未填写"}</p></div>
          <dl className="mt-6 grid gap-4 border-t border-[#222b43] pt-5">
            <div><dt className="text-xs text-[#7f899f]">岗位结论</dt><dd className="mt-1 whitespace-pre-wrap text-sm leading-6 text-[#d5dae5]">{selected.content.summary}</dd></div>
            <AnalysisList title="匹配优势" items={selected.content.matched_strengths} tone="green" />
            <AnalysisList title="能力缺口" items={selected.content.skill_gaps} tone="orange" />
            <div><dt className="text-xs text-[#7f899f]">60–90 秒自我介绍</dt><dd className="mt-2 whitespace-pre-wrap rounded-lg border border-[#222b43] bg-[#080b16] p-4 text-sm leading-6 text-[#d5dae5]">{selected.content.self_introduction}</dd></div>
            <AnalysisList title="项目表达要点" items={selected.content.project_pitch} />
            <AnalysisList title="面试准备重点" items={selected.content.interview_focus} />
            <div className="flex flex-wrap justify-between gap-3 border-t border-[#222b43] pt-4"><span className="font-mono text-xs tabular-nums text-[#69748a]">分析 ID {selected.id.slice(0, 8)} · v{selected.version}</span>{selectedJob.source_url && <a href={selectedJob.source_url} target="_blank" rel="noreferrer" className="text-sm font-medium text-[#8c97ff] underline decoration-[#46538c] underline-offset-4 hover:text-white">打开职位来源</a>}</div>
          </dl>
        </article>}
      </Panel>
    </div>
  </div>;
}

function AnalysisList({ title, items, tone }: { title: string; items: string[]; tone?: "green" | "orange" }) {
  return <div><dt className="text-xs text-[#7f899f]">{title}</dt><dd className="mt-2"><ul className="space-y-2">{items.length ? items.map((item) => <li key={item} className="flex gap-2 text-sm leading-6 text-[#b8c0d1]"><span aria-hidden="true" className={tone === "green" ? "text-emerald-400" : tone === "orange" ? "text-amber-400" : "text-[#8c97ff]"}>•</span><span>{item}</span></li>) : <li className="text-sm text-[#7f899f]">暂无内容</li>}</ul></dd></div>;
}
