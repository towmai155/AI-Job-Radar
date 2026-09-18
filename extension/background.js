const DEFAULT_API_BASE = "http://127.0.0.1:8000";

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "captureJob") {
    request(message.apiBase, "/api/v1/job-captures/capture", {
      method: "POST",
      body: JSON.stringify({ ...message.payload, user_id: message.userId }),
    }).then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "listCaptures") {
    const query = new URLSearchParams({ user_id: message.userId, limit: "5" });
    request(message.apiBase, `/api/v1/job-captures?${query}`)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  if (message?.type === "ocrJobField") {
    captureAndOcrField(message, sender)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: error.message }));
    return true;
  }
  return false;
});

async function captureAndOcrField(message, sender) {
  if (message.field !== "salary" && message.field !== "company") {
    throw new Error("不支持的 OCR 字段。");
  }
  const tab = sender.tab;
  if (!tab?.id || !tab.active || !Number.isInteger(tab.windowId)) {
    throw new Error("OCR 只能读取用户当前可见的岗位页面。");
  }
  const rect = validRect(message.rect);
  const screenshot = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
  const imageBase64 = await cropScreenshot(screenshot, rect);
  return request(message.apiBase, "/api/v1/job-captures/ocr-field", {
    method: "POST",
    body: JSON.stringify({ field: message.field, image_base64: imageBase64 }),
  });
}

function validRect(value) {
  const keys = ["left", "top", "width", "height", "viewportWidth", "viewportHeight"];
  if (!value || !keys.every((key) => Number.isFinite(value[key]))) {
    throw new Error("OCR 字段区域无效。");
  }
  const { left, top, width, height, viewportWidth, viewportHeight } = value;
  if (left < 0 || top < 0 || width < 20 || height < 12 || width > 900 || height > 240
    || viewportWidth < 200 || viewportHeight < 200 || left + width > viewportWidth || top + height > viewportHeight) {
    throw new Error("OCR 字段区域超出当前可见页面。");
  }
  return { left, top, width, height, viewportWidth, viewportHeight };
}

async function cropScreenshot(dataUrl, rect) {
  const source = await fetch(dataUrl);
  const bitmap = await createImageBitmap(await source.blob());
  try {
    const scaleX = bitmap.width / rect.viewportWidth;
    const scaleY = bitmap.height / rect.viewportHeight;
    const sourceX = Math.floor(rect.left * scaleX);
    const sourceY = Math.floor(rect.top * scaleY);
    const sourceWidth = Math.min(bitmap.width - sourceX, Math.ceil(rect.width * scaleX));
    const sourceHeight = Math.min(bitmap.height - sourceY, Math.ceil(rect.height * scaleY));
    if (sourceWidth < 20 || sourceHeight < 12) throw new Error("OCR 裁剪区域为空。");
    const canvas = new OffscreenCanvas(sourceWidth, sourceHeight);
    canvas.getContext("2d").drawImage(bitmap, sourceX, sourceY, sourceWidth, sourceHeight, 0, 0, sourceWidth, sourceHeight);
    return blobToDataUrl(await canvas.convertToBlob({ type: "image/png" }));
  } finally {
    bitmap.close();
  }
}

async function blobToDataUrl(blob) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = "";
  for (let index = 0; index < bytes.length; index += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000));
  }
  return `data:image/png;base64,${btoa(binary)}`;
}

async function request(apiBase, path, init = {}) {
  const base = String(apiBase || DEFAULT_API_BASE).replace(/\/$/, "");
  if (base !== "http://127.0.0.1:8000" && base !== "http://localhost:8000") {
    throw new Error("API 地址仅允许本机 127.0.0.1:8000 或 localhost:8000");
  }
  const response = await fetch(`${base}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers || {}) },
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof payload.detail === "string" ? payload.detail : `本地 API 返回 ${response.status}`);
  }
  return payload;
}
