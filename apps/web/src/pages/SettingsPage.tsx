import { useEffect, useState, type ReactNode } from "react";
import { Cable, Eye, EyeOff, KeyRound, RefreshCw, Save } from "lucide-react";
import { Badge, Button, ErrorNote, Panel } from "../components/ui";
import { api } from "../lib/api";
const fieldClass = "min-h-10 w-full rounded-md border border-[#242e47] bg-[#080b16] px-3 py-2 text-sm text-slate-100 placeholder:text-[#667087] focus:border-[#5965f3] focus:outline-none";
const split = (value: string) => value.split(/[，,、\n]/).map((item) => item.trim()).filter(Boolean);
const SETTINGS_KEY = "job-radar-console-settings";
type ModelSettings = {
  chatProvider: string;
  chatApiKey: string;
  chatBaseUrl: string;
  chatModel: string;
  embeddingProvider: string;
  embeddingApiKey: string;
  embeddingBaseUrl: string;
  embeddingModel: string;
};
type BackendModelSettings = {
  chat_provider: string;
  chat_base_url: string;
  chat_model: string;
  embedding_provider: string;
  embedding_base_url: string;
  embedding_model: string;
  embedding_dimensions: number;
  has_chat_api_key: boolean;
  has_embedding_api_key: boolean;
};
const MODEL_DEFAULTS: ModelSettings = {
  chatProvider: "fake",
  chatApiKey: "",
  chatBaseUrl: "",
  chatModel: "",
  embeddingProvider: "fake",
  embeddingApiKey: "",
  embeddingBaseUrl: "",
  embeddingModel: "",
};
type ProviderPreset = { label: string; baseUrl: string; model: string };
const CHAT_PROVIDERS: Record<string, ProviderPreset> = {
  fake: { label: "本地确定性模型", baseUrl: "", model: "" },
  deepseek: { label: "DeepSeek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  dashscope: { label: "通义千问 / DashScope", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  moonshot: { label: "Kimi / Moonshot", baseUrl: "https://api.moonshot.cn/v1", model: "kimi-k3" },
  zhipu: { label: "智谱 GLM", baseUrl: "https://open.bigmodel.cn/api/paas/v4", model: "glm-5.2" },
  siliconflow: { label: "硅基流动", baseUrl: "https://api.siliconflow.cn/v1", model: "Qwen/Qwen2.5-72B-Instruct" },
  minimax: { label: "MiniMax", baseUrl: "https://api.minimaxi.com/v1", model: "MiniMax-M2.7" },
  openai: { label: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "gpt-4.1-mini" },
  openrouter: { label: "OpenRouter", baseUrl: "https://openrouter.ai/api/v1", model: "openai/gpt-4.1-mini" },
  ollama: { label: "Ollama（本地）", baseUrl: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b" },
  custom: { label: "自定义兼容接口", baseUrl: "", model: "" },
};
const EMBEDDING_PROVIDERS: Record<string, ProviderPreset> = {
  fake: { label: "本地确定性向量", baseUrl: "", model: "" },
  dashscope: { label: "通义千问 / DashScope", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "text-embedding-v4" },
  zhipu: { label: "智谱 Embedding", baseUrl: "https://open.bigmodel.cn/api/paas/v4", model: "embedding-3" },
  siliconflow: { label: "硅基流动", baseUrl: "https://api.siliconflow.cn/v1", model: "Qwen/Qwen3-Embedding-0.6B" },
  openai: { label: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "text-embedding-3-small" },
  openrouter: { label: "OpenRouter", baseUrl: "https://openrouter.ai/api/v1", model: "openai/text-embedding-3-small" },
  ollama: { label: "Ollama（本地）", baseUrl: "http://127.0.0.1:11434/v1", model: "all-minilm" },
  custom: { label: "自定义兼容接口", baseUrl: "", model: "" },
};

function readModelSettings(): ModelSettings {
  try {
    const stored = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") as Record<string, string>;
    return {
      ...MODEL_DEFAULTS,
      chatProvider: stored.chatProvider || stored.provider || "fake",
      chatApiKey: stored.chatApiKey || stored.apiKey || "",
      chatBaseUrl: stored.chatBaseUrl || stored.baseUrl || "",
      chatModel: stored.chatModel || stored.model || "",
      embeddingProvider: stored.embeddingProvider || "fake",
      embeddingApiKey: stored.embeddingApiKey || "",
      embeddingBaseUrl: stored.embeddingBaseUrl || "",
      embeddingModel: stored.embeddingModel || "",
    };
  } catch {
    return MODEL_DEFAULTS;
  }
}

export function SettingsPage({ userId, updateUserId }: { userId: string; updateUserId: (value: string) => void }) {
  const [modelSettings, setModelSettings] = useState(readModelSettings);
  const [backendSettings, setBackendSettings] = useState<BackendModelSettings | null>(null);
  const [showChatKey, setShowChatKey] = useState(false);
  const [showEmbeddingKey, setShowEmbeddingKey] = useState(false);
  const [modelBusy, setModelBusy] = useState(false);
  const [roles, setRoles] = useState("AI 应用开发实习生, Python 后端实习生");
  const [cities, setCities] = useState("上海, 杭州");
  const [skills, setSkills] = useState("Python, FastAPI, PostgreSQL, RAG");
  const [experience, setExperience] = useState("AI Job Radar, 混合检索, Agent");
  const [availability, setAvailability] = useState("每周 4 天，可连续实习 6 个月");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api<BackendModelSettings>("/api/v1/model-settings")
      .then((settings) => {
        if (!active) return;
        setBackendSettings(settings);
        const backendConfigured = settings.chat_provider !== "fake" || settings.embedding_provider !== "fake" || Boolean(settings.chat_model || settings.embedding_model || settings.chat_base_url || settings.embedding_base_url);
        if (!backendConfigured) return;
        setModelSettings((current) => ({
          ...current,
          chatProvider: settings.chat_provider,
          chatBaseUrl: settings.chat_base_url,
          chatModel: settings.chat_model,
          embeddingProvider: settings.embedding_provider,
          embeddingBaseUrl: settings.embedding_base_url,
          embeddingModel: settings.embedding_model,
        }));
      })
      .catch((reason: Error) => active && setError(reason.message));
    return () => { active = false; };
  }, []);

  function updateModel<K extends keyof ModelSettings>(key: K, value: ModelSettings[K]) {
    setModelSettings((current) => ({ ...current, [key]: value }));
  }

  function chooseChatProvider(provider: string) {
    const defaults = CHAT_PROVIDERS[provider];
    setModelSettings((current) => ({ ...current, chatProvider: provider, chatBaseUrl: defaults.baseUrl, chatModel: defaults.model }));
  }

  function chooseEmbeddingProvider(provider: string) {
    const defaults = EMBEDDING_PROVIDERS[provider];
    setModelSettings((current) => ({ ...current, embeddingProvider: provider, embeddingBaseUrl: defaults.baseUrl, embeddingModel: defaults.model }));
  }

  async function persistModelSettings() {
    const saved = await api<BackendModelSettings>("/api/v1/model-settings", {
      method: "PUT",
      body: JSON.stringify({
        chat_provider: modelSettings.chatProvider,
        chat_api_key: modelSettings.chatApiKey || null,
        chat_base_url: modelSettings.chatBaseUrl,
        chat_model: modelSettings.chatModel,
        embedding_provider: modelSettings.embeddingProvider,
        embedding_api_key: modelSettings.embeddingApiKey || null,
        embedding_base_url: modelSettings.embeddingBaseUrl,
        embedding_model: modelSettings.embeddingModel,
        embedding_dimensions: 512,
      }),
    });
    setBackendSettings(saved);
    const previous = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") as Record<string, unknown>;
    localStorage.setItem(SETTINGS_KEY, JSON.stringify({
      ...previous,
      chatProvider: modelSettings.chatProvider,
      chatBaseUrl: modelSettings.chatBaseUrl,
      chatModel: modelSettings.chatModel,
      embeddingProvider: modelSettings.embeddingProvider,
      embeddingBaseUrl: modelSettings.embeddingBaseUrl,
      embeddingModel: modelSettings.embeddingModel,
      apiKey: "",
      chatApiKey: "",
      embeddingApiKey: "",
    }));
    setModelSettings((current) => ({ ...current, chatApiKey: "", embeddingApiKey: "" }));
    return saved;
  }

  async function save() {
    setModelBusy(true);
    setError(null);
    try {
      await persistModelSettings();
      await api("/api/v1/profiles", { method: "POST", body: JSON.stringify({ user_id: userId, target_roles: split(roles), target_cities: split(cities), skills: split(skills), experience_keywords: split(experience), availability }) });
      setNotice("模型配置已写入后端，候选人资料已保存。");
    } catch (reason) { setError((reason as Error).message); }
    finally { setModelBusy(false); }
  }

  async function testConnection() {
    setModelBusy(true);
    setError(null);
    try {
      await persistModelSettings();
      const result = await api<{ chat: string; embedding: string }>("/api/v1/model-settings/test", { method: "POST" });
      setNotice(`连接成功：Chat ${result.chat}，Embedding ${result.embedding}。`);
    } catch (reason) { setError((reason as Error).message); }
    finally { setModelBusy(false); }
  }

  async function reindex() {
    setModelBusy(true);
    setError(null);
    try {
      await persistModelSettings();
      const result = await api<{ reindexed_chunks: number }>("/api/v1/model-settings/reindex", { method: "POST", body: JSON.stringify({ user_id: userId }) });
      setNotice(`向量索引重建完成，共更新 ${result.reindexed_chunks} 个知识片段。`);
    } catch (reason) { setError((reason as Error).message); }
    finally { setModelBusy(false); }
  }

  return <div className="space-y-5">
    <ErrorNote message={error} />
    <Panel className="overflow-hidden border-[#26304c] bg-[#0b0f1d] p-0 text-slate-100">
      <div className="border-b border-[#202941] bg-[#080b16] p-5"><div className="flex items-start justify-between gap-4"><div><p className="text-[11px] font-semibold tracking-[0.18em] text-[#7a84ff]">RUNTIME MODEL GATEWAY</p><h2 className="mt-2 text-lg font-semibold">后端模型配置</h2><p className="mt-1 text-sm text-[#7f899f]">Chat 用于面试评分，Embedding 用于 RAG 入库与检索。保存后立即生效，无需重启 API。</p></div><KeyRound className="size-5 text-[#7a84ff]" /></div></div>
      <div className="grid gap-6 p-5 xl:grid-cols-2">
        <section className="rounded-lg border border-[#222b43] bg-[#080b16] p-4">
          <div className="mb-4 flex items-center justify-between"><div><p className="text-sm font-semibold">Chat / 面试评分</p><p className="mt-1 text-xs text-[#7f899f]">OpenAI 兼容的 /chat/completions</p></div><Badge tone={modelSettings.chatProvider === "fake" ? "stone" : "green"}>{modelSettings.chatProvider}</Badge></div>
          <div className="grid gap-3">
            <Field label="Chat 平台"><select className={fieldClass} value={modelSettings.chatProvider} onChange={(e) => chooseChatProvider(e.target.value)}>{Object.entries(CHAT_PROVIDERS).map(([value, preset]) => <option key={value} value={value}>{preset.label}</option>)}</select></Field>
            <Field label="Chat API Key"><SecretInput value={modelSettings.chatApiKey} onChange={(value) => updateModel("chatApiKey", value)} visible={showChatKey} onToggle={() => setShowChatKey((value) => !value)} placeholder={backendSettings?.has_chat_api_key ? "后端已保存；留空保持原 Key" : "输入 Chat API Key"} /></Field>
            <Field label="Chat Base URL"><input className={fieldClass} value={modelSettings.chatBaseUrl} onChange={(e) => updateModel("chatBaseUrl", e.target.value)} /></Field>
            <Field label="Chat 模型"><input className={fieldClass} value={modelSettings.chatModel} onChange={(e) => updateModel("chatModel", e.target.value)} placeholder="例如 deepseek-chat" /></Field>
          </div>
        </section>
        <section className="rounded-lg border border-[#222b43] bg-[#080b16] p-4">
          <div className="mb-4 flex items-center justify-between"><div><p className="text-sm font-semibold">Embedding / RAG 向量</p><p className="mt-1 text-xs text-[#7f899f]">OpenAI 兼容的 /embeddings</p></div><Badge tone={modelSettings.embeddingProvider === "fake" ? "stone" : "green"}>{modelSettings.embeddingProvider}</Badge></div>
          <div className="grid gap-3">
            <Field label="Embedding 平台"><select className={fieldClass} value={modelSettings.embeddingProvider} onChange={(e) => chooseEmbeddingProvider(e.target.value)}>{Object.entries(EMBEDDING_PROVIDERS).map(([value, preset]) => <option key={value} value={value}>{preset.label}</option>)}</select></Field>
            <Field label="Embedding API Key"><SecretInput value={modelSettings.embeddingApiKey} onChange={(value) => updateModel("embeddingApiKey", value)} visible={showEmbeddingKey} onToggle={() => setShowEmbeddingKey((value) => !value)} placeholder={backendSettings?.has_embedding_api_key ? "后端已保存；留空保持原 Key" : "输入 Embedding API Key"} /></Field>
            <Field label="Embedding Base URL"><input className={fieldClass} value={modelSettings.embeddingBaseUrl} onChange={(e) => updateModel("embeddingBaseUrl", e.target.value)} /></Field>
            <Field label="Embedding 模型（固定输出 512 维）"><input className={fieldClass} value={modelSettings.embeddingModel} onChange={(e) => updateModel("embeddingModel", e.target.value)} placeholder="例如 text-embedding-v4" /></Field>
          </div>
        </section>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-[#202941] px-5 py-4">
        <Button onClick={testConnection} disabled={modelBusy}><Cable className="size-4" />测试连接</Button>
        <Button onClick={reindex} disabled={modelBusy} className="bg-[#151c32] ring-1 ring-[#303b60] hover:bg-[#1b2340]"><RefreshCw className={`size-4 ${modelBusy ? "animate-spin" : ""}`} />重建 RAG 向量</Button>
        <p className="ml-auto max-w-xl text-xs leading-5 text-[#7f899f]">更换 Embedding 后必须重建向量。API Key 只写入后端 storage/model_settings.json，不再保存在浏览器。</p>
      </div>
    </Panel>
    <Panel className="border-[#26304c] bg-[#0b0f1d] p-5 text-slate-100"><h2 className="text-lg font-semibold">候选人资料</h2><p className="mt-1 text-sm text-[#7f899f]">配置用户标识和匹配所需的求职信息。</p><div className="mt-5 grid gap-4"><Field label="用户 ID"><input className={fieldClass} value={userId} onChange={(e) => updateUserId(e.target.value)} /></Field><div className="grid gap-4 md:grid-cols-2"><Field label="目标岗位"><input className={fieldClass} value={roles} onChange={(e) => setRoles(e.target.value)} /></Field><Field label="目标城市"><input className={fieldClass} value={cities} onChange={(e) => setCities(e.target.value)} /></Field><Field label="技能"><textarea className={`${fieldClass} min-h-24`} value={skills} onChange={(e) => setSkills(e.target.value)} /></Field><Field label="项目关键词"><textarea className={`${fieldClass} min-h-24`} value={experience} onChange={(e) => setExperience(e.target.value)} /></Field></div><Field label="可实习时间"><input className={fieldClass} value={availability} onChange={(e) => setAvailability(e.target.value)} /></Field><div className="flex items-center justify-between gap-3">{notice && <p className="text-sm text-emerald-300">{notice}</p>}<Button onClick={save} disabled={modelBusy} className="ml-auto"><Save className="size-4" />保存全部设置</Button></div></div></Panel>
  </div>;
}

function SecretInput({ value, onChange, visible, onToggle, placeholder }: { value: string; onChange: (value: string) => void; visible: boolean; onToggle: () => void; placeholder: string }) {
  return <div className="relative"><input className={`${fieldClass} pr-11`} type={visible ? "text" : "password"} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} autoComplete="off" /><button type="button" aria-label={visible ? "隐藏 API Key" : "显示 API Key"} onClick={onToggle} className="absolute right-1 top-1/2 grid size-9 -translate-y-1/2 place-items-center rounded text-[#7f899f] hover:bg-[#151c32] hover:text-white">{visible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</button></div>;
}

function Field({ label, children }: { label: string; children: ReactNode }) { return <label className="grid gap-1.5 text-xs text-[#8d97ad]"><span>{label}</span>{children}</label>; }
