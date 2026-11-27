import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

export const DEFAULT_CHROME_PATH =
  process.env.CHROME_PATH || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

export const VIEWPORT_DESKTOP = { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false };
export const VIEWPORT_MOBILE = { width: 375, height: 812, deviceScaleFactor: 2, mobile: true };

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".txt": "text/plain; charset=utf-8",
  ".map": "application/json; charset=utf-8",
};

const STATIC_ASSET_EXTS = new Set([
  ".js",
  ".mjs",
  ".css",
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".svg",
  ".woff",
  ".woff2",
  ".ico",
  ".json",
  ".map",
]);

/** Chuẩn hóa văn bản tiếng Việt (bỏ dấu, đ->d, gom khoảng trắng, lowercase). */
export function normText(input) {
  return String(input ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

export function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Kiểm tra xem tiến trình có thể kết nối TCP loopback 127.0.0.1 hay bị sandbox chặn (EACCES). */
export async function canConnectLoopback() {
  const server = http.createServer((_req, res) => {
    res.writeHead(200, { "content-type": "text/plain" });
    res.end("ok");
  });

  try {
    await new Promise((resolve, reject) => {
      server.once("error", reject);
      server.listen(0, "127.0.0.1", resolve);
    });
    const addr = server.address();
    const port = typeof addr === "object" && addr ? addr.port : 0;
    if (!port) return false;

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 750);
    try {
      const res = await fetch(`http://127.0.0.1:${port}/`, { signal: controller.signal });
      return res.ok;
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  } catch {
    return false;
  } finally {
    await new Promise((resolve) => server.close(() => resolve()));
  }
}

/** Chuyển đổi chuỗi màu CSS `rgb(...)` / `rgba(...)` thành tổng R+G+B để đo độ sáng tương đối. */
export function parseCssRgbSum(colorStr) {
  const m = String(colorStr ?? "").match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (!m) return null;
  return Number(m[1]) + Number(m[2]) + Number(m[3]);
}

function serializeMatcher(matcher) {
  if (matcher == null) return null;
  if (matcher instanceof RegExp) {
    return { kind: "regex", source: matcher.source, flags: matcher.flags };
  }
  return { kind: "text", value: normText(matcher) };
}

/** Tạo bộ trợ giúp DOM opaque-box chạy trong ngữ cảnh trang trình duyệt. */
const BROWSER_HELPER_SOURCE = `
(() => {
  if (window.__ceTestHelpers) return;

  function normText(s) {
    return String(s ?? "")
      .normalize("NFD")
      .replace(/[\\u0300-\\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "D")
      .replace(/\\s+/g, " ")
      .trim()
      .toLowerCase();
  }

  function matchPattern(rawText, matcher) {
    if (!matcher) return true;
    if (matcher.kind === "regex") {
      const re = new RegExp(matcher.source, matcher.flags);
      return re.test(String(rawText ?? "")) || re.test(normText(rawText));
    }
    return normText(rawText).includes(matcher.value);
  }

  function isElementVisible(el) {
    if (!el || !el.isConnected) return false;
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || parseFloat(style.opacity) === 0) {
      return false;
    }
    if (el.closest("[hidden], [aria-hidden='true']")) return false;
    const rects = el.getClientRects();
    if (!rects || rects.length === 0) return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function getAccessibleName(el) {
    if (!el) return "";
    const ariaLabel = el.getAttribute("aria-label");
    if (ariaLabel && ariaLabel.trim()) return ariaLabel.trim();

    const labelledBy = el.getAttribute("aria-labelledby");
    if (labelledBy) {
      const parts = labelledBy
        .split(/\\s+/)
        .map((id) => document.getElementById(id)?.textContent?.trim() || "")
        .filter(Boolean);
      if (parts.length > 0) return parts.join(" ");
    }

    if (el.id) {
      const lbl = document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      if (lbl && lbl.textContent?.trim()) return lbl.textContent.trim();
    }

    const parentLabel = el.closest("label");
    if (parentLabel) {
      const clone = parentLabel.cloneNode(true);
      clone.querySelectorAll("input, select, textarea").forEach((n) => n.remove());
      const txt = clone.textContent?.trim();
      if (txt) return txt;
    }

    const alt = el.getAttribute("alt");
    if (alt && alt.trim()) return alt.trim();
    const placeholder = el.getAttribute("placeholder");
    if (placeholder && placeholder.trim()) return placeholder.trim();
    const title = el.getAttribute("title");
    if (title && title.trim()) return title.trim();

    return (el.innerText || el.textContent || "").trim();
  }

  const ROLE_SELECTORS = {
    button: 'button, [role="button"], input[type="button"], input[type="submit"], input[type="reset"]',
    link: 'a[href], [role="link"]',
    textbox: 'input:not([type]), input[type="text"], input[type="email"], input[type="password"], input[type="search"], input[type="tel"], input[type="url"], input[type="number"], textarea, [role="textbox"]',
    checkbox: 'input[type="checkbox"], [role="checkbox"]',
    heading: 'h1, h2, h3, h4, h5, h6, [role="heading"]',
    navigation: 'nav, [role="navigation"]',
    tab: '[role="tab"]',
    tablist: '[role="tablist"]',
    alert: '[role="alert"], [aria-live="assertive"]',
    status: '[role="status"], [aria-live="polite"]',
    dialog: 'dialog[open], [role="dialog"], [role="alertdialog"]',
    main: 'main, [role="main"]',
    banner: 'header, [role="banner"]',
    contentinfo: 'footer, [role="contentinfo"]',
    switch: '[role="switch"], input[type="checkbox"][role="switch"]',
  };

  function resolveElements(desc) {
    const scopeRoot = desc.within ? document.querySelector(desc.within) : document;
    if (!scopeRoot) return [];
    const includeHidden = Boolean(desc.includeHidden);

    let candidates = [];
    if (desc.kind === "role") {
      const baseSel = ROLE_SELECTORS[desc.role] || '[role="' + desc.role + '"]';
      const sel = desc.role ? baseSel + ', [role="' + desc.role + '"]' : "*";
      candidates = Array.from(scopeRoot.querySelectorAll(sel));
      candidates = candidates.filter((el) => {
        if (!includeHidden && !isElementVisible(el)) return false;
        if (!desc.matcher) return true;
        return matchPattern(getAccessibleName(el), desc.matcher);
      });
    } else if (desc.kind === "linkHref") {
      candidates = Array.from(scopeRoot.querySelectorAll("a[href]")).filter((el) => {
        if (!includeHidden && !isElementVisible(el)) return false;
        let pathAndMore = "";
        try {
          const u = new URL(el.href, location.origin);
          pathAndMore = u.pathname + u.search + u.hash;
        } catch {
          pathAndMore = el.getAttribute("href") || "";
        }
        const rawHref = el.getAttribute("href") || "";
        const hrefOk = !desc.hrefMatcher || matchPattern(pathAndMore, desc.hrefMatcher) || matchPattern(rawHref, desc.hrefMatcher);
        const nameOk = !desc.nameMatcher || matchPattern(getAccessibleName(el), desc.nameMatcher);
        return hrefOk && nameOk;
      });
    } else if (desc.kind === "input") {
      candidates = Array.from(scopeRoot.querySelectorAll("input, textarea, select")).filter((el) => {
        if (!includeHidden && !isElementVisible(el)) return false;
        if (desc.type && (el.getAttribute("type") || "text").toLowerCase() !== desc.type.toLowerCase()) {
          return false;
        }
        if (desc.tagName && el.tagName.toLowerCase() !== desc.tagName.toLowerCase()) {
          return false;
        }
        if (desc.nameAttr && el.getAttribute("name") !== desc.nameAttr) {
          return false;
        }
        if (desc.labelMatcher && !matchPattern(getAccessibleName(el), desc.labelMatcher)) {
          return false;
        }
        if (desc.placeholderMatcher && !matchPattern(el.getAttribute("placeholder") || "", desc.placeholderMatcher)) {
          return false;
        }
        return true;
      });
    } else if (desc.kind === "css") {
      candidates = Array.from(scopeRoot.querySelectorAll(desc.selector)).filter((el) => {
        if (!includeHidden && !isElementVisible(el)) return false;
        if (desc.matcher && !matchPattern(el.innerText || el.textContent || getAccessibleName(el), desc.matcher)) {
          return false;
        }
        return true;
      });
    }
    if (typeof desc.explicitIndex === "number") {
      return candidates[desc.explicitIndex] ? [candidates[desc.explicitIndex]] : [];
    }
    return candidates;
  }

  function resolveOne(desc) {
    const list = resolveElements(desc);
    if (typeof desc.explicitIndex === "number") {
      return list[0] || null;
    }
    const idx = desc.index ?? 0;
    return list[idx] || null;
  }

  function setNativeValueAndDispatch(el, value) {
    el.focus();
    const proto =
      el.tagName === "TEXTAREA"
        ? HTMLTextAreaElement.prototype
        : el.tagName === "SELECT"
        ? HTMLSelectElement.prototype
        : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, value);
    else el.value = value;

    if (el._valueTracker && typeof el._valueTracker.setValue === "function") {
      el._valueTracker.setValue("__ce_reset_" + Math.random());
    }
    el.dispatchEvent(new Event("input", { bubbles: true, cancelable: true }));
    el.dispatchEvent(new Event("change", { bubbles: true, cancelable: true }));
  }

  function describeElement(el) {
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    return {
      tag: el.tagName.toLowerCase(),
      type: el.getAttribute("type") || null,
      role: el.getAttribute("role") || null,
      name: getAccessibleName(el),
      text: (el.innerText || el.textContent || "").trim(),
      value: "value" in el ? String(el.value ?? "") : null,
      href: el.getAttribute("href") || null,
      ariaCurrent: el.getAttribute("aria-current") || null,
      ariaExpanded: el.getAttribute("aria-expanded") || null,
      ariaSelected: el.getAttribute("aria-selected") || null,
      ariaInvalid: el.getAttribute("aria-invalid") || null,
      checked: "checked" in el ? Boolean(el.checked) : null,
      disabled: Boolean(el.disabled || el.getAttribute("aria-disabled") === "true"),
      rect: {
        left: rect.left,
        top: rect.top,
        right: rect.right,
        bottom: rect.bottom,
        width: rect.width,
        height: rect.height,
      },
    };
  }

  function inspectOcclusion(el) {
    el.scrollIntoView({ block: "center", inline: "nearest" });
    const rect = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    const visible =
      rect.width > 0 &&
      rect.height > 0 &&
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      parseFloat(style.opacity) > 0;
    const inViewport =
      rect.left >= -0.5 &&
      rect.right <= window.innerWidth + 0.5 &&
      rect.top >= -0.5 &&
      rect.bottom <= window.innerHeight + 0.5;
    const cx = Math.min(window.innerWidth - 1, Math.max(1, rect.left + rect.width / 2));
    const cy = Math.min(window.innerHeight - 1, Math.max(1, rect.top + rect.height / 2));
    const hit = document.elementFromPoint(cx, cy);
    const unoccluded = Boolean(hit && (hit === el || el.contains(hit)));
    return {
      visible,
      inViewport,
      unoccluded,
      cx,
      cy,
      rect: {
        left: rect.left,
        top: rect.top,
        right: rect.right,
        bottom: rect.bottom,
        width: rect.width,
        height: rect.height,
      },
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      hitDesc: hit ? (hit.tagName.toLowerCase() + (hit.className ? "." + String(hit.className).trim().replace(/\\s+/g, ".") : "")) : null,
      elDesc: el.tagName.toLowerCase() + (el.className ? "." + String(el.className).trim().replace(/\\s+/g, ".") : ""),
    };
  }

  window.__ceTestHelpers = {
    normText,
    isElementVisible,
    getAccessibleName,
    resolveElements,
    resolveOne,
    describeElement,
    setNativeValueAndDispatch,
    inspectOcclusion,
  };
})();
`;

function createDistResponder(distDir, virtualFiles) {
  const resolvedDist = distDir ? path.resolve(distDir) : null;

  return function resolveVirtualOrDist(urlStr, method = "GET", headers = {}) {
    const u = new URL(urlStr);
    const pathname = decodeURIComponent(u.pathname || "/");

    if (pathname.startsWith("/api/")) {
      return null; // Không bao giờ tự nuốt /api/*
    }

    if (virtualFiles && virtualFiles.has(pathname)) {
      const entry = virtualFiles.get(pathname);
      return {
        responseCode: entry.status ?? 200,
        headers: {
          "content-type": entry.contentType ?? "text/html; charset=utf-8",
          "cache-control": "no-store",
        },
        body: Buffer.isBuffer(entry.body) ? entry.body : Buffer.from(String(entry.body), "utf8"),
      };
    }

    if (resolvedDist) {
      const rel = pathname.replace(/^\/+/, "");
      const candidate = rel ? path.resolve(resolvedDist, rel) : path.join(resolvedDist, "index.html");
      const safeInside =
        candidate === resolvedDist || candidate.startsWith(resolvedDist + path.sep);

      if (safeInside && fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
        const ext = path.extname(candidate).toLowerCase();
        return {
          responseCode: 200,
          headers: {
            "content-type": MIME_TYPES[ext] || "application/octet-stream",
            "cache-control": "no-store",
          },
          body: fs.readFileSync(candidate),
        };
      }

      // Khớp Vite htmlFallbackMiddleware (appType: "spa"), nhưng KHÔNG fallback HTML cho file static asset bị thiếu
      const upperMethod = String(method || "GET").toUpperCase();
      const accept = String(headers.accept ?? headers.Accept ?? "");
      const acceptsHtml = !accept || accept.includes("text/html") || accept.includes("*/*");
      const reqExt = path.extname(pathname).toLowerCase();
      const isStaticAssetRequest = STATIC_ASSET_EXTS.has(reqExt);
      if (
        !isStaticAssetRequest &&
        (upperMethod === "GET" || upperMethod === "HEAD") &&
        pathname !== "/favicon.ico" &&
        acceptsHtml
      ) {
        const indexFile = path.join(resolvedDist, "index.html");
        if (fs.existsSync(indexFile)) {
          return {
            responseCode: 200,
            headers: {
              "content-type": "text/html; charset=utf-8",
              "cache-control": "no-store",
            },
            body: fs.readFileSync(indexFile),
          };
        }
      }
    } else if (virtualFiles && virtualFiles.has("/index.html")) {
      const upperMethod = String(method || "GET").toUpperCase();
      const reqExt = path.extname(pathname).toLowerCase();
      const isStaticAssetRequest = STATIC_ASSET_EXTS.has(reqExt);
      if (!isStaticAssetRequest && (upperMethod === "GET" || upperMethod === "HEAD") && pathname !== "/favicon.ico") {
        const entry = virtualFiles.get("/index.html");
        return {
          responseCode: 200,
          headers: {
            "content-type": entry.contentType ?? "text/html; charset=utf-8",
            "cache-control": "no-store",
          },
          body: Buffer.isBuffer(entry.body) ? entry.body : Buffer.from(String(entry.body), "utf8"),
        };
      }
    }

    return {
      responseCode: 404,
      headers: { "content-type": "text/plain; charset=utf-8" },
      body: Buffer.from("Not Found", "utf8"),
    };
  };
}

class CdpConnection {
  constructor({ proc, pipeOut, pipeIn, ws, userDataDir }) {
    this.proc = proc;
    this.pipeOut = pipeOut;
    this.pipeIn = pipeIn;
    this.ws = ws;
    this.userDataDir = userDataDir;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.closed = false;
    this._transportFailed = false;
    this._buffer = Buffer.alloc(0);

    if (this.pipeIn) {
      this.pipeIn.on("data", (chunk) => this._onPipeData(chunk));
      this.pipeIn.on("error", () => {});
    }
    if (this.pipeOut) {
      this.pipeOut.on("error", () => {});
    }
    if (this.ws) {
      this.ws.addEventListener("message", (evt) => {
        this._handleRawMessage(String(evt.data));
      });
      this.ws.addEventListener("close", (evt) => {
        this._transportFailed = true;
        this._rejectAllPending(new Error(`CDP WebSocket closed (code=${evt?.code ?? "?"})`));
      });
      this.ws.addEventListener("error", () => {
        this._transportFailed = true;
        this._rejectAllPending(new Error("CDP WebSocket error"));
      });
    }
  }

  _rejectAllPending(err) {
    for (const [, entry] of this.pending) {
      clearTimeout(entry.timer);
      entry.reject(err);
    }
    this.pending.clear();
  }

  _onPipeData(chunk) {
    this._buffer = Buffer.concat([this._buffer, chunk]);
    while (true) {
      const nulIdx = this._buffer.indexOf(0);
      if (nulIdx === -1) break;
      const msgBytes = this._buffer.subarray(0, nulIdx);
      this._buffer = this._buffer.subarray(nulIdx + 1);
      if (msgBytes.length > 0) {
        this._handleRawMessage(msgBytes.toString("utf8"));
      }
    }
  }

  _handleRawMessage(raw) {
    let msg;
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }

    if (typeof msg.id === "number") {
      const entry = this.pending.get(msg.id);
      if (!entry) return;
      this.pending.delete(msg.id);
      clearTimeout(entry.timer);
      if (msg.error) {
        entry.reject(new Error(`CDP ${entry.method} error: ${msg.error.message} (${msg.error.code})`));
      } else {
        entry.resolve(msg.result ?? {});
      }
      return;
    }

    if (msg.method) {
      const set = this.listeners.get(msg.method);
      if (set) {
        for (const fn of Array.from(set)) {
          try {
            fn(msg.params ?? {}, msg.sessionId ?? null);
          } catch {
            // Không để lỗi trong listener làm gãy vòng nhận CDP
          }
        }
      }
    }
  }

  on(method, fn) {
    if (!this.listeners.has(method)) {
      this.listeners.set(method, new Set());
    }
    this.listeners.get(method).add(fn);
    return () => this.listeners.get(method)?.delete(fn);
  }

  once(method, predicate = null, timeoutMs = 10000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        off();
        reject(new Error(`Timeout waiting for CDP event ${method} (${timeoutMs}ms)`));
      }, timeoutMs);

      const off = this.on(method, (params, sessionId) => {
        if (!predicate || predicate(params, sessionId)) {
          clearTimeout(timer);
          off();
          resolve({ params, sessionId });
        }
      });
    });
  }

  send(method, params = {}, sessionId = undefined, timeoutMs = 15000) {
    if (this.closed || this._transportFailed) {
      return Promise.reject(new Error(`CDP connection closed before ${method}`));
    }
    if (this.ws && this.ws.readyState !== 1) {
      return Promise.reject(new Error(`CDP WebSocket not open (state=${this.ws.readyState}) before ${method}`));
    }
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) {
      payload.sessionId = sessionId;
    }

    const encoded = JSON.stringify(payload);
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`CDP timeout calling ${method} (${timeoutMs}ms)`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer, method });

      try {
        if (this.pipeOut) {
          this.pipeOut.write(encoded + "\0", "utf8");
        } else if (this.ws) {
          this.ws.send(encoded);
        } else {
          throw new Error("No active CDP transport");
        }
      } catch (err) {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(err);
      }
    });
  }

  async close() {
    if (this.closed) return;
    this.closed = true;

    this._rejectAllPending(new Error("CDP connection closing"));

    try {
      const id = this.nextId++;
      const encoded = JSON.stringify({ id, method: "Browser.close", params: {} });
      if (this.pipeOut && !this.pipeOut.destroyed) {
        this.pipeOut.write(encoded + "\0", "utf8");
      } else if (this.ws && this.ws.readyState === 1) {
        this.ws.send(encoded);
      }
      await delay(150);
    } catch {
      // Bỏ qua lỗi khi đóng trình duyệt
    }

    try {
      this.ws?.close();
    } catch {
      // ignore
    }

    for (const stream of [this.pipeOut, this.pipeIn, this.proc?.stdout, this.proc?.stderr]) {
      try {
        stream?.destroy();
      } catch {
        // ignore
      }
    }

    if (this.proc?.pid) {
      if (process.platform === "win32") {
        spawnSync("taskkill", ["/PID", String(this.proc.pid), "/T", "/F"], {
          windowsHide: true,
          stdio: "ignore",
        });
      } else {
        try {
          process.kill(-this.proc.pid, "SIGKILL");
        } catch {
          try {
            this.proc.kill("SIGKILL");
          } catch {
            // ignore
          }
        }
      }
    }

    if (this.userDataDir) {
      for (let i = 0; i < 8; i += 1) {
        try {
          fs.rmSync(this.userDataDir, { recursive: true, force: true });
          break;
        } catch {
          await delay(150);
        }
      }
    }
  }
}

