import { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, FileCheck2, Sparkles } from "lucide-react";
import { Button, EmptyState, ErrorNote, Panel, SkeletonRows } from "../components/ui";
import { api } from "../lib/api";
import type { Job, KnowledgeDocument, ResumeOptimizationResult } from "../types";

const selectClass =
  "min-h-11 w-full rounded-md border border-[#29334c] bg-[#080b16] px-3 py-2 text-sm text-slate-100 focus:border-[#5965f3] focus:outline-none";

export function ResumeOptimizationPage({ userId }: { userId: string }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [resumes, setResumes] = useState<KnowledgeDocument[]>([]);
  const [jobId, setJobId] = useState("");
  const [resumeId, setResumeId] = useState("");
  const [result, setResult] = useState<ResumeOptimizationResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      api<Job[]>(`/api/v1/jobs?user_id=${encodeURIComponent(userId)}`),
      api<KnowledgeDocument[]>(
        `/api/v1/rag/documents?user_id=${encodeURIComponent(userId)}`,
      ),
    ])
      .then(([nextJobs, documents]) => {
        if (!active) return;
        const nextResumes = documents.filter(
          (document) =>
            document.document_type === "resume" &&
            (document.title.includes("简历") || document.file_name?.includes("简历")),
        );
        setJobs(nextJobs);
        setResumes(nextResumes);
        setJobId((current) => current || nextJobs[0]?.id || "");
        setResumeId((current) => current || nextResumes[0]?.id || "");
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [userId]);

  async function generate() {
    if (!jobId || !resumeId) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const generated = await api<ResumeOptimizationResult>(
        "/api/v1/resume-optimization/generate",
        {
          method: "POST",
          body: JSON.stringify({
            user_id: userId,
            resume_document_id: resumeId,
            job_id: jobId,
          }),
        },
      );
      setResult(generated);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <SkeletonRows />;

  return (
    <div className="space-y-5">
      <Panel className="border-[#26304c] bg-[#0b0f1d] text-slate-100">
        <div className="flex items-start gap-3">
          <div className="grid size-10 shrink-0 place-items-center rounded-lg border border-[#313b61] bg-[#171d39]">
            <FileCheck2 className="size-5 text-[#8b95ff]" />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-balance">针对目标 JD 优化简历表达</h2>
            <p className="mt-1 text-sm text-pretty text-[#7f899f]">
              只生成基于原文证据的修改建议，不覆盖原简历，不保存新版本，也不保存本次结果。
            </p>
            <p className="mt-2 text-xs text-pretty text-[#69748a]">
              点击生成后，所选简历文本和职位信息会发送给当前配置的大模型服务商进行分析。
            </p>
          </div>
        </div>

        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <label className="grid gap-1.5 text-xs text-[#8d97ad]">
            <span>选择简历</span>
            <select value={resumeId} onChange={(event) => setResumeId(event.target.value)} className={selectClass}>
              {resumes.map((resume) => (
                <option key={resume.id} value={resume.id}>
                  {resume.title}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1.5 text-xs text-[#8d97ad]">
            <span>选择目标职位</span>
            <select value={jobId} onChange={(event) => setJobId(event.target.value)} className={selectClass}>
              {jobs.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.title} · {job.company}
                </option>
              ))}
            </select>
          </label>
        </div>

        <ErrorNote message={error} />
        {!resumes.length || !jobs.length ? (
          <div className="mt-5">
            <EmptyState
              title={!resumes.length ? "还没有可分析的简历" : "还没有目标职位"}
              detail={
                !resumes.length
                  ? "先上传文件名含“简历”的简历文档，并将分类设为“简历”。"
                  : "先在职位库导入一条完整 JD。"
              }
            />
          </div>
        ) : (
          <div className="mt-5 flex justify-end">
            <Button onClick={() => void generate()} disabled={busy} aria-busy={busy}>
              <Sparkles className="size-4" />
              {busy ? "正在对照简历与 JD……" : "生成即时优化建议"}
            </Button>
          </div>
        )}
      </Panel>

      {result ? <OptimizationResult result={result} /> : null}
    </div>
  );
}

function OptimizationResult({ result }: { result: ResumeOptimizationResult }) {
  const { content } = result;
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <Panel className="border-[#26304c] bg-[#0b0f1d] text-slate-100">
        <p className="text-xs font-medium text-[#7a84ff]">即时分析结果</p>
        <h2 className="mt-2 text-xl font-semibold text-balance">逐条改写建议</h2>
        <p className="mt-2 text-sm leading-6 text-pretty text-[#aab3c7]">{content.summary}</p>

        {content.suggestions.length ? (
          <div className="mt-6 space-y-4">
            {content.suggestions.map((suggestion, index) => (
              <article key={`${suggestion.section}-${index}`} className="rounded-lg border border-[#29334c] bg-[#080b16] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-100">{suggestion.section}</h3>
                  <span className="rounded-full bg-[#171d30] px-2.5 py-1 text-xs text-[#9ca6bb]">
                    需人工确认
                  </span>
                </div>
                <p className="mt-3 text-xs text-[#7f899f]">原文</p>
                <p className="mt-1 whitespace-pre-wrap rounded-md border border-[#202941] p-3 text-sm leading-6 text-[#aab3c7]">
                  {suggestion.original}
                </p>
                <div className="my-3 flex items-center gap-2 text-xs text-[#8b95ff]">
                  <ArrowRight className="size-4" />
                  建议改写
                </div>
                <p className="whitespace-pre-wrap rounded-md border border-[#39436b] bg-[#11172a] p-3 text-sm leading-6 text-slate-100">
                  {suggestion.suggested}
                </p>
                <dl className="mt-4 grid gap-3 text-sm">
                  <div>
                    <dt className="text-xs text-[#7f899f]">存在的问题</dt>
                    <dd className="mt-1 text-pretty text-[#c2c9d7]">{suggestion.issue}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#7f899f]">对应 JD 要求</dt>
                    <dd className="mt-1 text-pretty text-[#c2c9d7]">{suggestion.matched_requirement}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#7f899f]">简历证据</dt>
                    <dd className="mt-1 text-pretty text-[#c2c9d7]">
                      {suggestion.evidence.join("；") || "未提供额外证据"}
                    </dd>
                  </div>
                </dl>
              </article>
            ))}
          </div>
        ) : (
          <div className="mt-5">
            <EmptyState title="没有安全的改写建议" detail="当前简历证据不足，系统没有生成可能虚构经历的句子。" />
          </div>
        )}
      </Panel>

      <aside className="space-y-4">
        <ResultList title="已有证据覆盖" items={content.covered_requirements} />
        <ResultList title="简历未体现" items={content.missing_evidence} warning />
        <ResultList title="使用前注意" items={content.warnings} warning />
        <p className="rounded-lg border border-[#29334c] bg-[#080b16] p-3 text-xs leading-5 text-pretty text-[#7f899f]">
          本次结果仅保存在浏览器当前状态。切换页面或刷新后不会恢复，后端也不会创建简历版本记录。
        </p>
      </aside>
    </div>
  );
}

function ResultList({ title, items, warning = false }: { title: string; items: string[]; warning?: boolean }) {
  return (
    <Panel className="bg-[#0b0f1d] p-4 text-slate-100">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        {warning ? <AlertTriangle className="size-4 text-amber-400" /> : <FileCheck2 className="size-4 text-emerald-400" />}
        {title}
      </h3>
      <ul className="mt-3 space-y-2">
        {items.length ? (
          items.map((item) => (
            <li key={item} className="text-sm leading-5 text-pretty text-[#aab3c7]">
              · {item}
            </li>
          ))
        ) : (
          <li className="text-sm text-[#69748a]">暂无</li>
        )}
      </ul>
    </Panel>
  );
}
