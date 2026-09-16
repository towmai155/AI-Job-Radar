import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  BookOpen,
  Database,
  Download,
  Pencil,
  FileText,
  FileUp,
  RefreshCw,
  Save,
  ScanText,
  UploadCloud,
} from "lucide-react";
import { Button, EmptyState, ErrorNote, Panel, SkeletonRows } from "../components/ui";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import type { KnowledgeDocument } from "../types";

const fieldClass =
  "min-h-10 w-full rounded-md border border-[#242e47] bg-[#080b16] px-3 py-2 text-sm text-slate-100 placeholder:text-[#667087] focus:border-[#5965f3] focus:outline-none";

const KNOWLEDGE_TYPES = [
  { value: "job", label: "职位 JD", description: "岗位职责、要求与业务场景" },
  { value: "resume", label: "简历", description: "教育、经历与技能证据" },
  { value: "project", label: "项目经验", description: "项目设计、难点与成果" },
  { value: "interview_question", label: "面试题库", description: "题目、答案与追问方向" },
  { value: "technical_knowledge", label: "技术栈", description: "框架、语言与工程实践" },
  { value: "interview_review", label: "面试复盘", description: "薄弱项与改进记录" },
  { value: "career_guide", label: "求职方法", description: "简历、面试与职业规划" },
  { value: "company_research", label: "公司研究", description: "业务、产品与团队信息" },
  { value: "general", label: "通用资料", description: "其他可检索的学习材料" },
] as const;

const typeLabels = Object.fromEntries(KNOWLEDGE_TYPES.map((item) => [item.value, item.label]));