export class PageSession {
  constructor(conn, targetId, sessionId, baseUrl) {
    this.conn = conn;
    this.targetId = targetId;
    this.sessionId = sessionId;
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.baseOrigin = new URL(this.baseUrl).origin;

    this.consoleErrors = [];
    this.pageErrors = [];
    this.logErrors = [];
    this.apiMeRequests = [];
    this.failedSameOriginRequests = [];
    this._requestOrigins = new Map();
    this._unsubs = [];
    this._fetchHandlerInstalled = false;
    this._viewportWidth = VIEWPORT_DESKTOP.width;
  }

  async init() {
    this._attachListeners();
    await this.send("Page.enable");
    await this.send("Runtime.enable");
    await this.send("Log.enable");
    await this.send("Network.enable");
    await this.setViewport(VIEWPORT_DESKTOP);
    await this.setEmulatedMedia("dark");

    try {
      await this.conn.send("Browser.grantPermissions", {
        origin: this.baseOrigin,
        permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"],
      });
    } catch {
      // Một số phiên bản Chrome có thể giới hạn grantPermissions ở chế độ headless
    }
  }

  _attachListeners() {
    this._unsubs.push(
      this.conn.on("Runtime.consoleAPICalled", (params, sid) => {
        if (sid !== this.sessionId) return;
        if (params.type === "error" || params.type === "assert") {
          const text = (params.args ?? [])
            .map((a) => a.value ?? a.description ?? a.unserializableValue ?? a.type)
            .join(" ");
          this.consoleErrors.push({ type: params.type, text });
        }
      }),
    );

    this._unsubs.push(
      this.conn.on("Runtime.exceptionThrown", (params, sid) => {
        if (sid !== this.sessionId) return;
        const details = params.exceptionDetails ?? {};
        const desc =
          details.exception?.description ||
          details.text ||
          "Uncaught exception";
        this.pageErrors.push({ text: desc, line: details.lineNumber, url: details.url });
      }),
    );

    this._unsubs.push(
      this.conn.on("Log.entryAdded", (params, sid) => {
        if (sid !== this.sessionId) return;
        const entry = params.entry ?? {};
        if (entry.level === "error") {
          this.logErrors.push({ source: entry.source, text: entry.text, url: entry.url });
        }
      }),
    );

    this._unsubs.push(
      this.conn.on("Network.requestWillBeSent", (params, sid) => {
        if (sid !== this.sessionId) return;
        const url = params.request?.url || "";
        this._requestOrigins.set(params.requestId, url);
        try {
          const u = new URL(url);
          if (u.pathname === "/api/me") {
            this.apiMeRequests.push({ url, method: params.request?.method || "GET" });
          }
        } catch {
          // ignore
        }
      }),
    );

    this._unsubs.push(
      this.conn.on("Network.responseReceived", (params, sid) => {
        if (sid !== this.sessionId) return;
        const url = params.response?.url || "";
        const status = params.response?.status ?? 0;
        if (status >= 400 && url.startsWith(this.baseOrigin)) {
          this.failedSameOriginRequests.push({ url, status, type: params.type });
        }
      }),
    );

    this._unsubs.push(
      this.conn.on("Network.loadingFailed", (params, sid) => {
        if (sid !== this.sessionId) return;
        if (params.canceled) return;
        const url = this._requestOrigins.get(params.requestId) || "";
        if (url.startsWith(this.baseOrigin)) {
          this.failedSameOriginRequests.push({
            url,
            errorText: params.errorText || "loadingFailed",
            type: params.type,
          });
        }
      }),
    );
  }

