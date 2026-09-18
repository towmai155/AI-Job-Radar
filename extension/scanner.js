(() => {
  if (globalThis.__AI_JOB_RADAR_SCANNER_READY__) return;
  globalThis.__AI_JOB_RADAR_SCANNER_READY__ = true;

  const MAX_SCAN_JOBS = 10;
  const MIN_DELAY_MS = 1500;
  const MAX_DELAY_MS = 3000;
  const MAX_CONSECUTIVE_FAILURES = 3;
  const LAST_STATE_KEY = "jobRadarLastScanState";
  let controlSignal = null;
  let running = false;
  let state = idleState();

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message?.type === "job-radar-scan-start") {
      if (running) {
        sendResponse({ ok: false, error: "当前页面正在扫描。" });
        return false;
      }
      void runScan(message).catch((error) => failScan(error));
      sendResponse({ ok: true, state });
      return false;
    }
    if (message?.type === "job-radar-scan-control") {
      if (message.action === "pause" || message.action === "stop") {
        controlSignal = message.action;
        void publish({ message: message.action === "pause" ? "正在暂停…" : "正在停止…" });
        sendResponse({ ok: true });
        return false;
      }
      if (message.action === "reset") {
        if (running) {
          sendResponse({ ok: false, error: "请先暂停或停止当前扫描。" });
          return false;
        }
        void resetProgress(message.userId, message.pageUrl).then(() => sendResponse({ ok: true }));
        return true;
      }
    }
    if (message?.type === "job-radar-scan-status") {
      sendResponse({ ok: true, state });
      return false;
    }
    return false;
  });

  async function runScan(message) {
    const captureApi = globalThis.__AI_JOB_RADAR_CAPTURE_API__;
    if (!captureApi?.extractVisibleJob) throw new Error("岗位读取模块尚未加载，请刷新页面后重试。");
    if (!isUuid(message.userId)) throw new Error("用户 ID 无效，请先检查插件设置。");

    running = true;
    controlSignal = null;
    const pageUrl = canonicalSearchUrl(message.pageUrl || location.href);
    const progressKey = makeProgressKey(message.userId, pageUrl);
    const saved = (await chrome.storage.local.get(progressKey))[progressKey] || {};
    const seenKeys = new Set(Array.isArray(saved.seenKeys) ? saved.seenKeys : []);
    const sessionId = saved.sessionId || crypto.randomUUID();
    let processedCount = Number.isInteger(saved.processedCount) ? saved.processedCount : 0;
    let failedCount = Number.isInteger(saved.failedCount) ? saved.failedCount : 0;
    let consecutiveFailures = 0;
    let noGrowthRounds = 0;

    state = {
      status: "running",
      userId: message.userId,
      pageUrl,
      sessionId,
      processedCount,
      failedCount,
      maxJobs: MAX_SCAN_JOBS,
      totalCards: getJobCards().length,
      consecutiveFailures: 0,
      currentJob: null,
      lastScore: null,
      message: processedCount ? `从第 ${processedCount + 1} 个岗位继续扫描` : "开始扫描当前结果页",
      updatedAt: new Date().toISOString(),
    };
    await publish();

    while (processedCount < MAX_SCAN_JOBS) {
      if (controlSignal) {
        const terminalStatus = controlSignal === "pause" ? "paused" : "stopped";
        await finish(
          terminalStatus,
          terminalStatus === "paused" ? "扫描已暂停，可继续。" : "扫描已停止，进度已保留。",
          progressKey,
          seenKeys,
          processedCount,
          failedCount,
        );
        return;
      }

      const restriction = pageRestriction();
      if (restriction) {
        await finish(
          "paused",
          `${restriction}，扫描已自动暂停，不会尝试绕过。`,
          progressKey,
          seenKeys,
          processedCount,
          failedCount,
        );
        return;
      }

      const cards = getJobCards();
      state.totalCards = Math.max(state.totalCards, cards.length);
      const candidate = cards
        .map((card, index) => cardInfo(card, index))
        .find((item) => item.key && !seenKeys.has(item.key));

      if (!candidate) {
        const beforeKeys = new Set(cards.map((card, index) => cardInfo(card, index).key));
        const moved = scrollForMore();
        if (!moved) {
          await finish("completed", "当前结果页没有更多可扫描岗位。", progressKey, seenKeys, processedCount, failedCount);
          return;
        }
        state.message = "正在滚动列表加载更多岗位…";
        await publish();
        await interruptibleDelay(randomDelay());
        const afterCards = getJobCards();
        const hasNewCard = afterCards.some((card, index) => !beforeKeys.has(cardInfo(card, index).key));
        noGrowthRounds = hasNewCard ? 0 : noGrowthRounds + 1;
        if (noGrowthRounds >= 2) {
          await finish("completed", "已到达当前结果页末尾。", progressKey, seenKeys, processedCount, failedCount);
          return;
        }
        continue;
      }

      state.currentJob = candidate.title || `第 ${processedCount + 1} 个岗位`;
      state.message = `正在打开：${state.currentJob}`;
      await publish();
      let succeeded = false;
      try {
        const previousFingerprint = detailFingerprint();
        candidate.element.scrollIntoView({ behavior: "smooth", block: "nearest" });
        await delay(250);
        clickCard(candidate.element);
        await waitForJobDetail(candidate.title, previousFingerprint);
        const payload = await captureApi.enrichOcrFallback(captureApi.extractVisibleJob(), message.apiBase);
        if (candidate.url) payload.job_url = candidate.url;
        if (!payload.salary && isReadableSalary(candidate.salary)) payload.salary = candidate.salary;
        if (!isUsefulCompany(payload.company) && isUsefulCompany(candidate.company)) {
          payload.company = candidate.company;
        }
        payload.job_unique_key = candidate.key;
        payload.card_index = candidate.index;
        payload.scan_session_id = sessionId;
        payload.captured_page_url = pageUrl;

        const response = await chrome.runtime.sendMessage({
          type: "captureJob",
          apiBase: message.apiBase,
          userId: message.userId,
          payload,
        });
        if (!response?.ok) throw new Error(response?.error || "岗位评分失败。");
        processedCount += 1;
        consecutiveFailures = 0;
        state.processedCount = processedCount;
        state.consecutiveFailures = 0;
        state.lastScore = response.data.capture.composite_score;
        state.message = `已保存：${response.data.capture.job_title} · ${state.lastScore} 分`;
        succeeded = true;
      } catch (error) {
        failedCount += 1;
        consecutiveFailures += 1;
        state.failedCount = failedCount;
        state.consecutiveFailures = consecutiveFailures;
        state.message = `读取失败（连续 ${consecutiveFailures}/${MAX_CONSECUTIVE_FAILURES}）：${errorMessage(error)}`;
      } finally {
        seenKeys.add(candidate.key);
        await saveProgress(progressKey, pageUrl, message.userId, sessionId, seenKeys, processedCount, failedCount, "running");
        await publish();
      }

      if (!succeeded && consecutiveFailures >= MAX_CONSECUTIVE_FAILURES) {
        await finish("paused", "连续失败 3 次，已自动暂停。请检查页面是否出现验证或结构变化。", progressKey, seenKeys, processedCount, failedCount);
        return;
      }
      await interruptibleDelay(randomDelay());
    }

    await finish("completed", `本轮已完成 ${MAX_SCAN_JOBS} 个岗位。`, progressKey, seenKeys, processedCount, failedCount);
  }

  async function finish(status, message, progressKey, seenKeys, processedCount, failedCount) {
    state.status = status;
    state.message = message;
    running = false;
    controlSignal = null;
    if (progressKey) {
      await saveProgress(
        progressKey,
        state.pageUrl,
        state.userId,
        state.sessionId,
        seenKeys,
        processedCount,
        failedCount,
        status,
      );
    }
    await publish();
  }

  async function failScan(error) {
    running = false;
    state.status = "failed";
    state.message = errorMessage(error);
    state.updatedAt = new Date().toISOString();
    await publish();
  }

  function getJobCards() {
    const selectors = [
      ".job-list-box .job-card-wrapper",
      ".job-list-container .job-card-wrapper",
      ".search-job-result .job-card-wrapper",
      ".job-card-wrapper",
      ".job-card-box",
      "li[class*='job-card']",
    ];
    const unique = new Set();
    const cards = [];
    for (const selector of selectors) {
      for (const card of document.querySelectorAll(selector)) {
        if (unique.has(card) || !isRendered(card)) continue;
        const rect = card.getBoundingClientRect();
        if (rect.width < 180 || rect.height < 45) continue;
        unique.add(card);
        cards.push(card);
      }
      if (cards.length) break;
    }
    if (!cards.length) {
      const candidates = [...document.querySelectorAll("article, li, div[class]")]
        .filter((element) => {
          if (!isRendered(element)) return false;
          const rect = element.getBoundingClientRect();
          const text = normalize(element.innerText || "");
          return rect.left < window.innerWidth * 0.38
            && rect.top > 65
            && rect.width >= 180
            && rect.width <= window.innerWidth * 0.42
            && rect.height >= 60
            && rect.height <= 260
            && /\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW]|面议/.test(text);
        })
        .sort((left, right) => nodeDepth(left) - nodeDepth(right));
      for (const candidate of candidates) {
        if (cards.some((card) => card.contains(candidate) || candidate.contains(card))) continue;
        cards.push(candidate);
      }
    }
    return cards.sort((left, right) => left.getBoundingClientRect().top - right.getBoundingClientRect().top);
  }

  function cardInfo(element, index) {
    const link = element.querySelector(".job-name a, .job-title a, .name a, a[href*='job_detail']");
    const titleElement = element.querySelector(".job-name .name, .job-title .name, .job-name, .job-title, .name, [class*='title']");
    const title = normalize(titleElement?.textContent || link?.textContent || "").slice(0, 240);
    const company = cardCompany(element);
    const salary = normalize(element.querySelector(".salary, .job-salary, [class*='salary']")?.textContent || "")
      || salaryFromCardText(element.innerText || "");
    const area = normalize(element.querySelector(".job-area, .location, [class*='area']")?.textContent || "").slice(0, 120);
    const rawUrl = link?.href || element.dataset.href || "";
    const url = rawUrl ? new URL(rawUrl, location.href).href : null;
    const platformId = element.dataset.jobid || element.dataset.jobId || jobIdFromUrl(url || "");
    return {
      element,
      index,
      title,
      company,
      salary,
      url,
      key: platformId || url || `${title}|${company}|${salary}|${area}`,
    };
  }

  function clickCard(card) {
    const target = card.querySelector(".job-name, .job-title, .name")
      || card.querySelector("a[href*='job_detail']")
      || card;
    target.click();
  }

  async function waitForJobDetail(expectedTitle, previousFingerprint) {
    const startedAt = Date.now();
    while (Date.now() - startedAt < 6000) {
      await delay(200);
      try {
        const current = globalThis.__AI_JOB_RADAR_CAPTURE_API__.extractVisibleJob();
        if (titlesOverlap(expectedTitle, current.job_title)) return;
        if (detailFingerprint() !== previousFingerprint && current.job_title) return;
      } catch (_error) {
        // The detail panel is often incomplete for a few render frames.
      }
    }
    throw new Error("岗位详情切换超时");
  }

  function detailFingerprint() {
    const selectors = [".job-detail-box", ".job-detail-container", ".job-detail", ".detail-box"];
    for (const selector of selectors) {
      const element = [...document.querySelectorAll(selector)].find(isRendered);
      if (element) return normalize(element.innerText || "").slice(0, 800);
    }
    return "";
  }

  function scrollForMore() {
    const selectors = [".job-list-box", ".job-list-container", ".search-job-result", ".job-list"];
    for (const selector of selectors) {
      const element = [...document.querySelectorAll(selector)].find(
        (item) => isRendered(item) && item.scrollHeight > item.clientHeight + 20,
      );
      if (!element) continue;
      const before = element.scrollTop;
      element.scrollBy({ top: Math.max(320, element.clientHeight * 0.8), behavior: "smooth" });
      return element.scrollTop !== before || element.scrollTop + element.clientHeight < element.scrollHeight;
    }
    const genericContainer = [...document.querySelectorAll("div")].find((element) => {
      if (!isRendered(element)) return false;
      const rect = element.getBoundingClientRect();
      return rect.left < window.innerWidth * 0.42
        && rect.width >= 180
        && element.scrollHeight > element.clientHeight + 60;
    });
    if (genericContainer) {
      const before = genericContainer.scrollTop;
      genericContainer.scrollBy({ top: Math.max(320, genericContainer.clientHeight * 0.8), behavior: "smooth" });
      return before !== genericContainer.scrollTop
        || genericContainer.scrollTop + genericContainer.clientHeight < genericContainer.scrollHeight;
    }
    const before = window.scrollY;
    window.scrollBy({ top: Math.max(400, window.innerHeight * 0.75), behavior: "smooth" });
    return window.scrollY !== before || window.scrollY + window.innerHeight < document.documentElement.scrollHeight;
  }

  function pageRestriction() {
    const selectors = [
      ".geetest_panel",
      ".captcha-container",
      "iframe[src*='captcha']",
      "[class*='security-verify']",
      ".login-dialog",
    ];
    if (selectors.some((selector) => [...document.querySelectorAll(selector)].some(isRendered))) {
      return "页面出现登录或安全验证";
    }
    const pageText = normalize(document.body.innerText || "");
    if (/请完成安全验证|访问过于频繁|异常访问|操作过于频繁/.test(pageText)) {
      return "页面触发访问限制";
    }
    return null;
  }

  async function resetProgress(userId, pageUrl) {
    const normalizedUrl = canonicalSearchUrl(pageUrl || state.pageUrl || location.href);
    await chrome.storage.local.remove(makeProgressKey(userId, normalizedUrl));
    state = idleState();
    state.userId = userId;
    state.pageUrl = normalizedUrl;
    state.message = "扫描进度已重置。";
    await publish();
  }

  async function saveProgress(progressKey, pageUrl, userId, sessionId, seenKeys, processedCount, failedCount, status) {
    await chrome.storage.local.set({
      [progressKey]: {
        pageUrl,
        userId,
        sessionId,
        seenKeys: [...seenKeys],
        processedCount,
        failedCount,
        status,
        updatedAt: new Date().toISOString(),
      },
    });
  }

  async function publish(patch = {}) {
    state = { ...state, ...patch, updatedAt: new Date().toISOString() };
    await chrome.storage.local.set({ [LAST_STATE_KEY]: state });
  }

  async function interruptibleDelay(milliseconds) {
    const step = 100;
    for (let elapsed = 0; elapsed < milliseconds; elapsed += step) {
      if (controlSignal) return;
      await delay(Math.min(step, milliseconds - elapsed));
    }
  }

  function randomDelay() {
    return Math.round(MIN_DELAY_MS + Math.random() * (MAX_DELAY_MS - MIN_DELAY_MS));
  }

  function canonicalSearchUrl(value) {
    const url = new URL(value, location.href);
    for (const key of ["jobId", "job_id", "securityId", "lid"]) url.searchParams.delete(key);
    url.hash = "";
    return url.href;
  }

  function makeProgressKey(userId, pageUrl) {
    return `jobRadarScan:${userId}:${pageUrl}`;
  }

  function jobIdFromUrl(value) {
    if (!value) return "";
    const url = new URL(value, location.href);
    return url.searchParams.get("jobId") || url.searchParams.get("job_id") || url.pathname.match(/job_detail\/([^/?#.]+)/)?.[1] || "";
  }

  function cardCompany(element) {
    const namedCompany = normalize(
      element.querySelector(".company-name, .company-info, [class*='company']")?.textContent || "",
    ).slice(0, 240);
    if (isUsefulCompany(namedCompany)) return namedCompany;
    const lines = String(element.innerText || "").split("\n").map(normalize).filter(Boolean);
    const candidate = lines.slice(1).find((line) => (
      line.length >= 3
      && line.length <= 80
      && !/\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW]|经验|本科|大专|硕士|博士|应届|天\/周|周\//.test(line)
    ));
    return isUsefulCompany(candidate) ? candidate : null;
  }

  function salaryFromCardText(value) {
    return normalize(value).match(/\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW](?:\s*[·/]\s*月)?/)?.[0] || null;
  }

  function isUsefulCompany(value) {
    const text = normalize(value || "");
    return Boolean(text && text !== "公司信息待确认" && text.length >= 3 && text.length <= 120);
  }

  function isReadableSalary(value) {
    return Boolean(value) && !/[\uE000-\uF8FF]/.test(String(value));
  }

  function titlesOverlap(left, right) {
    const first = normalize(left).toLocaleLowerCase();
    const second = normalize(right).toLocaleLowerCase();
    return Boolean(first && second && (first.includes(second) || second.includes(first)));
  }

  function isRendered(element) {
    const rect = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return rect.width > 0 && rect.height > 0 && style.display !== "none" && style.visibility !== "hidden";
  }

  function nodeDepth(element) {
    let depth = 0;
    let current = element;
    while (current.parentElement) {
      depth += 1;
      current = current.parentElement;
    }
    return depth;
  }

  function normalize(value) {
    return String(value).replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  }

  function errorMessage(error) {
    return error instanceof Error ? error.message : String(error);
  }

  function delay(milliseconds) {
    return new Promise((resolve) => setTimeout(resolve, milliseconds));
  }

  function isUuid(value) {
    return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
  }

  function idleState() {
    return {
      status: "idle",
      userId: null,
      pageUrl: null,
      sessionId: null,
      processedCount: 0,
      failedCount: 0,
      maxJobs: MAX_SCAN_JOBS,
      totalCards: 0,
      consecutiveFailures: 0,
      currentJob: null,
      lastScore: null,
      message: "尚未开始扫描。",
      updatedAt: new Date().toISOString(),
    };
  }
})();
