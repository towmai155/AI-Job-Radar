import { useEffect, useRef, useState } from "react";
import { BarChart3, BriefcaseBusiness, MapPin, Mic2, SendHorizontal } from "lucide-react";
import {
  Badge,
  Button,
  EmptyState,
  ErrorNote,
  Panel,
  SectionTitle,
} from "../components/ui";
import { api } from "../lib/api";
import type { InterviewReport, InterviewSession, Job } from "../types";

type AnswerResult = {
  session: InterviewSession;
  next_prompt: string | null;
  report: InterviewReport | null;
};

export function InterviewPage({ userId }: { userId: string }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [selectedJob, setSelectedJob] = useState<Job | null>(null);
  const [mode, setMode] = useState<InterviewSession["mode"]>("hybrid");
  const [loadingJobs, setLoadingJobs] = useState(true);
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [answer, setAnswer] = useState("");
  const [report, setReport] = useState<InterviewReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const answerRequestIds = useRef(new Map<string, string>());

  useEffect(() => {
    let active = true;
    api<Job[]>(`/api/v1/jobs?user_id=${userId}&limit=100`)
      .then((items) => {
        if (!active) return;
        setJobs(items);
        setSelectedJobId((current) => current || items[0]?.id || "");
      })
      .catch((reason: Error) => active && setError(reason.message))
      .finally(() => active && setLoadingJobs(false));
    return () => { active = false; };
  }, [userId]);

  useEffect(() => {
    if (!selectedJobId) {
      setSelectedJob(null);
      return;
    }
    let active = true;
    api<Job>(`/api/v1/jobs/${selectedJobId}?user_id=${userId}`)
      .then((job) => active && setSelectedJob(job))
      .catch((reason: Error) => active && setError(reason.message));
    return () => { active = false; };
  }, [selectedJobId, userId]);

  async function start() {
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      await api("/api/v1/interviews/questions/seed", { method: "POST" });
      setSession(
        await api<InterviewSession>("/api/v1/interviews", {
          method: "POST",
          body: JSON.stringify({
            user_id: userId,
            job_id: selectedJobId,
            mode,
            max_questions: 3,
          }),
        }),
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function submitAnswer() {
    if (!session || !answer.trim()) return;
    const turnKey = session.turns.find((turn) => !turn.answer)?.id ?? session.id;
    const requestId = answerRequestIds.current.get(turnKey) ?? crypto.randomUUID();
    answerRequestIds.current.set(turnKey, requestId);
    setBusy(true);
    setError(null);
    try {
      const result = await api<AnswerResult>(
        `/api/v1/interviews/${session.id}/answers`,
          { method: "POST", body: JSON.stringify({ user_id: userId, request_id: requestId, answer }) },
      );
      setSession(result.session);
      setReport(result.report);
      setAnswer("");
      answerRequestIds.current.delete(turnKey);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function complete() {
    if (!session) return;
    setBusy(true);
    setError(null);
    try {
      setReport(
        await api<InterviewReport>(
          `/api/v1/interviews/${session.id}/complete`,
          { method: "POST", body: JSON.stringify({ user_id: userId }) },
        ),
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <SectionTitle
        kicker="04 / INTERVIEW LAB"
        title="把模糊的紧张，变成可训练的弱点。"
        detail="从职位库选择真实 JD，系统结合职责、任职要求、技术栈与本地项目证据出题，最多追问两层。"
      />
      <ErrorNote message={error} />
      {!session ? (
        <Panel className="max-w-3xl overflow-hidden p-0">
          <div className="border-b border-stone-200 bg-stone-950 px-6 py-5 text-white">
            <p className="text-[11px] font-semibold tracking-[0.18em] text-orange-400">JOB-ANCHORED SESSION</p>
            <h2 className="mt-2 font-serif text-2xl font-semibold">选择职位库岗位</h2>
            <p className="mt-1 text-sm leading-6 text-stone-400">每次面试绑定一条真实 JD，题目与评分都会保留对应职位上下文。</p>
          </div>
          <div className="p-6">
            <label htmlFor="interview-job" className="text-sm font-semibold">职位</label>
            <select
              id="interview-job"
              value={selectedJobId}
              onChange={(event) => setSelectedJobId(event.target.value)}
              disabled={loadingJobs || !jobs.length}
              className="mt-2 min-h-11 w-full rounded-md border border-stone-300 bg-stone-50 px-3 py-2"
            >
              {!jobs.length && <option value="">职位库暂无数据</option>}
              {jobs.map((job) => <option key={job.id} value={job.id}>{job.company}｜{job.title}{job.city ? `｜${job.city}` : ""}</option>)}
            </select>
            <label htmlFor="interview-mode" className="mt-5 block text-sm font-semibold">出题模式</label>
            <select
              id="interview-mode"
              value={mode}
              onChange={(event) => setMode(event.target.value as InterviewSession["mode"])}
              disabled={busy}
              className="mt-2 min-h-11 w-full rounded-md border border-stone-300 bg-stone-50 px-3 py-2"
            >
              <option value="hybrid">Hybrid：模型追问 + 题库兜底</option>
              <option value="curated">Curated：仅使用题库</option>
            </select>
            {selectedJob && (
              <div className="mt-5 rounded-lg border border-stone-200 bg-stone-50 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div><p className="flex items-center gap-2 font-semibold"><BriefcaseBusiness className="size-4 text-orange-600" />{selectedJob.title}</p><p className="mt-1 flex items-center gap-1.5 text-sm text-stone-500"><MapPin className="size-3.5" />{selectedJob.company} · {selectedJob.city || "城市未填写"}</p></div>
                  <Badge tone="orange">JD 已绑定</Badge>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">{selectedJob.requirements.slice(0, 8).map((item) => <Badge key={item} tone="stone">{item}</Badge>)}</div>
                {selectedJob.responsibilities.length > 0 && <p className="mt-4 line-clamp-3 text-sm leading-6 text-stone-600">职责：{selectedJob.responsibilities.slice(0, 3).join("；")}</p>}
              </div>
            )}
            {!loadingJobs && !jobs.length && <p className="mt-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">请先到“职位库”手动导入一条 JD，再开始岗位专项面试。</p>}
            <p className="mt-4 text-sm text-pretty text-stone-500">Hybrid 会先把 JD 写入本地 RAG，再结合简历、项目和历史复盘生成下一问；模型失败或预算不足时自动回到题库。本次进行 3 道主问题。</p>
          <Button
            onClick={start}
            disabled={busy || !selectedJobId || !selectedJob}
            className="mt-5"
          >
            <Mic2 className="size-4" />
            {busy ? "准备题目…" : "开始模拟面试"}
          </Button>
          </div>
        </Panel>
      ) : report ? (
        <Report
          report={report}
          onRestart={() => {
            setSession(null);
            setReport(null);
          }}
        />
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1.25fr_0.75fr]">
          <Panel>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Badge tone="orange">{session.status}</Badge>
                <Badge tone="stone">{session.mode === "hybrid" ? "HYBRID" : "CURATED"}</Badge>
              </div>
              <span className="font-mono text-xs tabular-nums text-stone-500">
                {session.turns.filter((item) => item.answer).length} / 3
              </span>
            </div>
            <h2 className="mt-6 font-serif text-3xl font-semibold leading-tight text-balance">
              {session.current_prompt}
            </h2>
            <label
              htmlFor="interview-answer"
              className="mt-8 block text-sm font-semibold"
            >
              你的回答
            </label>
            <textarea
              id="interview-answer"
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              rows={9}
              placeholder="建议使用 STAR：背景、任务、行动、结果，并给出真实项目证据。"
              className="mt-2 w-full resize-y rounded-md border border-stone-300 bg-stone-50 p-4 text-sm leading-6"
            />
            <div className="mt-4 flex flex-wrap gap-3">
              <Button onClick={submitAnswer} disabled={busy || !answer.trim()}>
                <SendHorizontal className="size-4" />
                {busy ? "评分中…" : "提交回答"}
              </Button>
              <Button
                onClick={complete}
                disabled={busy}
                className="bg-white text-stone-800 ring-1 ring-stone-300 hover:bg-stone-50"
              >
                提前结束并生成报告
              </Button>
            </div>
          </Panel>
          <Panel>
        <h3 className="font-serif text-2xl font-semibold text-balance">本轮反馈</h3>
            <div className="mt-4 space-y-4">
              {session.turns
                .filter((item) => item.answer)
                .slice(-3)
                .map((turn) => (
                  <div
                    key={turn.id}
                    className="border-l-2 border-orange-500 pl-4"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <p className="line-clamp-1 text-sm font-semibold">
                        {turn.prompt}
                      </p>
                      <span className="font-mono text-lg font-semibold tabular-nums text-orange-700">
                        {turn.total_score}
                      </span>
                    </div>
                    <p className="mt-1 text-sm leading-6 text-pretty text-stone-600">
                      {turn.feedback}
                    </p>
                  </div>
                ))}
              {!session.turns.some((item) => item.answer) && (
                <EmptyState
                  title="等待第一份回答"
                  detail="提交后，这里会显示得分和改进建议。"
                />
              )}
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
}

function Report({
  report,
  onRestart,
}: {
  report: InterviewReport;
  onRestart: () => void;
}) {
  return (
    <Panel>
      <div className="grid gap-8 lg:grid-cols-[0.65fr_1.35fr]">
        <div className="flex flex-col justify-between rounded-lg bg-stone-900 p-6 text-white">
          <div>
            <BarChart3 className="size-6 text-orange-400" />
            <p className="mt-8 font-serif text-7xl font-semibold tabular-nums">
              {report.total_score}
            </p>
            <p className="text-sm text-stone-400">综合得分 / 100</p>
          </div>
          <Button
            onClick={onRestart}
            className="mt-8 bg-orange-600 hover:bg-orange-700"
          >
            再练一次
          </Button>
        </div>
        <div>
          <Badge tone="orange">INTERVIEW REPORT</Badge>
          <h2 className="mt-3 font-serif text-4xl font-semibold text-balance">
            面试复盘
          </h2>
          <p className="mt-4 leading-7 text-pretty text-stone-600">
            {report.summary}
          </p>
          <div className="mt-6 grid gap-3 sm:grid-cols-2">
            {Object.entries(report.dimension_scores).map(([key, value]) => (
              <div key={key} className="rounded-md bg-stone-100 p-4">
                <p className="text-xs text-stone-500">{key}</p>
                <p className="mt-1 font-mono text-2xl font-semibold tabular-nums">
                  {value.toFixed(1)}
                </p>
              </div>
            ))}
          </div>
          <div className="mt-6 grid gap-6 md:grid-cols-2">
            <div>
              <h3 className="font-semibold text-emerald-800 text-balance">做得好的地方</h3>
              <ul className="mt-2 space-y-2 text-sm text-stone-600">
                {report.strengths.map((item) => (
                  <li key={item}>— {item}</li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="font-semibold text-orange-800 text-balance">下一轮重点</h3>
              <ul className="mt-2 space-y-2 text-sm text-stone-600">
                {report.gaps.map((item) => (
                  <li key={item}>— {item}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </div>
    </Panel>
  );
}