  async enableDistInterceptor({ distDir = null, virtualFiles = null } = {}) {
    if (this._fetchHandlerInstalled) return;
    this._fetchHandlerInstalled = true;
    const resolveAsset = createDistResponder(distDir, virtualFiles);

    this._unsubs.push(
      this.conn.on("Fetch.requestPaused", async (params, sid) => {
        if (sid !== this.sessionId) return;
        const reqUrl = params.request?.url || "";
        const method = params.request?.method || "GET";
        const headers = params.request?.headers || {};

        try {
          const resp = resolveAsset(reqUrl, method, headers);
          if (!resp) {
            await this.send("Fetch.continueRequest", { requestId: params.requestId });
            return;
          }
          const headerList = Object.entries(resp.headers).map(([name, value]) => ({
            name,
            value: String(value),
          }));
          await this.send("Fetch.fulfillRequest", {
            requestId: params.requestId,
            responseCode: resp.responseCode,
            responseHeaders: headerList,
            body: resp.body.toString("base64"),
          });
        } catch {
          try {
            await this.send("Fetch.failRequest", {
              requestId: params.requestId,
              errorReason: "Failed",
            });
          } catch {
            // ignore
          }
        }
      }),
    );

    await this.send("Fetch.enable", {
      patterns: [{ urlPattern: `${this.baseOrigin}/*`, requestStage: "Request" }],
    });
  }

