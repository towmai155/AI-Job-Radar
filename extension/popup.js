const DEFAULTS = {
  userId: "11111111-1111-4111-8111-111111111111",
  apiBase: "http://127.0.0.1:8000",
};
let lastScanStatus = null;

const elements = {
  apiBase: document.querySelector("#api-base"),
  capture: document.querySelector("#capture"),
  recent: document.querySelector("#recent"),
  resetScan: document.querySelector("#reset-scan"),
  refresh: document.querySelector("#refresh"),
  saveSettings: document.querySelector("#save-settings"),
  settingsFields: document.querySelector("#settings-fields"),
  status: document.querySelector("#status"),
  startScan: document.querySelector("#start-scan"),
  pauseScan: document.querySelector("#pause-scan"),
  stopScan: document.querySelector("#stop-scan"),
  scanCount: document.querySelector("#scan-count"),
  scanMessage: document.querySelector("#scan-message"),
  scanProgress: document.querySelector("#scan-progress"),
  scanScore: document.querySelector("#scan-score"),
  scanState: document.querySelector("#scan-state"),
  toggleSettings: document.querySelector("#toggle-settings"),
  userId: document.querySelector("#user-id"),
};

void initialize();

async function initialize() {
  const settings = await chrome.storage.local.get(DEFAULTS);
  elements.userId.value = settings.userId;
  elements.apiBase.value = settings.apiBase;
  elements.toggleSettings.addEventListener("click", toggleSettings);
  elements.saveSettings.addEventListener("click", saveSettings);
  elements.capture.addEventListener("click", captureCurrentJob);
  elements.startScan.addEventListener("click", startScan);
  elements.pauseScan.addEventListener("click", () => controlScan("pause"));
  elements.stopScan.addEventListener("click", () => controlScan("stop"));
  elements.resetScan.addEventListener("click", () => controlScan("reset"));
  elements.refresh.addEventListener("click", loadRecent);
  elements.recent.addEventListener("click", openRecentJob);
  await loadRecent();
  await refreshScanState();
  window.setInterval(refreshScanState, 800);
}

function toggleSettings() {
  const willOpen = elements.settingsFields.hidden;
  elements.settingsFields.hidden = !willOpen;
  elements.toggleSettings.setAttribute("aria-expanded", String(willOpen));
}

async function saveSettings() {
  const settings = readSettings();
  if (!isUuid(settings.userId)) return showStatus("请输入有效的用户 UUID。", "error");
  await chrome.storage.local.set(settings);
  showStatus("本地连接设置已保存。", "success");
  await loadRecent();
}

async function captureCurrentJob() {
  const settings = readSettings();
  if (!isUuid(settings.userId)) return showStatus("请先在设置中填写有效的用户 UUID。", "error");
  elements.capture.disabled = true;
  showStatus("正在读取当前页面已展示的岗位…");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id || !/^https?:/.test(tab.url || "")) throw new Error("请在招聘网站的岗位详情页使用插件。");
    await ensurePageScripts(tab.id);
    const extracted = await chrome.tabs.sendMessage(tab.id, { type: "job-radar-extract" });
    if (!extracted?.ok) throw new Error(extracted?.error || "页面岗位信息读取失败。");
    const enriched = await chrome.tabs.sendMessage(tab.id, {
      type: "job-radar-enrich-ocr",
      payload: extracted.payload,
      apiBase: settings.apiBase,
    });
    const capturePayload = enriched?.ok ? enriched.payload : extracted.payload;
    delete capturePayload._ocr_regions;
    const response = await chrome.runtime.sendMessage({
      type: "captureJob",
      ...settings,
      payload: capturePayload,
    });
    if (!response?.ok) throw new Error(response?.error || "本地评分失败。");
    const capture = response.data.capture;
    showStatus(`${response.data.deduplicated ? "已更新" : "已收录"}：${capture.job_title}，综合指数 ${capture.composite_score}。`, "success");
    await chrome.storage.local.set({ lastCaptureId: capture.id });
    await loadRecent();
  } catch (error) {
    showStatus(error instanceof Error ? error.message : String(error), "error");
  } finally {
    elements.capture.disabled = false;
  }
}

async function startScan() {
  const settings = readSettings();
  if (!isUuid(settings.userId)) return showStatus("请先在设置中填写有效的用户 UUID。", "error");
  elements.startScan.disabled = true;
  try {
    const tab = await activeWebTab();
    await ensurePageScripts(tab.id);
    const response = await chrome.tabs.sendMessage(tab.id, {
      type: "job-radar-scan-start",
      ...settings,
      pageUrl: tab.url,
      maxJobs: 10,
    });
    if (!response?.ok) throw new Error(response?.error || "扫描启动失败。");
    showStatus("扫描已启动。关闭弹窗不会中断当前页面中的扫描。", "success");
    await refreshScanState();
  } catch (error) {
    showStatus(error instanceof Error ? error.message : String(error), "error");
    elements.startScan.disabled = false;
  }
}

