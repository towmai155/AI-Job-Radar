import { useEffect, useState } from "react";
import { AgentTasksPanel } from "../components/AgentTasksPanel";
import {
  BookOpenText,
  Brain,
  CornerDownLeft,
  FileText,
  MessageSquareText,
  Plus,
  RotateCcw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Badge, Button, EmptyState, ErrorNote, Panel, SectionTitle, SkeletonRows } from "../components/ui";
import { cn } from "../lib/cn";
import { api } from "../lib/api";

type KnowledgeType =
  | "job"
  | "resume"
  | "project"
  | "interview_question"
  | "interview_review"
  | "technical_knowledge"
  | "career_guide"
  | "company_research"
  | "general";

type Citation = {
  chunk_id: string;
  document_id: string;
  document_type: KnowledgeType;
  title: string;
  content: string;
  score: number;
  metadata: Record<string, unknown>;
};

type AnswerResponse = {
  conversation_id: string;
  message_id: string;
  question: string;
  answer: string;
  insufficient_evidence: boolean;
  rewritten_queries: string[];
  citations: Citation[];
  follow_up_questions: string[];
  memory_ids: string[];
  tools_used: string[];
  created_memories: MemoryItem[];
  context: ContextUsage;
};

type InterviewPrepResponse = {
  agent_run_id: string;
  conversation_id: string;
  message_id: string;
  status: "waiting_user" | "complete";
  answer: string;
  pending_question: string | null;
  citations: Citation[];
  tools_used: string[];
  tool_call_count: number;
  issues: string[];
};

type ContextUsage = { total_messages: number; included_messages: number; summarized_messages: number; context_chars: number; compressed: boolean };
type Conversation = { id: string; title: string; summary: string; summarized_message_count: number; created_at: string; updated_at: string };
type MemoryItem = { id: string; kind: string; content: string; source_message_id: string | null };
type StoredMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  insufficient_evidence: boolean;
};

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  insufficientEvidence?: boolean;
  citations?: Citation[];
  followUpQuestions?: string[];
  toolsUsed?: string[];
  streamTrace?: string[];
  agentPending?: boolean;
};

const knowledgeTypes: { value: KnowledgeType; label: string }[] = [
  { value: "resume", label: "简历" },
  { value: "project", label: "项目" },
  { value: "interview_question", label: "面试题" },
  { value: "technical_knowledge", label: "技术栈" },
  { value: "interview_review", label: "面试复盘" },
  { value: "job", label: "职位 JD" },
  { value: "career_guide", label: "求职方法" },
  { value: "company_research", label: "公司研究" },
  { value: "general", label: "通用资料" },
];

const examples = [
  "MySQL 索引是基于什么实现的？",
  "结合我的简历，哪些经历最适合 Python 后端岗位？",
  "RAG 的 BM25 和向量检索为什么要用 RRF 融合？",
];

const memoryKindLabels: Record<string, string> = {
  profile: "个人信息",
  preference: "偏好",
  goal: "目标",
  skill: "技能",
  constraint: "约束",
  other: "其他",
};

const welcomeMessage: ChatMessage = {
  id: "welcome",
  role: "assistant",
  content: "技术事实依据本地知识库回答，个人目标与偏好可以来自你保存的长期记忆。你可以继续之前的会话，也可以随时查看或删除记忆。",
};

function streamStageLabel(data: Record<string, unknown>): string {
  switch (data.stage) {
    case "conversation_prepared": return "准备会话上下文";
    case "tools_started": return "检查可用的只读工具";
    case "tools_completed": return `工具检查完成（${Number(data.count ?? 0)} 项）`;
    case "retrieval_started": return "开始检索相关证据";
    case "retrieval_completed": return `检索完成：找到 ${Number(data.evidence_count ?? 0)} 条证据`;
    case "generation_started": return "基于证据生成回答";
    case "citations_validated": return `引用校验完成：${Number(data.citation_count ?? 0)} 条`;
    default: return "正在处理";
  }
}