  send(method, params = {}, timeoutMs = 15000) {
    return this.conn.send(method, params, this.sessionId, timeoutMs);
  }

  clearEvents() {
    this.consoleErrors = [];
    this.pageErrors = [];
    this.logErrors = [];
    this.apiMeRequests = [];
    this.failedSameOriginRequests = [];
  }

  getEvents() {
    return {
      consoleErrors: [...this.consoleErrors],
      pageErrors: [...this.pageErrors],
      logErrors: [...this.logErrors],
      apiMeRequests: [...this.apiMeRequests],
      failedSameOriginRequests: [...this.failedSameOriginRequests],
    };
  }

  assertCleanNonCore({ allowApiMe = false } = {}) {
    assert.deepEqual(
      this.consoleErrors,
      [],
      `Expected zero console errors, got: ${JSON.stringify(this.consoleErrors)}`,
    );
    assert.deepEqual(
      this.pageErrors,
      [],
      `Expected zero uncaught page errors, got: ${JSON.stringify(this.pageErrors)}`,
    );
    assert.deepEqual(
      this.logErrors,
      [],
      `Expected zero browser log errors, got: ${JSON.stringify(this.logErrors)}`,
    );
    if (!allowApiMe) {
      assert.deepEqual(
        this.apiMeRequests,
        [],
        `Expected zero /api/me requests on non-core route, got: ${JSON.stringify(this.apiMeRequests)}`,
      );
      assert.deepEqual(
        this.failedSameOriginRequests,
        [],
        `Expected zero failed same-origin requests, got: ${JSON.stringify(this.failedSameOriginRequests)}`,
      );
    }
  }

