import { useState } from "react";
import {
  Bot,
  BookOpen,
  BriefcaseBusiness,
  ChartNoAxesCombined,
  CircleUserRound,
  FilePenLine,
  Search,
  ScanSearch,
  Settings,
} from "lucide-react";
import { cn } from "./lib/cn";
import { InterviewPage } from "./pages/InterviewPage";
import { JobAnalysisPage } from "./pages/JobAnalysisPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { KnowledgeQaPage } from "./pages/KnowledgeQaPage";
import { LocalJobsPage } from "./pages/LocalJobsPage";
import { ResumeOptimizationPage } from "./pages/ResumeOptimizationPage";
import { CapturedJobsPage } from "./pages/CapturedJobsPage";
import { SettingsPage } from "./pages/SettingsPage";

type View =
  | "jobs"
  | "captures"
  | "analysis"
  | "resume"
  | "settings"
  | "agent"
  | "knowledge"
  | "interview";

const DEMO_USER_ID = "11111111-1111-4111-8111-111111111111";

const navigation = [
  { id: "jobs" as const, label: "职位库", icon: Search },
  { id: "captures" as const, label: "岗位雷达", icon: ScanSearch },
  { id: "analysis" as const, label: "岗位深度分析", icon: ChartNoAxesCombined },
  { id: "resume" as const, label: "简历优化", icon: FilePenLine },
  { id: "knowledge" as const, label: "知识库", icon: BookOpen },
  { id: "interview" as const, label: "模拟面试", icon: BriefcaseBusiness },
  { id: "agent" as const, label: "AI Agent 问答", icon: Bot },
  { id: "settings" as const, label: "设置", icon: Settings },
];

const viewCopy: Record<View, { title: string; detail: string }> = {
  jobs: { title: "本地职位库", detail: "查看浏览器捕获岗位的职责、要求和原始职位描述。" },
  captures: { title: "岗位雷达", detail: "查看浏览器捕获岗位的匹配分、HR 活跃度和推荐顺序。" },
  analysis: { title: "岗位深度分析", detail: "结合 JD 与候选人资料生成求职准备方案。" },
  resume: { title: "JD 定向简历优化", detail: "基于真实简历证据生成即时改写建议，不保存新版本。" },
  knowledge: { title: "知识库", detail: "导入原始资料并管理可追溯的混合检索索引。" },
  interview: { title: "模拟面试", detail: "结合目标职位训练回答并复盘能力差距。" },
  agent: { title: "知识库问答", detail: "检索本地知识，由模型根据证据回答并标注引用。" },
  settings: { title: "设置", detail: "管理本地用户、模型和求职偏好。" },
};

export default function App() {
  const [view, setView] = useState<View>("jobs");
  const [userId, setUserId] = useState(
    () => localStorage.getItem("job-radar-user-id") || DEMO_USER_ID,
  );

  function updateUserId(value: string) {
    setUserId(value);
    localStorage.setItem("job-radar-user-id", value);
  }

  return (
    <div className="min-h-dvh bg-[#050711] text-slate-100 lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <aside className="border-b border-[#1c2439] bg-[#080b16] lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:border-r lg:border-b-0">
        <div className="flex min-h-20 items-center gap-3 border-b border-[#171e30] px-5">
          <div className="grid size-9 place-items-center rounded-lg bg-[#5965f3] text-sm font-bold text-white">
            JR
          </div>
          <div className="min-w-0">
            <p className="truncate text-[15px] font-semibold text-white">Job Radar</p>
            <p className="mt-0.5 font-mono text-[10px] text-[#6f7890]">LOCAL ASSISTANT</p>
          </div>
        </div>
        <nav
          aria-label="主导航"
          className="flex gap-1 overflow-x-auto p-3 lg:block lg:flex-1 lg:space-y-1 lg:overflow-y-auto lg:py-5"
        >
          {navigation.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setView(item.id)}
              aria-current={view === item.id ? "page" : undefined}
              className={cn(
                "flex min-h-10 shrink-0 items-center gap-3 rounded-md px-3 text-sm font-medium text-[#8d97ad] hover:bg-[#111629] hover:text-white lg:w-full",
                view === item.id && "bg-[#151c32] text-white ring-1 ring-[#29345a]",
              )}
            >
              <item.icon className={cn("size-4", view === item.id && "text-[#7a84ff]")} />
              {item.label}
            </button>
          ))}
        </nav>
        <div className="hidden border-t border-[#171e30] p-5 lg:block">
          <div className="flex items-center gap-2 text-xs text-[#667087]">
            <CircleUserRound className="size-4" />
            <span className="truncate font-mono">{userId.slice(0, 13)}</span>
          </div>
        </div>
      </aside>

      <main className="min-w-0">
        <header className="flex min-h-20 items-center border-b border-[#171e30] bg-[#070a14] px-5 py-3 md:px-7">
          <div className="min-w-0">
            <div className="flex items-center gap-3">
              <span className="h-5 w-0.5 rounded-full bg-[#5965f3]" />
              <h1 className="truncate text-lg font-semibold text-balance text-white">
                {viewCopy[view].title}
              </h1>
            </div>
            <p className="mt-1 pl-3.5 text-xs text-pretty text-[#778198]">
              {viewCopy[view].detail}
            </p>
          </div>
        </header>
        <div className="console-surface mx-auto max-w-[110rem] p-4 md:p-6">
          {view === "jobs" && <LocalJobsPage userId={userId} />}
          {view === "captures" && <CapturedJobsPage userId={userId} />}
          {view === "analysis" && <JobAnalysisPage userId={userId} />}
          {view === "resume" && <ResumeOptimizationPage userId={userId} />}
          {view === "settings" && (
            <SettingsPage userId={userId} updateUserId={updateUserId} />
          )}
          {view === "agent" && <KnowledgeQaPage userId={userId} onOpenJobAnalysis={() => setView("analysis")} />}
          {view === "knowledge" && <KnowledgePage userId={userId} />}
          {view === "interview" && <InterviewPage userId={userId} />}
        </div>
      </main>
    </div>
  );
}