export function KnowledgeQaPage({ userId, onOpenJobAnalysis }: { userId: string; onOpenJobAnalysis?: () => void }) {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([welcomeMessage]);
  const [selectedTypes, setSelectedTypes] = useState<KnowledgeType[]>([]);
  const [activeCitations, setActiveCitations] = useState<Citation[]>([]);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [memoryKind, setMemoryKind] = useState("other");
  const [memoryContent, setMemoryContent] = useState("");
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [contextUsage, setContextUsage] = useState<ContextUsage | null>(null);
  const [pendingAgentRunId, setPendingAgentRunId] = useState<string | null>(null);

  useEffect(() => {
    setConversationId(null);
    setMessages([welcomeMessage]);
    setError(null);
    setPendingAgentRunId(null);
    Promise.all([
      api<Conversation[]>(`/api/v1/rag/conversations?user_id=${userId}`),
      api<MemoryItem[]>(`/api/v1/rag/memories?user_id=${userId}`),
    ])
      .then(([nextConversations, nextMemories]) => {
        setConversations(nextConversations);
        setMemories(nextMemories);
      })
      .catch((reason: Error) => setError(reason.message));
  }, [userId]);

  async function refreshMemoryState() {
    try {
      const [nextConversations, nextMemories] = await Promise.all([
        api<Conversation[]>(`/api/v1/rag/conversations?user_id=${userId}`),
        api<MemoryItem[]>(`/api/v1/rag/memories?user_id=${userId}`),
      ]);
      setConversations(nextConversations);
      setMemories(nextMemories);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function openConversation(id: string) {
    setError(null);
    try {
      const [stored, waitingRun] = await Promise.all([
        api<StoredMessage[]>(`/api/v1/rag/conversations/${id}/messages?user_id=${userId}`),
        api<InterviewPrepResponse | null>(`/api/v1/rag/interview-prep/waiting?user_id=${userId}&conversation_id=${id}`),
      ]);
      setConversationId(id);
      setPendingAgentRunId(waitingRun?.agent_run_id ?? null);
      setMessages([
        welcomeMessage,
        ...stored.map((item) => ({
          id: item.id,
          role: item.role,
          content: item.content,
          citations: item.citations,
          insufficientEvidence: item.insufficient_evidence,
        })),
      ]);
      const lastAssistant = [...stored].reverse().find((item) => item.role === "assistant");
      setActiveCitations(lastAssistant?.citations ?? []);
      const selected = conversations.find((item) => item.id === id);
      const recent = selected ? stored.slice(selected.summarized_message_count).slice(-10) : [];
      setContextUsage(selected ? { total_messages: stored.length, included_messages: recent.length, summarized_messages: selected.summarized_message_count, context_chars: selected.summary.length + recent.reduce((total, item) => total + item.content.length, 0), compressed: selected.summarized_message_count > 0 } : null);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function removeConversation(id: string) {
    await api(`/api/v1/rag/conversations/${id}?user_id=${userId}`, { method: "DELETE" });
    if (conversationId === id) resetConversation();
    await refreshMemoryState();
  }

  async function addMemory() {
    const content = memoryContent.trim();
    if (content.length < 2) return;
    setMemoryBusy(true); setError(null);
    try {
      await api("/api/v1/rag/memories", {
        method: "POST",
        body: JSON.stringify({ user_id: userId, kind: memoryKind, content }),
      });
      setMemoryContent("");
      await refreshMemoryState();
    } catch (reason) { setError((reason as Error).message); }
    finally { setMemoryBusy(false); }
  }

  async function removeMemory(id: string) {
    await api(`/api/v1/rag/memories/${id}?user_id=${userId}`, { method: "DELETE" });
    await refreshMemoryState();
  }

  function toggleType(value: KnowledgeType) {
    setSelectedTypes((current) =>
      current.includes(value) ? current.filter((item) => item !== value) : [...current, value],
    );
  }

  async function ask(nextQuestion?: string) {
    const content = (nextQuestion ?? question).trim();
    if (content.length < 2 || asking) return;
    if (pendingAgentRunId) {
      await resumeInterviewPrep(content);
      return;
    }

    const priorMessages = messages
      .filter((item) => item.id !== "welcome")
      .slice(-8)
      .map((item) => ({ role: item.role, content: item.content }));
    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content };
    const assistantMessageId = crypto.randomUUID();
    setMessages((current) => [...current, userMessage]);
    setMessages((current) => [
      ...current,
      { id: assistantMessageId, role: "assistant", content: "", streamTrace: ["准备会话上下文"] },
    ]);
    setQuestion("");
    setError(null);
    setAsking(true);
    try {
      const response = await fetch("/api/v1/rag/answer/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: userId,
          question: content,
          document_types: selectedTypes,
          top_k: 8,
          history: priorMessages,
          conversation_id: conversationId,
        }),
      });
      if (!response.ok || !response.body) {
        const payload = await response.json().catch(() => ({ detail: response.statusText }));
        throw new Error(typeof payload.detail === "string" ? payload.detail : response.statusText);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let result: AnswerResponse | null = null;
      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const events = buffer.split("\n\n");
        buffer = events.pop() ?? "";
        for (const item of events) {
          const event = item.match(/^event: (.+)$/m)?.[1];
          const dataLine = item.match(/^data: (.+)$/m)?.[1];
          if (!event || !dataLine) continue;
          const data = JSON.parse(dataLine) as Record<string, unknown>;
          if (event === "status") {
            const trace = streamStageLabel(data);
            setMessages((current) => current.map((message) => (
              message.id === assistantMessageId
                ? { ...message, streamTrace: [...(message.streamTrace ?? []), trace] }
                : message
            )));
          } else if (event === "answer_delta") {
            const text = String(data.text ?? "");
            setMessages((current) => current.map((message) => (
              message.id === assistantMessageId ? { ...message, content: message.content + text } : message
            )));
          } else if (event === "complete") {
            result = data as unknown as AnswerResponse;
          } else if (event === "error") {
            throw new Error(String(data.detail ?? "Answer stream failed."));
          }
        }
        if (done) break;
      }
      if (!result) throw new Error("Answer stream ended without a final response.");
      setActiveCitations(result.citations);
      setConversationId(result.conversation_id);
      setContextUsage(result.context);
      setMessages((current) => [
        ...current.map((message) => (
          message.id === assistantMessageId
            ? {
                ...message,
                content: result.answer,
                insufficientEvidence: result.insufficient_evidence,
                citations: result.citations,
                followUpQuestions: result.follow_up_questions,
                toolsUsed: result.tools_used,
              }
            : message
        )),
      ]);
      await refreshMemoryState();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setAsking(false);
    }
  }

  function addPendingMessages(content: string) {
    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content };
    const assistantMessageId = crypto.randomUUID();
    setMessages((current) => [...current, userMessage, {
      id: assistantMessageId,
      role: "assistant",
      content: "",
      streamTrace: ["面试准备 Agent 正在决定下一步"],
    }]);
    return assistantMessageId;
  }

  function applyInterviewPrepResult(result: InterviewPrepResponse, assistantMessageId: string) {
    const content = result.status === "waiting_user"
      ? result.pending_question ?? "请补充相关信息后继续。"
      : result.answer;
    setConversationId(result.conversation_id);
    setPendingAgentRunId(result.status === "waiting_user" ? result.agent_run_id : null);
    setActiveCitations(result.citations);
    setMessages((current) => current.map((message) => (
      message.id === assistantMessageId
        ? {
            ...message,
            content,
            citations: result.citations,
            insufficientEvidence: result.issues.length > 0,
            toolsUsed: result.tools_used,
            agentPending: result.status === "waiting_user",
            streamTrace: [
              `已调用 ${result.tool_call_count} 个工具`,
              result.status === "waiting_user" ? "等待你的回复" : "面试准备完成",
            ],
          }
        : message
    )));
  }

  async function startInterviewPrep() {
    const content = question.trim();
    if (content.length < 2 || asking) return;
    const assistantMessageId = addPendingMessages(content);
    setQuestion(""); setError(null); setAsking(true);
    try {
      const result = await api<InterviewPrepResponse>("/api/v1/rag/interview-prep/start", {
        method: "POST",
        body: JSON.stringify({ user_id: userId, goal: content, conversation_id: conversationId }),
      });
      applyInterviewPrepResult(result, assistantMessageId);
      await refreshMemoryState();
    } catch (reason) {
      setError((reason as Error).message);
      setMessages((current) => current.filter((message) => message.id !== assistantMessageId));
    } finally {
      setAsking(false);
    }
  }

  async function resumeInterviewPrep(content: string) {
    if (!pendingAgentRunId || asking) return;
    const assistantMessageId = addPendingMessages(content);
    setQuestion(""); setError(null); setAsking(true);
    try {
      const result = await api<InterviewPrepResponse>(`/api/v1/rag/interview-prep/${pendingAgentRunId}/resume`, {
        method: "POST",
        body: JSON.stringify({ user_id: userId, answer: content, reply_token: crypto.randomUUID() }),
      });
      applyInterviewPrepResult(result, assistantMessageId);
      await refreshMemoryState();
    } catch (reason) {
      setError((reason as Error).message);
      setMessages((current) => current.filter((message) => message.id !== assistantMessageId));
    } finally {
      setAsking(false);
    }
  }

  function resetConversation() {
    setMessages([welcomeMessage]);
    setActiveCitations([]);
    setError(null);
    setQuestion("");
    setConversationId(null);
    setContextUsage(null);
    setPendingAgentRunId(null);
  }

  return (
    <div className="space-y-5">
      <SectionTitle
        kicker="AI AGENT / GROUNDED KNOWLEDGE"
        title="从你的知识库里找证据，再回答。"
        detail="混合检索提供知识证据，会话记忆保持上下文，长期记忆保存你的目标、技能与偏好。"
      />

      <AgentTasksPanel key={userId} userId={userId} onOpenJobAnalysis={onOpenJobAnalysis} />

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel className="min-w-0 border-[#26304c] bg-[#0b0f1d] p-4 text-slate-100">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2"><MessageSquareText className="size-4 text-[#8c97ff]" /><h2 className="font-semibold">会话记忆</h2></div>
            <Button onClick={resetConversation} className="min-h-9 px-3"><Plus className="size-4" />新对话</Button>
          </div>
          <p className="mt-2 text-xs text-[#7f899f]">对话保存在数据库中，重新打开后会恢复上下文。</p>
          {!conversations.length ? <p className="mt-4 text-sm text-[#69748a]">还没有历史对话。</p> : (
            <ul className="mt-4 grid max-h-48 gap-2 overflow-y-auto">
              {conversations.map((item) => (
                <li key={item.id} className={cn("flex items-center gap-2 rounded-md border p-2", conversationId === item.id ? "border-[#5965f3] bg-[#151c32]" : "border-[#222b43] bg-[#080b16]")}>
                  <button type="button" onClick={() => void openConversation(item.id)} className="min-w-0 flex-1 text-left"><span className="block truncate text-sm text-[#c7cedd]">{item.title}</span>{item.summarized_message_count > 0 && <span className="mt-0.5 block text-[10px] text-[#7782f0]">已压缩 {item.summarized_message_count} 条</span>}</button>
                  <button type="button" aria-label={`删除对话 ${item.title}`} onClick={() => void removeConversation(item.id)} className="grid size-8 place-items-center rounded text-[#69748a] hover:bg-red-500/10 hover:text-red-300"><Trash2 className="size-3.5" /></button>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="min-w-0 border-[#26304c] bg-[#0b0f1d] p-4 text-slate-100">
          <div className="flex items-center gap-2"><Brain className="size-4 text-[#8c97ff]" /><h2 className="font-semibold">长期记忆</h2><Badge tone="stone">{memories.length}</Badge></div>
          <p className="mt-2 text-xs text-[#7f899f]">自动提取稳定的目标、技能和偏好，也可以手动维护。</p>
          <div className="mt-3 flex gap-2">
            <select value={memoryKind} onChange={(event) => setMemoryKind(event.target.value)} className="min-h-10 rounded-md border border-[#27314c] bg-[#080b16] px-2 text-xs text-slate-100">
              <option value="profile">个人信息</option><option value="preference">偏好</option><option value="goal">目标</option><option value="skill">技能</option><option value="constraint">约束</option><option value="other">其他</option>
            </select>
            <input value={memoryContent} onChange={(event) => setMemoryContent(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") void addMemory(); }} placeholder="添加一条长期记忆" className="min-h-10 min-w-0 flex-1 rounded-md border border-[#27314c] bg-[#080b16] px-3 text-sm outline-none focus:border-[#5965f3]" />
            <Button onClick={() => void addMemory()} disabled={memoryBusy || memoryContent.trim().length < 2} className="size-10 px-0" aria-label="添加记忆"><Plus className="size-4" /></Button>
          </div>
          <ul className="mt-3 grid max-h-48 gap-2 overflow-y-auto">
            {memories.map((item) => <li key={item.id} className="flex items-start gap-2 rounded-md border border-[#222b43] bg-[#080b16] p-2"><Badge tone="stone">{memoryKindLabels[item.kind] ?? item.kind}</Badge><span className="min-w-0 flex-1 text-xs leading-5 text-[#b8c0d1]">{item.content}</span><button type="button" aria-label="删除记忆" onClick={() => void removeMemory(item.id)} className="grid size-7 place-items-center rounded text-[#69748a] hover:text-red-300"><Trash2 className="size-3.5" /></button></li>)}
          </ul>
        </Panel>
      </div>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <Panel className="overflow-hidden border-[#26304c] bg-[#0b0f1d] p-0 text-slate-100">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#202941] bg-[#080b16] px-5 py-4">
            <div className="flex items-center gap-3">
              <div className="grid size-10 place-items-center rounded-lg border border-[#313b61] bg-[#171d39]">
                <MessageSquareText aria-hidden="true" className="size-5 text-[#8b95ff]" />
              </div>
              <div>
                <h2 className="font-semibold text-balance">证据问答台</h2>
                <p className="mt-0.5 text-sm text-pretty text-[#7f899f]">技术事实需要可靠资料；个人信息只能来自你保存的记忆。</p>
              </div>
            </div>
            <button
              type="button"
              onClick={resetConversation}
              aria-label="清空当前对话"
              className="inline-flex min-h-10 items-center gap-2 rounded-md border border-[#2a3552] px-3 text-xs font-medium text-[#9aa4b8] hover:bg-[#111629] hover:text-white"
            >
              <RotateCcw aria-hidden="true" className="size-4" />
              新对话
            </button>
          </div>

          {contextUsage && <div className="flex flex-wrap gap-2 border-b border-[#202941] bg-[#0a0e1b] px-5 py-2 text-[11px] text-[#7f899f]"><span>上下文 {contextUsage.context_chars} 字符</span><span>近期 {contextUsage.included_messages} 条</span><span>摘要 {contextUsage.summarized_messages} 条</span>{contextUsage.compressed && <Badge tone="green">已压缩</Badge>}</div>}

          <div className="min-h-[28rem] space-y-5 p-5" aria-live="polite" aria-busy={asking}>
            {messages.map((message) => (
              <article
                key={message.id}
                className={cn(
                  "max-w-[52rem]",
                  message.role === "user" && "ml-auto rounded-lg border border-[#394578] bg-[#171d39] px-4 py-3",
                )}
              >
                {message.role === "assistant" ? (
                  <div className="grid grid-cols-[2rem_minmax(0,1fr)] gap-3">
                    <div className="grid size-8 place-items-center rounded-md bg-[#5965f3] text-white">
                      <Sparkles aria-hidden="true" className="size-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-xs font-semibold text-[#aeb7cb]">知识库助手</p>
                        {message.insufficientEvidence && <Badge tone="orange">证据不足</Badge>}
                        {message.citations && message.citations.length > 0 && <Badge tone="green">{message.citations.length} 条引用</Badge>}
                        {message.toolsUsed?.includes("optimize_resume_for_job") && <Badge tone="stone">已调用简历优化</Badge>}
                        {message.agentPending && <Badge tone="orange">等待你的回复</Badge>}
                      </div>
                      {message.streamTrace?.length ? (
                        <ol className="mt-3 space-y-1 border-l border-[#3a466a] pl-3 text-xs text-[#9ca7bb]" aria-label="处理轨迹">
                          {message.streamTrace.map((item, index) => <li key={`${message.id}-${index}`}>{item}</li>)}
                        </ol>
                      ) : null}
                      <p className="mt-2 whitespace-pre-wrap text-sm leading-7 text-pretty text-[#d5dae5]">{message.content}</p>
                      {message.followUpQuestions && message.followUpQuestions.length > 0 && (
                        <div className="mt-4 flex flex-wrap gap-2">
                          {message.followUpQuestions.map((item) => (
                            <button
                              type="button"
                              key={item}
                              onClick={() => void ask(item)}
                              className="rounded-md border border-[#2a3552] bg-[#0a0e1b] px-3 py-2 text-left text-xs text-[#9aa4b8] hover:border-[#465275] hover:text-white"
                            >
                              {item}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  <p className="whitespace-pre-wrap text-sm leading-6 text-pretty text-[#eef2ff]">{message.content}</p>
                )}
              </article>
            ))}
            {asking && (
              <div className="grid max-w-[52rem] grid-cols-[2rem_minmax(0,1fr)] gap-3">
                <div className="grid size-8 place-items-center rounded-md bg-[#5965f3] text-white">
                  <Search aria-hidden="true" className="size-4" />
                </div>
                <div><p className="mb-2 text-xs text-[#7f899f]">正在检索、核验证据并生成回答…</p><SkeletonRows /></div>
              </div>
            )}
          </div>

          <div className="border-t border-[#202941] bg-[#080b16] p-4">
            <ErrorNote message={error} />
            <label htmlFor="knowledge-question" className="sr-only">向知识库提问</label>
            <div className="flex items-end gap-2 rounded-lg border border-[#2a3552] bg-[#0a0e1b] p-2 focus-within:border-[#5965f3]">
              <textarea
                id="knowledge-question"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void ask();
                  }
                }}
                rows={2}
                className="max-h-40 min-h-12 flex-1 resize-y bg-transparent px-2 py-2 text-sm leading-6 text-slate-100 outline-none placeholder:text-[#667087]"
                placeholder={pendingAgentRunId ? "回复面试准备 Agent 的追问…" : "例如：MySQL 索引是基于什么实现的？"}
              />
              <Button onClick={() => void ask()} disabled={asking || question.trim().length < 2} aria-label="发送问题" className="size-11 shrink-0 px-0">
                <Send aria-hidden="true" className="size-4" />
              </Button>
            </div>
            <div className="mt-2 flex items-center justify-between gap-3 text-xs text-[#69748a]">
              <span>Enter 发送 · Shift + Enter 换行</span>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => void startInterviewPrep()}
                  disabled={asking || question.trim().length < 2 || Boolean(pendingAgentRunId)}
                  className="font-medium text-[#8c97ff] hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
                >
                  面试准备 Agent
                </button>
                <span className="inline-flex items-center gap-1"><CornerDownLeft aria-hidden="true" className="size-3.5" />{pendingAgentRunId ? "发送回复可继续" : "最多检索 8 个片段"}</span>
              </div>
            </div>
          </div>
        </Panel>

        <div className="space-y-5">
          <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100">
            <div className="flex items-center gap-2">
              <BookOpenText aria-hidden="true" className="size-4 text-[#8c97ff]" />
              <h2 className="font-semibold text-balance">检索范围</h2>
            </div>
            <p className="mt-2 text-xs leading-5 text-pretty text-[#7f899f]">默认搜索全部知识；选择分类可以减少无关召回。</p>
            <div className="mt-4 flex flex-wrap gap-2">
              {knowledgeTypes.map((item) => (
                <button
                  type="button"
                  key={item.value}
                  aria-pressed={selectedTypes.includes(item.value)}
                  onClick={() => toggleType(item.value)}
                  className={cn(
                    "rounded-full border px-3 py-1.5 text-xs font-medium",
                    selectedTypes.includes(item.value)
                      ? "border-[#6170ed] bg-[#171d39] text-[#c4caff]"
                      : "border-[#27314c] bg-[#080b16] text-[#7f899f] hover:border-[#465275] hover:text-white",
                  )}
                >
                  {item.label}
                </button>
              ))}
            </div>
            {selectedTypes.length > 0 && (
              <button type="button" onClick={() => setSelectedTypes([])} className="mt-3 text-xs text-[#8c97ff] hover:text-white">清除分类筛选</button>
            )}
          </Panel>

          <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2"><FileText aria-hidden="true" className="size-4 text-[#8c97ff]" /><h2 className="font-semibold text-balance">本轮证据</h2></div>
              <span className="font-mono text-xs tabular-nums text-[#7f899f]">{activeCitations.length}</span>
            </div>
            {!activeCitations.length ? (
              <div className="mt-4"><EmptyState title="等待引用" detail="提问后，支持回答的知识片段会显示在这里。" action={<button type="button" onClick={() => setQuestion(examples[0])} className="text-sm font-semibold text-[#8c97ff] hover:text-white">试试示例问题</button>} /></div>
            ) : (
              <ol className="mt-4 space-y-3">
                {activeCitations.map((citation, index) => (
                  <li key={citation.chunk_id} className="rounded-lg border border-[#222b43] bg-[#080b16] p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-xs font-semibold text-[#c7cedd]">{index + 1}. {citation.title}</span>
                      <span className="font-mono text-[11px] tabular-nums text-[#69748a]">{citation.score.toFixed(3)}</span>
                    </div>
                    <p className="mt-2 line-clamp-5 text-xs leading-5 text-pretty text-[#7f899f]">{citation.content}</p>
                    <p className="mt-2 text-[11px] text-[#667087]">{knowledgeTypes.find((item) => item.value === citation.document_type)?.label ?? citation.document_type}</p>
                  </li>
                ))}
              </ol>
            )}
          </Panel>

          <div className="flex items-start gap-3 rounded-lg border border-[#254c42] bg-[#0b211c] p-4 text-sm text-[#9adfc5]">
            <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            <p className="leading-6 text-pretty">知识和记忆都按当前用户隔离；你可以删除任意会话或长期记忆。</p>
          </div>
        </div>
      </div>

      <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100">
        <h2 className="text-sm font-semibold text-balance">可以这样问</h2>
        <div className="mt-3 grid gap-2 md:grid-cols-3">
          {examples.map((example) => (
            <button type="button" key={example} onClick={() => setQuestion(example)} className="rounded-lg border border-[#27314c] bg-[#080b16] p-3 text-left text-sm leading-6 text-pretty text-[#9aa4b8] hover:border-[#465275] hover:text-white">
              {example}
            </button>
          ))}
        </div>
      </Panel>
    </div>
  );
}