async function controlScan(action) {
  const settings = readSettings();
  try {
    const tab = await activeWebTab();
    await ensurePageScripts(tab.id);
    const saved = await chrome.storage.local.get("jobRadarLastScanState");
    const response = await chrome.tabs.sendMessage(tab.id, {
      type: "job-radar-scan-control",
      action,
      userId: settings.userId,
      pageUrl: saved.jobRadarLastScanState?.pageUrl || tab.url,
    });
    if (!response?.ok) throw new Error(response?.error || "扫描控制失败。");
    if (action === "reset") showStatus("当前用户和页面的扫描进度已重置。", "success");
    await refreshScanState();
  } catch (error) {
    showStatus(error instanceof Error ? error.message : String(error), "error");
  }
}

async function refreshScanState() {
  const saved = await chrome.storage.local.get("jobRadarLastScanState");
  const storedScan = saved.jobRadarLastScanState;
  const scan = !storedScan?.userId || storedScan.userId === readSettings().userId
    ? storedScan || { status: "idle", processedCount: 0, maxJobs: 10, message: "尚未开始扫描。", lastScore: null }
    : { status: "idle", processedCount: 0, maxJobs: 10, message: "当前用户尚未开始扫描。", lastScore: null };
  const labels = { idle: "待机", running: "扫描中", paused: "已暂停", stopped: "已停止", completed: "已完成", failed: "失败" };
  elements.scanState.textContent = labels[scan.status] || scan.status;
  elements.scanState.className = `scan-state ${scan.status}`;
  elements.scanCount.textContent = `${scan.processedCount || 0} / ${scan.maxJobs || 10}`;
  elements.scanScore.textContent = scan.lastScore == null ? "尚无评分" : `最近 ${scan.lastScore} 分`;
  elements.scanMessage.textContent = scan.message || "尚未开始扫描。";
  elements.scanProgress.style.width = `${Math.min(100, ((scan.processedCount || 0) / (scan.maxJobs || 10)) * 100)}%`;
  const active = scan.status === "running";
  const reachedLimit = scan.status === "completed" && scan.processedCount >= scan.maxJobs;
  elements.startScan.disabled = active || reachedLimit;
  elements.startScan.textContent = reachedLimit ? "重置后再扫描" : "开始 / 继续";
  elements.pauseScan.disabled = !active;
  elements.stopScan.disabled = !active;
  elements.resetScan.disabled = active;
  if (scan.status !== lastScanStatus && ["completed", "paused", "stopped"].includes(scan.status)) void loadRecent();
  lastScanStatus = scan.status;
}

async function activeWebTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id || !/^https?:/.test(tab.url || "")) throw new Error("请在招聘网站的岗位页面使用插件。");
  return tab;
}

async function ensurePageScripts(tabId) {
  await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js", "scanner.js"] });
}

async function loadRecent() {
  const settings = readSettings();
  if (!isUuid(settings.userId)) return;
  try {
    const response = await chrome.runtime.sendMessage({ type: "listCaptures", ...settings });
    if (!response?.ok) throw new Error(response?.error || "读取推荐列表失败。");
    renderRecent(response.data);
  } catch (error) {
    elements.recent.innerHTML = `<p class="empty">${escapeHtml(error instanceof Error ? error.message : String(error))}</p>`;
  }
}

function renderRecent(items) {
  if (!items.length) {
    elements.recent.innerHTML = '<p class="empty">捕获岗位后会显示在这里。</p>';
    return;
  }
  elements.recent.innerHTML = items.map((item) => `
    <article class="recent-item">
      <div class="score">${item.composite_score}</div>
      <div><h3>${escapeHtml(item.job_title)}</h3><p>${escapeHtml(item.company)} · 匹配 ${item.match_score}</p></div>
      ${item.job_url ? `<button class="open-job" type="button" data-url="${escapeHtml(item.job_url)}" aria-label="打开 ${escapeHtml(item.job_title)}">↗</button>` : ""}
    </article>
  `).join("");
}

function openRecentJob(event) {
  const button = event.target.closest("[data-url]");
  if (button) void chrome.tabs.create({ url: button.dataset.url });
}

function readSettings() {
  return { userId: elements.userId.value.trim(), apiBase: elements.apiBase.value };
}

function showStatus(message, kind = "") {
  elements.status.textContent = message;
  elements.status.className = `status ${kind}`.trim();
}

function isUuid(value) {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[character]);
}