  async ensureHelpers() {
    await this.send("Runtime.evaluate", {
      expression: BROWSER_HELPER_SOURCE,
      returnByValue: true,
    });
  }

  async evaluate(fnOrExpr, ...args) {
    await this.ensureHelpers();
    const expression =
      typeof fnOrExpr === "function"
        ? `(${fnOrExpr.toString()})(...${JSON.stringify(args)})`
        : String(fnOrExpr);

    const res = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (res.exceptionDetails) {
      const msg =
        res.exceptionDetails.exception?.description ||
        res.exceptionDetails.text ||
        "Evaluation error";
      throw new Error(`Browser evaluate failed: ${msg}`);
    }
    return res.result?.value;
  }

  async settle(waitMs = 150) {
    await this.evaluate(
      () =>
        new Promise((resolve) => {
          requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)));
        }),
    );
    if (waitMs > 0) await delay(waitMs);
  }

  async waitForReady(timeoutMs = 10000) {
    const start = Date.now();
    let lastState = null;
    while (Date.now() - start < timeoutMs) {
      const state = await this.evaluate(() => {
        const root = document.getElementById("root");
        const rootHtmlLen = root ? root.innerHTML.trim().length : null;
        const rootTextLen = root ? (root.innerText || "").trim().length : null;
        const bodyLen = (document.body?.innerText || "").trim().length;
        return {
          readyState: document.readyState,
          hasRoot: Boolean(root),
          rootHtmlLen,
          rootTextLen,
          bodyLen,
        };
      });
      lastState = state;
      const rootReady = !state.hasRoot || (state.rootHtmlLen > 0 && state.rootTextLen > 0);
      if (state.readyState === "complete" && rootReady && state.bodyLen > 0) {
        return;
      }
      await delay(50);
    }
    throw new Error(
      `Page readiness timeout (${timeoutMs}ms): #root or body remained empty (${JSON.stringify(lastState)})`,
    );
  }

  async goto(urlOrPath, { clear = true, settleMs = 180 } = {}) {
    if (clear) this.clearEvents();
    const targetUrl = /^https?:\/\//i.test(urlOrPath)
      ? urlOrPath
      : `${this.baseUrl}${urlOrPath.startsWith("/") ? "" : "/"}${urlOrPath}`;

    let isSameDocHashNav = false;
    try {
      const curHref = await this.send("Runtime.evaluate", {
        expression: "location.href",
        returnByValue: true,
      }).then((r) => r.result?.value || "");
      if (curHref && curHref !== "about:blank") {
        const curU = new URL(curHref);
        const tgtU = new URL(targetUrl);
        isSameDocHashNav =
          curU.origin === tgtU.origin &&
          curU.pathname === tgtU.pathname &&
          curU.search === tgtU.search &&
          Boolean(tgtU.hash) &&
          curU.hash !== tgtU.hash;
      }
    } catch {
      // ignore
    }

    const loadPromise = isSameDocHashNav
      ? Promise.resolve(null)
      : this.conn
          .once("Page.loadEventFired", (_p, sid) => sid === this.sessionId, 15000)
          .catch(() => null);

    const nav = await this.send("Page.navigate", { url: targetUrl });
    if (nav.errorText) {
      throw new Error(`Navigation to ${targetUrl} failed: ${nav.errorText}`);
    }
    await loadPromise;
    await this.waitForReady(10000);
    await this.settle(settleMs);
  }

  async reload({ clear = false, settleMs = 180 } = {}) {
    if (clear) this.clearEvents();
    const loadPromise = this.conn.once(
      "Page.loadEventFired",
      (_p, sid) => sid === this.sessionId,
      15000,
    ).catch(() => null);
    await this.send("Page.reload", { ignoreCache: false });
    await loadPromise;
    await this.waitForReady(10000);
    await this.settle(settleMs);
  }

  async goBack() {
    await this.evaluate(() => window.history.back());
    await this.settle(200);
  }

  async goForward() {
    await this.evaluate(() => window.history.forward());
    await this.settle(200);
  }

  async setViewport(presetOrWidth, heightArg) {
    const vp =
      presetOrWidth === "desktop"
        ? VIEWPORT_DESKTOP
        : presetOrWidth === "mobile"
        ? VIEWPORT_MOBILE
        : typeof presetOrWidth === "object"
        ? presetOrWidth
        : {
            width: Number(presetOrWidth),
            height: Number(heightArg || 900),
            deviceScaleFactor: Number(presetOrWidth) < 768 ? 2 : 1,
            mobile: Number(presetOrWidth) < 768,
          };

    this._viewportWidth = Number(vp.width);
    await this.send("Emulation.setDeviceMetricsOverride", {
      width: vp.width,
      height: vp.height,
      deviceScaleFactor: vp.deviceScaleFactor ?? 1,
      mobile: Boolean(vp.mobile),
    });
    await this.settle(120);
  }

  async setEmulatedMedia(colorScheme) {
    await this.send("Emulation.setEmulatedMedia", {
      media: "",
      features: colorScheme ? [{ name: "prefers-color-scheme", value: colorScheme }] : [],
    });
    await this.settle(120);
  }

  byRole(role, name, opts = {}) {
    return {
      kind: "role",
      role,
      matcher: serializeMatcher(name),
      index: opts.index ?? 0,
      explicitIndex: typeof opts.index === "number" ? opts.index : null,
      within: opts.within ?? null,
      includeHidden: Boolean(opts.includeHidden),
      description: `role=${role} name=${String(name ?? "*")}`,
    };
  }

  byLinkHref(href, opts = {}) {
    return {
      kind: "linkHref",
      hrefMatcher: serializeMatcher(href),
      nameMatcher: serializeMatcher(opts.name ?? null),
      index: opts.index ?? 0,
      explicitIndex: typeof opts.index === "number" ? opts.index : null,
      within: opts.within ?? null,
      includeHidden: Boolean(opts.includeHidden),
      description: `linkHref=${String(href)}`,
    };
  }

  byInput({ type = null, label = null, placeholder = null, name = null, tagName = null, index = 0, within = null } = {}) {
    return {
      kind: "input",
      type,
      tagName,
      nameAttr: name,
      labelMatcher: serializeMatcher(label),
      placeholderMatcher: serializeMatcher(placeholder),
      index,
      within,
      description: `input(type=${type}, label=${String(label)}, placeholder=${String(placeholder)})`,
    };
  }

  byCss(selector, opts = {}) {
    return {
      kind: "css",
      selector,
      matcher: serializeMatcher(opts.text ?? null),
      index: opts.index ?? 0,
      explicitIndex: typeof opts.index === "number" ? opts.index : null,
      within: opts.within ?? null,
      includeHidden: Boolean(opts.includeHidden),
      description: `css=${selector}${opts.text ? ` text=${String(opts.text)}` : ""}`,
    };
  }

  async queryAll(locator) {
    return this.evaluate((desc) => {
      return window.__ceTestHelpers
        .resolveElements(desc)
        .map((el) => window.__ceTestHelpers.describeElement(el));
    }, locator);
  }

  async findByRole(role, name, opts = {}) {
    const locator = this.byRole(role, name, opts);
    const items = await this.queryAll(locator);
    return { count: items.length, found: items.length > 0, first: items[0] ?? null, items, locator };
  }

  async findLinkByHref(href, opts = {}) {
    const locator = this.byLinkHref(href, opts);
    const items = await this.queryAll(locator);
    return { count: items.length, found: items.length > 0, first: items[0] ?? null, items, locator };
  }

  async findInput(spec = {}) {
    const locator = this.byInput(spec);
    const items = await this.queryAll(locator);
    return { count: items.length, found: items.length > 0, first: items[0] ?? null, items, locator };
  }

  async click(locator, { allowDomClick = false } = {}) {
    const info = await this.evaluate((desc) => {
      const el = window.__ceTestHelpers.resolveOne(desc);
      if (!el) return { found: false };
      el.scrollIntoView({ block: "center", inline: "nearest" });
      const occ = window.__ceTestHelpers.inspectOcclusion(el);
      return {
        found: true,
        tag: el.tagName.toLowerCase(),
        type: el.getAttribute("type") || null,
        ...occ,
      };
    }, locator);

    assert.ok(info.found, `Element not found for click: ${locator.description}`);

    if (!allowDomClick) {
      assert.ok(
        info.visible && info.unoccluded,
        `Cannot click occluded/hidden element (${locator.description}): ${JSON.stringify(info)}`,
      );
    }

    if (allowDomClick) {
      await this.evaluate((desc) => {
        const el = window.__ceTestHelpers.resolveOne(desc);
        el.click();
      }, locator);
    } else {
      await this.send("Input.dispatchMouseEvent", {
        type: "mouseMoved",
        x: info.cx,
        y: info.cy,
      });
      await this.send("Input.dispatchMouseEvent", {
        type: "mousePressed",
        x: info.cx,
        y: info.cy,
        button: "left",
        clickCount: 1,
      });
      await this.send("Input.dispatchMouseEvent", {
        type: "mouseReleased",
        x: info.cx,
        y: info.cy,
        button: "left",
        clickCount: 1,
      });
    }
    await this.settle(140);
  }

  async fill(locator, value, { blur = false, method = "react" } = {}) {
    if (method === "cdp") {
      await this.click(locator);
      await this.pressKey("a", { ctrl: true });
      await this.pressKey("Backspace");
      if (String(value).length > 0) {
        await this.send("Input.insertText", { text: String(value) });
      }
      if (blur) {
        await this.evaluate((desc) => {
          const el = window.__ceTestHelpers.resolveOne(desc);
          el?.blur();
        }, locator);
      }
      await this.settle(100);
      return;
    }

    const ok = await this.evaluate(
      (desc, val, doBlur) => {
        const el = window.__ceTestHelpers.resolveOne(desc);
        if (!el) return false;
        el.scrollIntoView({ block: "center", inline: "nearest" });
        window.__ceTestHelpers.setNativeValueAndDispatch(el, val);
        if (doBlur) {
          el.blur();
          el.dispatchEvent(new FocusEvent("blur", { bubbles: true }));
        }
        return true;
      },
      locator,
      String(value),
      Boolean(blur),
    );
    assert.ok(ok, `Input not found for fill: ${locator.description}`);
    await this.settle(100);
  }

  async select(locator, value) {
    const ok = await this.evaluate(
      (desc, val) => {
        const el = window.__ceTestHelpers.resolveOne(desc);
        if (!el) return false;
        el.scrollIntoView({ block: "center", inline: "nearest" });
        window.__ceTestHelpers.setNativeValueAndDispatch(el, val);
        return true;
      },
      locator,
      String(value),
    );
    assert.ok(ok, `Select element not found: ${locator.description}`);
    await this.settle(100);
  }

  async pressKey(key, { ctrl = false } = {}) {
    const keyMap = {
      Escape: { code: "Escape", vk: 27 },
      Enter: { code: "Enter", vk: 13 },
      Tab: { code: "Tab", vk: 9 },
      Backspace: { code: "Backspace", vk: 8 },
      ArrowRight: { code: "ArrowRight", vk: 39 },
      ArrowLeft: { code: "ArrowLeft", vk: 37 },
      ArrowDown: { code: "ArrowDown", vk: 40 },
      ArrowUp: { code: "ArrowUp", vk: 38 },
      a: { code: "KeyA", vk: 65 },
    };
    const meta = keyMap[key] ?? { code: key.length === 1 ? `Key${key.toUpperCase()}` : key, vk: 0 };
    const modifiers = ctrl ? 2 : 0;

    await this.send("Input.dispatchKeyEvent", {
      type: "keyDown",
      key,
      code: meta.code,
      windowsVirtualKeyCode: meta.vk,
      nativeVirtualKeyCode: meta.vk,
      modifiers,
    });
    await this.send("Input.dispatchKeyEvent", {
      type: "keyUp",
      key,
      code: meta.code,
      windowsVirtualKeyCode: meta.vk,
      nativeVirtualKeyCode: meta.vk,
      modifiers,
    });
    await this.settle(100);
  }

  async waitFor(fn, { timeoutMs = 5000, intervalMs = 80, description = "condition" } = {}) {
    const start = Date.now();
    let lastErr = null;
    while (Date.now() - start < timeoutMs) {
      try {
        const val = await fn();
        if (val) return val;
      } catch (err) {
        lastErr = err;
      }
      await delay(intervalMs);
    }
    throw new Error(
      `Timed out waiting for ${description} (${timeoutMs}ms)${lastErr ? `: ${lastErr.message}` : ""}`,
    );
  }

  async getLocation() {
    return this.evaluate(() => ({
      href: location.href,
      pathname: location.pathname,
      search: location.search,
      hash: location.hash,
      title: document.title,
    }));
  }

  async getBodyText() {
    return this.evaluate(() => (document.body?.innerText || "").trim());
  }

  async getThemeSnapshot() {
    const snap = await this.evaluate(() => ({
      attr: document.documentElement.getAttribute("data-theme"),
      colorScheme: getComputedStyle(document.documentElement).colorScheme,
      bodyBg: getComputedStyle(document.body).backgroundColor,
      bodyColor: getComputedStyle(document.body).color,
    }));
    return {
      ...snap,
      bodyBgSum: parseCssRgbSum(snap.bodyBg),
      bodyColorSum: parseCssRgbSum(snap.bodyColor),
    };
  }

  async assertNoHorizontalOverflow(contextLabel = "") {
    const metrics = await this.evaluate(() => ({
      innerWidth: window.innerWidth,
      clientWidth: document.documentElement.clientWidth,
      docScrollWidth: document.documentElement.scrollWidth,
      bodyScrollWidth: document.body ? document.body.scrollWidth : 0,
      pathname: location.pathname,
    }));
    const expectedWidth = this._viewportWidth || metrics.clientWidth || metrics.innerWidth;
    const maxObserved = Math.max(metrics.docScrollWidth, metrics.bodyScrollWidth, metrics.innerWidth);
    const label = contextLabel || metrics.pathname;

    assert.ok(
      maxObserved <= expectedWidth,
      `Horizontal overflow (${label}): maxWidth=${maxObserved} > expectedViewportWidth=${expectedWidth} (docScrollWidth=${metrics.docScrollWidth}, bodyScrollWidth=${metrics.bodyScrollWidth}, innerWidth=${metrics.innerWidth}, clientWidth=${metrics.clientWidth})`,
    );
    assert.ok(
      metrics.docScrollWidth <= metrics.clientWidth,
      `Horizontal overflow on documentElement (${label}): docScrollWidth=${metrics.docScrollWidth} > clientWidth=${metrics.clientWidth}`,
    );
    assert.ok(
      metrics.bodyScrollWidth <= metrics.clientWidth,
      `Horizontal overflow on body (${label}): bodyScrollWidth=${metrics.bodyScrollWidth} > clientWidth=${metrics.clientWidth}`,
    );
    return { ...metrics, expectedWidth };
  }

  async assertElementVisibleAndUnoccluded(locator, label = "") {
    const res = await this.evaluate((desc) => {
      const el = window.__ceTestHelpers.resolveOne(desc);
      if (!el) return { found: false };
      return { found: true, ...window.__ceTestHelpers.inspectOcclusion(el) };
    }, locator);

    const tag = label || locator.description;
    assert.ok(res.found, `Element missing for geometry check (${tag})`);
    assert.ok(res.visible, `Element not visible (${tag}): ${JSON.stringify(res)}`);
    assert.ok(res.inViewport, `Element outside viewport (${tag}): ${JSON.stringify(res)}`);
    assert.ok(
      res.unoccluded,
      `Element occluded at (${res.cx}, ${res.cy}) (${tag}): hit=${res.hitDesc} instead of ${res.elDesc}`,
    );
    return res;
  }

  async close() {
    for (const off of this._unsubs) off();
    this._unsubs = [];
    try {
      await this.conn.send("Target.closeTarget", { targetId: this.targetId });
    } catch {
      // ignore
    }
  }
}

