(() => {
  if (globalThis.__AI_JOB_RADAR_CAPTURE_READY__) return;
  globalThis.__AI_JOB_RADAR_CAPTURE_READY__ = true;

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message?.type === "job-radar-enrich-ocr") {
      enrichOcrFallback(message.payload, message.apiBase)
        .then((payload) => sendResponse({ ok: true, payload }))
        .catch((error) => sendResponse({ ok: false, error: error instanceof Error ? error.message : String(error) }));
      return true;
    }
    if (message?.type !== "job-radar-extract") return false;
    try {
      sendResponse({ ok: true, payload: extractVisibleJob() });
    } catch (error) {
      sendResponse({ ok: false, error: error instanceof Error ? error.message : String(error) });
    }
    return false;
  });

  function extractVisibleJob() {
    const detailRoot = findDetailRoot();
    const detailText = normalize(detailRoot.innerText || "");
    let jobTitle = firstText([
      ".job-name .name",
      ".name h1",
      ".detail-title h1",
      ".post-title",
      ".job-detail-info .job-name",
      ".job-detail-header .job-name",
      ".job-primary .name",
      "[class*='job-detail'] h1",
      ".job-name",
      "h1",
    ], 500, detailRoot) || firstText([
      ".job-name .name", ".name h1", ".detail-title h1", ".post-title", ".job-title", "h1",
    ]) || titleFromDetailText(detailText);
    jobTitle = cleanTitle(jobTitle);
    const companySelectors = [
      ".company-info a",
      ".company-name a",
      "a[href*='/gongsi/']",
      ".sider-company .company-name",
      ".job-detail-company .company-name",
      ".company-info .company-name",
      "[class*='company'] [class*='name']",
      ".company-name",
    ];
    const company = firstText(companySelectors, 500, detailRoot) || "公司信息待确认";
    let description = firstText([
      ".job-detail .text",
      ".job-sec-text",
      ".job-detail-section .text",
      ".detail-content .text",
      ".job-desc",
      ".job-detail-text",
      ".job-main .detail-text",
      ".detail-desc",
      ".job-detail-body",
      "[class*='job-description']",
      "[class*='job-detail'] [class*='description']",
      ".job-detail",
      ".detail-box",
    ], 40_000, detailRoot) || descriptionFromDetailText(detailText);
    description = cleanJobDescription(description);
    if (!jobTitle || description.length < 20) {
      const missing = [
        !jobTitle && "岗位名称",
        description.length < 20 && "岗位描述",
      ].filter(Boolean).join("、");
      throw new Error(`页面信息不完整（缺少${missing}）。请先在右侧打开完整岗位详情后重试。`);
    }
    const pageUrl = location.href;
    return {
      source_site: detectSourceSite(location.hostname),
      company: companyFromVisibleText(company, detailText),
      job_title: jobTitle,
      salary: readableSalary(optionalText([".job-salary", ".job-detail-info .salary", ".job-primary .salary", ".salary"], detailRoot) || salaryFromDetailText(detailText) || salaryNearDetail(detailRoot)),
      location: optionalText([".location-address", ".job-detail-info .job-area", ".job-primary .job-area", ".job-location", ".job-area"], detailRoot) || cityFromDetailText(detailText),
      job_url: pageUrl,
      captured_page_url: pageUrl,
      job_description: description,
      raw_job_text: description,
      job_tags: allTexts([".job-keyword-list li", ".job-tags span", ".tag-container span"], 40, detailRoot),
      hr_name: optionalText([".boss-info-attr .name", ".boss-name", ".job-boss-info .name"], detailRoot),
      hr_status: detectHrStatus(detailRoot),
      job_unique_key: platformJobId(pageUrl),
      _ocr_regions: ocrRegions(detailRoot),
    };
  }

  async function enrichOcrFallback(payload, apiBase) {
    const enriched = { ...payload };
    const regions = enriched._ocr_regions || {};
    if (!readableSalary(enriched.salary) && regions.salary) {
      const value = await requestFieldOcr("salary", regions.salary, apiBase);
      if (value) enriched.salary = value;
    }
    if (!usefulCompany(enriched.company) && regions.company) {
      const value = await requestFieldOcr("company", regions.company, apiBase);
      if (value) enriched.company = value;
    }
    delete enriched._ocr_regions;
    return enriched;
  }

  async function requestFieldOcr(field, rect, apiBase) {
    try {
      const response = await chrome.runtime.sendMessage({ type: "ocrJobField", field, rect, apiBase });
      return response?.ok ? response.data.value : null;
    } catch (_error) {
      return null;
    }
  }

  function ocrRegions(root) {
    return {
      salary: ocrRegionFor([".job-salary", ".job-detail-info .salary", ".job-primary .salary", ".salary"], root),
      company: ocrRegionFor([".company-info", ".company-name", ".sider-company", ".job-detail-company", ".boss-info"], root),
    };
  }

  function ocrRegionFor(selectors, root) {
    for (const selector of selectors) {
      const element = [...root.querySelectorAll(selector)].find(isVisible);
      if (!element) continue;
      const rect = element.getBoundingClientRect();
      const left = Math.max(0, Math.floor(rect.left - 16));
      const top = Math.max(0, Math.floor(rect.top - 12));
      const right = Math.min(window.innerWidth, Math.ceil(rect.right + 16));
      const bottom = Math.min(window.innerHeight, Math.ceil(rect.bottom + 12));
      if (right - left >= 20 && bottom - top >= 12) {
        return {
          left,
          top,
          width: Math.min(900, right - left),
          height: Math.min(240, bottom - top),
          viewportWidth: window.innerWidth,
          viewportHeight: window.innerHeight,
        };
      }
    }
    return null;
  }

  function findDetailRoot() {
    const selectors = [".job-detail-box", ".job-detail-container", ".job-detail-wrap", ".job-detail", ".detail-box"];
    for (const selector of selectors) {
      for (const element of document.querySelectorAll(selector)) {
        if (isVisible(element) && element.getBoundingClientRect().width >= 280) return element;
      }
    }
    const detailCandidates = [...document.querySelectorAll("main, section, article, div[class]")]
      .filter((element) => {
        if (!isVisible(element)) return false;
        const rect = element.getBoundingClientRect();
        const text = element.innerText || "";
        return rect.left > window.innerWidth * 0.22
          && rect.width >= 320
          && rect.height >= 220
          && text.includes("职位描述");
      })
      .sort((left, right) => {
        const leftRect = left.getBoundingClientRect();
        const rightRect = right.getBoundingClientRect();
        return leftRect.width * leftRect.height - rightRect.width * rightRect.height;
      });
    if (detailCandidates.length) return detailCandidates[0];
    return document;
  }

  function titleFromDetailText(text) {
    const lines = text.split("\n").map(normalize).filter(Boolean);
    const marker = lines.findIndex((line) => line.includes("职位描述"));
    const candidates = lines.slice(0, marker < 0 ? 8 : marker).filter((line) => (
      line.length >= 2
      && line.length <= 100
      && !/^(收藏|职位描述|职位要求|任职要求|工作地址)$/.test(line)
      && !/^(\d+[\s-]*年|本科|大专|硕士|博士|深圳|上海|北京)$/.test(line)
    ));
    const raw = candidates[0] || "";
    return normalize(raw.replace(/\s*\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW](?:\s*[·/].*)?$/, ""));
  }

  function descriptionFromDetailText(text) {
    const marker = text.indexOf("职位描述");
    if (marker < 0) return "";
    const afterMarker = text.slice(marker + "职位描述".length);
    return afterMarker.slice(0, 40_000).trim();
  }

  function salaryFromDetailText(text) {
    return text.match(/\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW](?:\s*[·/]\s*月)?/)?.[0] || null;
  }

  function salaryNearDetail(root) {
    const rootRect = root.getBoundingClientRect();
    const candidates = [...document.querySelectorAll("span, strong, em, div")]
      .filter((element) => {
        if (!isVisible(element)) return false;
        const rect = element.getBoundingClientRect();
        return rect.left >= rootRect.left - 20
          && rect.left <= rootRect.right
          && rect.top >= rootRect.top - 180
          && rect.top <= rootRect.top + 180;
      })
      .map((element) => normalize(element.textContent || ""))
      .find((value) => /\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW]/.test(value));
    return candidates?.match(/\d+(?:\.\d+)?\s*[-~–至]\s*\d+(?:\.\d+)?\s*[kKwW](?:\s*[·/]\s*月)?/)?.[0] || null;
  }

  function cityFromDetailText(text) {
    const cities = ["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "南京", "苏州", "西安", "重庆", "天津", "厦门", "长沙", "郑州"];
    return cities.find((city) => text.includes(city)) || null;
  }

  function companyFromVisibleText(candidate, detailText) {
    const value = cleanCompany(candidate || "");
    if (value && value !== "公司" && !hasPrivateUseGlyph(value)) return value;
    const line = String(detailText || "").split("\n").map(cleanCompany).find((item) => {
      const parts = item.split("·").map(normalize);
      return parts.length >= 2 && parts[0].length >= 2 && parts[0].length <= 100 && parts[1].length > 0;
    });
    return line ? normalize(line.split("·")[0]) : "公司信息待确认";
  }

  function readableSalary(value) {
    const salary = normalize(value || "");
    return salary && !hasPrivateUseGlyph(salary) ? salary : null;
  }

  function hasPrivateUseGlyph(value) {
    return /[\uE000-\uF8FF]/.test(value);
  }

  function usefulCompany(value) {
    const text = normalize(value || "");
    return text.length >= 2
      && text !== "\u516c\u53f8"
      && !text.includes("\u5f85\u786e\u8ba4")
      && !hasPrivateUseGlyph(text);
  }

  function cleanTitle(value) {
    return cleanVisibleText(value).slice(0, 240);
  }

  function cleanCompany(value) {
    return cleanVisibleText(value).slice(0, 120);
  }

  function cleanJobDescription(value) {
    return cleanVisibleText(value)
      .replace(/\u5c97(?:boss|kanzhun)\u4f4d/gi, "\u5c97\u4f4d")
      .replace(/(?:BOSS\u76f4\u8058|kanzhun|\u6765\u81eaBOSS\u76f4\u8058)/gi, "")
      .trim()
      .slice(0, 40_000);
  }

  function cleanVisibleText(value) {
    return normalize(value)
      .replace(/[\u25A1\uE000-\uF8FF\u200B-\u200D\uFEFF]/g, "")
      .replace(/\.[\w-]+\s*\{[^}]{0,300}\}/g, "")
      .replace(/\s{2,}/g, " ")
      .trim();
  }

  function firstText(selectors, limit = 500, root = document) {
    for (const selector of selectors) {
      for (const element of root.querySelectorAll(selector)) {
        if (!isVisible(element)) continue;
        const value = normalize(element.innerText || element.textContent || "");
        if (value) return value.slice(0, limit);
      }
    }
    return "";
  }

  function optionalText(selectors, root = document) {
    return firstText(selectors, 500, root) || null;
  }

  function allTexts(selectors, limit, root = document) {
    const values = [];
    const seen = new Set();
    for (const selector of selectors) {
      for (const element of root.querySelectorAll(selector)) {
        if (!isVisible(element)) continue;
        const value = normalize(element.textContent || "");
        const key = value.toLocaleLowerCase();
        if (!value || value.length > 80 || seen.has(key)) continue;
        seen.add(key);
        values.push(value);
        if (values.length >= limit) return values;
      }
    }
    return values;
  }

  function detectHrStatus(root) {
    const direct = optionalText([".boss-active-time", ".boss-online-tag", ".active-time", "[class*='boss'] [class*='active']"], root);
    if (direct) return direct;
    const match = normalize(root.innerText || "").match(/刚刚活跃|当前在线|今日活跃|3日内活跃|本周活跃|两周内活跃|本月活跃|两月内活跃|2月内活跃|3月内活跃|半年前活跃|在线/);
    return match?.[0] || null;
  }

  function isVisible(element) {
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
  }

  function normalize(value) {
    return value.replace(/\u00a0/g, " ").replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
  }

  function detectSourceSite(hostname) {
    if (hostname.includes("zhipin.com")) return "boss";
    if (hostname.includes("liepin.com")) return "liepin";
    if (hostname.includes("lagou.com")) return "lagou";
    return "browser";
  }

  function platformJobId(url) {
    const parsed = new URL(url);
    const queryId = parsed.searchParams.get("jobId") || parsed.searchParams.get("job_id");
    if (queryId) return queryId;
    const detailMatch = parsed.pathname.match(/job_detail\/([^/?#.]+)/);
    return detailMatch?.[1] || `${parsed.hostname}${parsed.pathname}`;
  }

  globalThis.__AI_JOB_RADAR_CAPTURE_API__ = { extractVisibleJob, enrichOcrFallback };
})();