export function KnowledgePage({ userId }: { userId: string }) {
  const [type, setType] = useState("resume");
  const [mode, setMode] = useState<"file" | "text">("file");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [enableOcr, setEnableOcr] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [rebuilding, setRebuilding] = useState(false);

  const loadDocuments = useCallback(async () => {
    setLoadingDocuments(true);
    setListError(null);
    try {
      const result = await api<KnowledgeDocument[]>(
        `/api/v1/rag/documents?user_id=${encodeURIComponent(userId)}`,
      );
      setDocuments(result);
    } catch (reason) {
      setListError((reason as Error).message);
    } finally {
      setLoadingDocuments(false);
    }
  }, [userId]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  async function ingest() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api<{ chunk_count: number; deduplicated: boolean }>(
        "/api/v1/rag/documents",
        {
          method: "POST",
          body: JSON.stringify({
            user_id: userId,
            document_type: type,
            title,
            content,
            metadata: {},
          }),
        },
      );
      setNotice(
        result.deduplicated
          ? "该内容已存在，已确认原始 TXT 文件状态。"
          : `导入完成，生成 ${result.chunk_count} 个知识片段，并保存原始 TXT 文件。`,
      );
      setContent("");
      await loadDocuments();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function upload() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const body = new FormData();
      body.append("user_id", userId);
      body.append("document_type", type);
      body.append("file", file);
      body.append("title", title);
      body.append("enable_ocr", String(enableOcr));
      const result = await api<{
        chunk_count: number;
        deduplicated: boolean;
        page_count: number;
        ocr_pages: number[];
        ocr_image_count: number;
      }>("/api/v1/rag/documents/upload", { method: "POST", body });
      const ocrCount = result.ocr_pages.length + result.ocr_image_count;
      setNotice(
        result.deduplicated
          ? "该文件内容已存在，已保留原始文件。"
          : `导入完成：${result.page_count} 页、${result.chunk_count} 个片段${
              ocrCount ? `，OCR 识别 ${ocrCount} 处` : ""
            }。`,
      );
      setFile(null);
      await loadDocuments();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function updateDocument(
    document: KnowledgeDocument,
    values: { title: string; documentType: string; tags: string[] },
  ) {
    setError(null);
    setNotice(null);
    await api<KnowledgeDocument>(
      `/api/v1/rag/documents/${document.id}?user_id=${encodeURIComponent(userId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({
          title: values.title,
          document_type: values.documentType,
          tags: values.tags,
        }),
      },
    );
    setNotice("Document details updated; retrieval filters now use the corrected type.");
    await loadDocuments();
  }

  async function rebuildKnowledge() {
    setRebuilding(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api<{
        rebuilt_documents: number;
        rebuilt_chunks: number;
        skipped_documents: number;
        failed_documents: string[];
      }>("/api/v1/rag/documents/rebuild", {
        method: "POST",
        body: JSON.stringify({ user_id: userId }),
      });
      setNotice(
        result.failed_documents.length
          ? `Rebuilt ${result.rebuilt_documents} documents; ${result.failed_documents.length} failed.`
          : `Rebuilt ${result.rebuilt_documents} documents and ${result.rebuilt_chunks} chunks.`,
      );
      await loadDocuments();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setRebuilding(false);
    }
  }

  const physicalFileCount = documents.filter((document) => document.has_original_file).length;

  return (
    <div className="space-y-5">
      <Panel className="overflow-hidden border-[#26304c] bg-[#0b0f1d] p-0 text-slate-100">
        <div className="border-b border-[#202941] bg-[#080b16] px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="grid size-10 place-items-center rounded-lg border border-[#313b61] bg-[#171d39]">
                <BookOpen className="size-5 text-[#8b95ff]" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-balance">本地知识入口</h2>
                <p className="mt-0.5 text-sm text-pretty text-[#7f899f]">
                  原始文件落盘保存，解析内容进入 BM25 与向量混合索引
                </p>
              </div>
            </div>
            <div className="flex rounded-lg border border-[#252e49] bg-[#0c1020] p-1">
              <button
                type="button"
                onClick={() => setMode("file")}
                className={cn(
                  "rounded-md px-3 py-1.5 text-xs",
                  mode === "file" ? "bg-[#5865e8] text-white" : "text-[#8993a8] hover:text-white",
                )}
              >
                文件导入
              </button>
              <button
                type="button"
                onClick={() => setMode("text")}
                className={cn(
                  "rounded-md px-3 py-1.5 text-xs",
                  mode === "text" ? "bg-[#5865e8] text-white" : "text-[#8993a8] hover:text-white",
                )}
              >
                粘贴文本
              </button>
            </div>
          </div>
        </div>

        <div className="grid gap-5 p-5 lg:grid-cols-[minmax(0,1fr)_18rem]">
          <section className="space-y-4">
            <Field label="知识分类">
              <select className={fieldClass} value={type} onChange={(event) => setType(event.target.value)}>
                {KNOWLEDGE_TYPES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label} · {item.description}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="文档标题（文件导入时可留空）">
              <input
                className={fieldClass}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="例如：后端开发实习简历 / FastAPI 面试题"
              />
            </Field>

            {mode === "file" ? (
              <>
                <label
                  htmlFor="knowledge-file"
                  className="group grid min-h-52 cursor-pointer place-items-center rounded-xl border border-dashed border-[#344064] bg-[#0a0e1a] p-6 text-center hover:border-[#6472ed]"
                >
                  <input
                    id="knowledge-file"
                    className="sr-only"
                    type="file"
                    accept=".md,.markdown,.txt,.pdf,text/plain,text/markdown,application/pdf"
                    onChange={(event) => setFile(event.target.files?.[0] || null)}
                  />
                  <div>
                    <div className="mx-auto grid size-12 place-items-center rounded-xl border border-[#35416a] bg-[#171e38] text-[#8c97ff]">
                      <UploadCloud className="size-6" />
                    </div>
                    <p className="mt-4 text-sm font-medium text-slate-100">
                      {file ? file.name : "选择 Markdown、TXT 或 PDF"}
                    </p>
                    <p className="mt-1 text-xs text-pretty text-[#758097]">
                      {file
                        ? `${formatBytes(file.size)} · 点击可重新选择`
                        : "最大 20 MB；数据库保存索引，storage 目录保留原始文件"}
                    </p>
                  </div>
                </label>
                <label className="flex items-start gap-3 rounded-lg border border-[#222b43] bg-[#080b16] p-3">
                  <input
                    type="checkbox"
                    checked={enableOcr}
                    onChange={(event) => setEnableOcr(event.target.checked)}
                    className="mt-0.5 size-4 accent-[#6975ee]"
                  />
                  <ScanText className="mt-0.5 size-4 shrink-0 text-[#8c97ff]" />
                  <span>
                    <span className="block text-sm text-[#d5dae5]">扫描 PDF 与图片文字识别</span>
                    <span className="mt-0.5 block text-xs leading-5 text-pretty text-[#717c92]">
                      有文字层时直接提取；扫描页和内嵌图片才调用本地 OCR。
                    </span>
                  </span>
                </label>
              </>
            ) : (
              <Field label="知识内容（提交后自动保存为 TXT 文件）">
                <textarea
                  className={`${fieldClass} min-h-64 resize-y`}
                  value={content}
                  onChange={(event) => setContent(event.target.value)}
                  placeholder="粘贴 Markdown 或纯文本，至少 10 个字符……"
                />
              </Field>
            )}

            <ErrorNote message={error} />
            {notice ? (
              <p className="rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-3 py-2 text-sm text-pretty text-emerald-300">
                {notice}
              </p>
            ) : null}
            <div className="flex justify-end">
              <Button
                onClick={mode === "file" ? upload : ingest}
                disabled={busy || (mode === "file" ? !file : !title.trim() || content.trim().length < 10)}
              >
                {mode === "file" ? <FileUp className="size-4" /> : <Save className="size-4" />}
                {busy ? "正在保存并建立索引……" : "写入知识库"}
              </Button>
            </div>
          </section>

          <aside className="rounded-xl border border-[#222b43] bg-[#080b16] p-4">
            <p className="text-xs font-semibold text-[#7782f0]">知识分类</p>
            <div className="mt-4 space-y-2">
              {KNOWLEDGE_TYPES.map((item, index) => (
                <button
                  type="button"
                  key={item.value}
                  onClick={() => setType(item.value)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-lg border p-2.5 text-left",
                    type === item.value
                      ? "border-[#46538c] bg-[#151c34]"
                      : "border-transparent hover:border-[#242e49] hover:bg-[#0e1324]",
                  )}
                >
                  <span className="grid size-7 shrink-0 place-items-center rounded-md bg-[#151b30] font-mono text-[10px] text-[#8c97ff]">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span>
                    <span className="block text-xs font-medium text-[#d5dae5]">{item.label}</span>
                    <span className="mt-0.5 block text-[11px] text-[#69748a]">{item.description}</span>
                  </span>
                </button>
              ))}
            </div>
          </aside>
        </div>
      </Panel>

      <Panel className="bg-[#0b0f1d] text-slate-100">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-balance">已添加的知识资料</h2>
            <p className="mt-1 text-sm text-pretty text-[#7f899f]">
              共 {documents.length} 条数据库记录，{physicalFileCount} 个原始文件可下载。
            </p>
          </div>
          <div className="flex items-center gap-2">
            <ConfirmDialog
              trigger={
                <Button disabled={rebuilding || physicalFileCount === 0}>
                  <RefreshCw className="size-4" />
                  {rebuilding ? "正在重建…" : "重建索引"}
                </Button>
              }
              title="重建知识库索引？"
              detail="系统会重新清洗、切分已保存的原始文件并生成向量。没有原始文件的记录会跳过。"
              confirmLabel="立即重建"
              onConfirm={() => void rebuildKnowledge()}
            />
          <button
            type="button"
            aria-label="刷新知识资料列表"
            onClick={() => void loadDocuments()}
            disabled={loadingDocuments}
            className="grid size-10 place-items-center rounded-md border border-[#29334c] text-[#9da7bb] hover:border-[#46538c] hover:text-white disabled:opacity-50"
          >
            <RefreshCw className="size-4" />
          </button>
          </div>
        </div>

        <ErrorNote message={listError} />
        {loadingDocuments ? (
          <SkeletonRows />
        ) : documents.length === 0 ? (
          <EmptyState title="还没有知识资料" detail="在上方选择文件或粘贴文本，建立第一条可追溯的知识记录。" />
        ) : (
          <div className="divide-y divide-[#202941] overflow-hidden rounded-lg border border-[#202941]">
            {documents.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                userId={userId}
                onUpdate={updateDocument}
              />
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}

function DocumentRow({
  document,
  userId,
  onUpdate,
}: {
  document: KnowledgeDocument;
  userId: string;
  onUpdate: (
    document: KnowledgeDocument,
    values: { title: string; documentType: string; tags: string[] },
  ) => Promise<void>;
}) {
  const hasMissingFile = Boolean(document.stored_path) && !document.has_original_file;
  const documentTags = document.tags ?? [];
  const [title, setTitle] = useState(document.title);
  const [documentType, setDocumentType] = useState(document.document_type);
  const [tags, setTags] = useState(documentTags.join(", "));
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  useEffect(() => {
    setTitle(document.title);
    setDocumentType(document.document_type);
    setTags((document.tags ?? []).join(", "));
  }, [document]);

  async function saveChanges() {
    const cleanedTitle = title.trim();
    if (!cleanedTitle) {
      setEditError("A title is required.");
      return;
    }
    setSaving(true);
    setEditError(null);
    try {
      await onUpdate(document, {
        title: cleanedTitle,
        documentType,
        tags: tags.split(",").map((tag) => tag.trim()).filter(Boolean),
      });
    } catch (reason) {
      setEditError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <article className="flex flex-col gap-3 bg-[#090d19] p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 items-start gap-3">
        <div className="grid size-10 shrink-0 place-items-center rounded-lg border border-[#29334c] bg-[#11172a]">
          {document.has_original_file ? (
            <FileText className="size-5 text-[#8b95ff]" />
          ) : (
            <Database className="size-5 text-[#778198]" />
          )}
        </div>
        <div className="min-w-0">
          <h3 className="truncate text-sm font-semibold text-slate-100">{document.title}</h3>
          <p className="mt-1 text-xs text-[#7f899f]">
            {typeLabels[document.document_type] || document.document_type} ·{" "}
            <span className="tabular-nums">{document.chunk_count}</span> 个片段
            {document.file_size != null ? ` · ${formatBytes(document.file_size)}` : ""}
          </p>
          <p
            className={cn(
              "mt-1 truncate text-xs",
              hasMissingFile
                ? "text-rose-300"
                : document.has_original_file
                  ? "text-emerald-300"
                  : "text-[#69748a]",
            )}
          >
            {hasMissingFile
              ? `原始文件缺失 · ${document.file_name || document.stored_path}`
              : document.has_original_file
                ? `原始文件已保存 · ${document.file_name}`
                : "数据库生成记录 · 无原始上传文件"}
          </p>
        </div>
      </div>
      {document.has_original_file ? (
        <a
          href={`/api/v1/rag/documents/${document.id}/file?user_id=${encodeURIComponent(userId)}`}
          className="inline-flex min-h-10 shrink-0 items-center justify-center gap-2 rounded-md border border-[#313b55] px-3 py-2 text-sm font-medium text-[#cbd2df] hover:border-[#526092] hover:text-white"
        >
          <Download className="size-4" />
          下载原文件
        </a>
      ) : null}
      <details className="relative shrink-0">
        <summary className="inline-flex min-h-10 cursor-pointer list-none items-center justify-center gap-2 rounded-md border border-[#313b55] px-3 py-2 text-sm font-medium text-[#cbd2df] hover:border-[#526092] hover:text-white">
          <Pencil className="size-4" aria-hidden="true" />
          Edit details
        </summary>
        <div className="absolute right-0 z-10 mt-2 grid w-80 gap-3 rounded-lg border border-[#313b55] bg-[#0c1020] p-3 shadow-lg">
          <label className="grid gap-1 text-xs text-[#aab2c4]">
            <span>Title</span>
            <input className={fieldClass} value={title} onChange={(event) => setTitle(event.target.value)} />
          </label>
          <label className="grid gap-1 text-xs text-[#aab2c4]">
            <span>Knowledge type</span>
            <select className={fieldClass} value={documentType} onChange={(event) => setDocumentType(event.target.value)}>
              {KNOWLEDGE_TYPES.map((item) => (
                <option key={item.value} value={item.value}>{item.label}</option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-xs text-[#aab2c4]">
            <span>Tags (comma-separated)</span>
            <input className={fieldClass} value={tags} onChange={(event) => setTags(event.target.value)} />
          </label>
          {editError ? <p className="text-xs text-rose-300" role="alert">{editError}</p> : null}
          <Button onClick={() => void saveChanges()} disabled={saving} className="justify-center">
            {saving ? "Saving…" : "Save changes"}
          </Button>
        </div>
      </details>
    </article>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1.5 text-xs text-[#8d97ad]">
      <span>{label}</span>
      {children}
    </label>
  );
}

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}