/** Khởi chạy trình duyệt Chrome headless với pipe (mặc định) hoặc WebSocket transport. */
export async function launchBrowser({
  chromePath = DEFAULT_CHROME_PATH,
  transport = "pipe",
  wsEndpoint = null,
} = {}) {
  if (wsEndpoint) {
    const ws = new WebSocket(wsEndpoint);
    await new Promise((resolve, reject) => {
      ws.addEventListener("open", resolve, { once: true });
      ws.addEventListener("error", reject, { once: true });
    });
    const conn = new CdpConnection({ ws });
    return new BrowserHandle(conn);
  }

  if (!fs.existsSync(chromePath)) {
    throw new Error(`Chrome executable not found at ${chromePath}`);
  }

  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "ce-chrome-"));
  const baseArgs = [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    `--user-data-dir=${userDataDir}`,
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-networking",
    "--disable-default-apps",
    "--disable-extensions",
    "--disable-sync",
    "--disable-breakpad",
    "--metrics-recording-only",
    "--mute-audio",
  ];

  if (transport === "pipe") {
    const proc = spawn(chromePath, [...baseArgs, "--remote-debugging-pipe", "about:blank"], {
      stdio: ["ignore", "pipe", "pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    const conn = new CdpConnection({
      proc,
      pipeOut: proc.stdio[3],
      pipeIn: proc.stdio[4],
      userDataDir,
    });
    try {
      // Xác minh kết nối pipe hoạt động
      await conn.send("Browser.getVersion");
      return new BrowserHandle(conn);
    } catch (err) {
      await conn.close();
      throw err;
    }
  }

  // Optional WebSocket transport (--remote-debugging-port=0)
  const proc = spawn(chromePath, [...baseArgs, "--remote-debugging-port=0", "about:blank"], {
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });

  let ws = null;
  let conn = null;
  try {
    const wsUrl = await new Promise((resolve, reject) => {
      let stderrBuf = "";
      const timer = setTimeout(() => {
        reject(new Error(`Timeout waiting for DevTools WebSocket URL. stderr=${stderrBuf}`));
      }, 10000);

      proc.stderr.on("data", (chunk) => {
        stderrBuf += chunk.toString("utf8");
        const m = stderrBuf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
        if (m) {
          clearTimeout(timer);
          resolve(m[1]);
        }
      });
      proc.once("exit", (code) => {
        clearTimeout(timer);
        reject(new Error(`Chrome exited early (${code}) before DevTools listening. stderr=${stderrBuf}`));
      });
    });

    ws = new WebSocket(wsUrl);
    await new Promise((resolve, reject) => {
      ws.addEventListener("open", resolve, { once: true });
      ws.addEventListener("error", (evt) => reject(evt?.error || new Error("DevTools WebSocket open failed")), {
        once: true,
      });
    });

    conn = new CdpConnection({ proc, ws, userDataDir });
    await conn.send("Browser.getVersion");
    return new BrowserHandle(conn);
  } catch (err) {
    if (conn) {
      await conn.close();
    } else {
      const cleanupConn = new CdpConnection({ proc, ws, userDataDir });
      await cleanupConn.close();
    }
    throw err;
  }
}

class BrowserHandle {
  constructor(conn) {
    this.conn = conn;
  }

  async newPage({ baseUrl = "http://127.0.0.1:4173", interceptDistDir = null, virtualFiles = null } = {}) {
    const { targetId } = await this.conn.send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await this.conn.send("Target.attachToTarget", {
      targetId,
      flatten: true,
    });
    const page = new PageSession(this.conn, targetId, sessionId, baseUrl);
    await page.init();
    if (interceptDistDir || virtualFiles) {
      await page.enableDistInterceptor({ distDir: interceptDistDir, virtualFiles });
    }
    return page;
  }

  async close() {
    await this.conn.close();
  }
}
