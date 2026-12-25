import crypto from "node:crypto";
import http from "node:http";
import net from "node:net";
import { chromium } from "playwright-core";

const token = process.env.BROWSER_WORKER_TOKEN || "";
if (token.length < 32) {
  throw new Error("BROWSER_WORKER_TOKEN must be at least 32 characters.");
}
const proxy = process.env.BROWSER_EGRESS_PROXY || "http://browser-egress-proxy:3128";
const port = Number(process.env.PORT || 3030);
const maxSessions = Math.max(1, Math.min(Number(process.env.BROWSER_MAX_SESSIONS || 4), 16));
const defaultTtlMs = 300_000;
const hardTtlMs = 900_000;
const maxActionsPerSession = Math.max(1, Math.min(Number(process.env.BROWSER_MAX_ACTIONS || 60), 200));
const maxBodyBytes = 32_768;
const observationChars = 14_000;
const maxElements = 80;

const blockedHostNames =
  /(^|\.)(localhost|local|internal|home\.arpa|host\.docker\.internal|api|postgres|redis|minio|clamav|inference|searxng|research-egress-proxy|browser-egress-proxy|sandbox-executor|browser-worker)$/i;

const allowedKeys = new Set([
  "Enter",
  "Tab",
  "Escape",
  "Backspace",
  "Delete",
  "ArrowDown",
  "ArrowUp",
  "ArrowLeft",
  "ArrowRight",
  "PageDown",
  "PageUp",
  "Home",
  "End",
  "Space",
]);

class WorkerError extends Error {
  constructor(code, message, status = 422) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

function publicHttpsUrl(raw) {
  let target;
  try {
    target = new URL(String(raw || ""));
  } catch {
    throw new WorkerError("invalid_url", "A valid public HTTPS URL is required.");
  }
  if (
    target.protocol !== "https:" ||
    !target.hostname ||
    target.username ||
    target.password ||
    (target.port && target.port !== "443")
  ) {
    throw new WorkerError("blocked_url", "Only public HTTPS URLs without credentials are allowed.");
  }
  const host = target.hostname.toLowerCase().replace(/\.$/, "");
  if (
    net.isIP(host) ||
    !host.includes(".") ||
    host.length > 253 ||
    blockedHostNames.test(host)
  ) {
    throw new WorkerError("blocked_url", "Private, local, IP-literal, or internal targets are blocked.");
  }
  target.hash = "";
  return target.toString();
}

function sanitizeUrl(raw) {
  try {
    const parsed = new URL(String(raw || ""));
    if (parsed.protocol === "https:") {
      return `${parsed.origin}${parsed.pathname}`.slice(0, 1000);
    }
    if (parsed.protocol === "about:" && parsed.href === "about:blank") {
      return "about:blank";
    }
    return "";
  } catch {
    return "";
  }
}

function siteOf(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    return parsed.protocol === "https:" ? parsed.hostname.toLowerCase().replace(/\.$/, "") : "";
  } catch {
    return "";
  }
}

function normalizeApprovedSite(raw) {
  if (typeof raw !== "string" || !raw.trim() || raw.length > 253) {
    throw new WorkerError("invalid_site", "A valid public site hostname is required.");
  }
  const target = new URL(publicHttpsUrl(`https://${raw.trim().replace(/\.$/, "")}/`));
  return target.hostname.toLowerCase().replace(/\.$/, "");
}

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(body),
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
  });
  res.end(body);
}

function authorized(req) {
  const header = String(req.headers.authorization || "");
  const expected = `Bearer ${token}`;
  const left = Buffer.from(header);
  const right = Buffer.from(expected);
  return left.length === right.length && crypto.timingSafeEqual(left, right);
}

async function readJson(req) {
  const chunks = [];
  let total = 0;
  for await (const chunk of req) {
    total += chunk.length;
    if (total > maxBodyBytes) {
      throw new WorkerError("payload_too_large", "Request body is too large.", 413);
    }
    chunks.push(chunk);
  }
  if (total === 0) return {};
  try {
    const parsed = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("not object");
    }
    return parsed;
  } catch {
    throw new WorkerError("invalid_json", "Request body must be a JSON object.");
  }
}

function refSelector(ref) {
  if (typeof ref !== "string" || !/^e[1-9]\d{0,2}$/.test(ref)) {
    throw new WorkerError("invalid_ref", "Element reference is invalid.");
  }
  return `[data-averqel-ref="${ref}"]`;
}

function selectorValue(value) {
  if (typeof value !== "string" || !value.trim() || value.length > 240) {
    throw new WorkerError("invalid_selector", "A bounded selector is required.");
  }
  const selector = value.trim();
  if (
    /[\r\n\0]/.test(selector) ||
    selector.includes(">>") ||
    /^(javascript|file|internal):/i.test(selector) ||
    selector.toLowerCase().includes("javascript:")
  ) {
    throw new WorkerError("invalid_selector", "Selector is not allowed.");
  }
  return selector;
}

function sessionById(id) {
  const session = sessions.get(id);
  if (!session || session.closed) {
    throw new WorkerError("session_not_found", "Browser session was not found or has expired.", 404);
  }
  if (Date.now() >= session.expiresAt) {
    void closeSession(session);
    throw new WorkerError("session_not_found", "Browser session was not found or has expired.", 404);
  }
  return session;
}

function settle(page) {
  return page.waitForLoadState("domcontentloaded", { timeout: 8_000 }).catch(() => {});
}

function scrubText(value, secrets) {
  let text = String(value ?? "");
  for (const secret of secrets) {
    if (secret) text = text.split(secret).join("[redacted]");
  }
  return text;
}

function scrubObservation(payload, secrets) {
  if (!secrets.length) return payload;
  payload.title = scrubText(payload.title, secrets);
  payload.text = scrubText(payload.text, secrets);
  payload.elements = payload.elements.map((element) => {
    const copy = { ...element };
    if (typeof copy.label === "string") copy.label = scrubText(copy.label, secrets);
    if (typeof copy.href === "string") copy.href = scrubText(copy.href, secrets);
    if (Array.isArray(copy.options)) {
      copy.options = copy.options.map((option) => ({
        value: scrubText(option.value, secrets),
        label: scrubText(option.label, secrets),
      }));
    }
    return copy;
  });
  return payload;
}

async function observe(session) {
  const page = session.page;
  const raw = await page.evaluate(
    ({ maxElements, observationChars }) => {
      const visible = (element) => {
        if (!(element instanceof HTMLElement)) return false;
        const rect = element.getBoundingClientRect();
        const style = window.getComputedStyle(element);
        return (
          rect.width > 0 &&
          rect.height > 0 &&
          style.visibility !== "hidden" &&
          style.display !== "none" &&
          style.opacity !== "0"
        );
      };
      for (const old of document.querySelectorAll("[data-averqel-ref]")) {
        old.removeAttribute("data-averqel-ref");
      }
      const candidates = Array.from(
        document.querySelectorAll(
          'a[href],button,input,select,textarea,[role="button"],[role="link"],[role="checkbox"],[role="radio"],[role="tab"],[role="menuitem"],summary',
        ),
      );
      const elements = [];
      for (const element of candidates) {
        if (elements.length >= maxElements) break;
        if (!visible(element) || element.disabled || element.getAttribute("aria-hidden") === "true") {
          continue;
        }
        const ref = `e${elements.length + 1}`;
        element.setAttribute("data-averqel-ref", ref);
        const tag = element.tagName.toLowerCase();
        const inputType = (element.getAttribute("type") || "").toLowerCase();
        let role = element.getAttribute("role") || "";
        if (!role) {
          if (tag === "a") role = "link";
          else if (tag === "button" || tag === "summary") role = "button";
          else if (tag === "select") role = "combobox";
          else if (tag === "input") {
            if (inputType === "password") role = "password";
            else if (inputType === "checkbox") role = "checkbox";
            else if (inputType === "radio") role = "radio";
            else if (inputType === "submit" || inputType === "button") role = "button";
            else role = "textbox";
          } else role = "textbox";
        }
        const rawLabel =
          element.getAttribute("aria-label") ||
          element.getAttribute("placeholder") ||
          element.innerText ||
          element.textContent ||
          element.getAttribute("title") ||
          element.getAttribute("name") ||
          "";
        const label = String(rawLabel).replace(/\s+/g, " ").trim().slice(0, 160);
        const item = { ref, tag, role, label };
        if (tag === "a" && element.href) {
          try {
            const href = new URL(element.href);
            if (href.protocol === "https:") item.href = `${href.origin}${href.pathname}`.slice(0, 600);
          } catch {
            // Omit malformed link targets.
          }
        }
        if (tag === "input") {
          item.input_type = inputType || "text";
          item.checked = Boolean(element.checked);
        }
        if (tag === "select") {
          item.options = Array.from(element.options)
            .slice(0, 12)
            .map((option) => ({
              value: String(option.value || "").slice(0, 80),
              label: String(option.textContent || "").replace(/\s+/g, " ").trim().slice(0, 80),
            }));
        }
        if ((tag === "input" || tag === "textarea") && element.required) item.required = true;
        elements.push(item);
      }
      const text = String(document.body ? document.body.innerText || "" : "")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, observationChars);
      return {
        raw_url: location.href,
        title: String(document.title || "").slice(0, 300),
        text,
        elements,
      };
    },
    { maxElements, observationChars },
  );
  const url = sanitizeUrl(raw.raw_url);
  session.site = siteOf(raw.raw_url) || session.site;
  const blockedSite = session.blockedSite || "";
  session.blockedSite = "";
  const lastDialog = scrubText(session.lastDialog || "", session.fillValues);
  session.lastDialog = "";
  scrubObservation(raw, session.fillValues);
  return {
    session_id: session.id,
    site: session.site,
    url,
    title: raw.title,
    text: raw.text,
    elements: raw.elements,
    ...(lastDialog ? { dialog: lastDialog } : {}),
    ...(blockedSite ? { blocked_site: blockedSite } : {}),
    remaining_actions: Math.max(0, maxActionsPerSession - session.actions),
  };
}

async function locate(session, input) {
  let locator;
  if (input.ref !== undefined) {
    locator = session.page.locator(refSelector(input.ref)).first();
  } else if (input.selector !== undefined) {
    locator = session.page.locator(selectorValue(input.selector)).first();
  } else {
    throw new WorkerError("missing_target", "A ref or selector is required.");
  }
  try {
    await locator.waitFor({ state: "visible", timeout: 3_000 });
    return locator;
  } catch {
    throw new WorkerError("element_not_found", "The target element is not available on the page.");
  }
}

async function runAction(session, input) {
  const action = String(input.action || "");
  const page = session.page;
  session.actions += 1;
  if (session.actions > maxActionsPerSession) {
    throw new WorkerError("action_budget_exhausted", "This browser session reached its action limit.", 429);
  }
  switch (action) {
    case "observe":
      return await observe(session);
    case "open": {
      const target = publicHttpsUrl(input.url);
      const targetSite = siteOf(target);
      if (!session.allowedSites.has(targetSite)) {
        session.blockedSite = targetSite || "unapproved-site";
        return await observe(session);
      }
      try {
        await page.goto(target, { waitUntil: "domcontentloaded", timeout: 15_000 });
      } catch (error) {
        if (!session.blockedSite) throw error;
      }
      await settle(page);
      await page.waitForTimeout(300);
      return await observe(session);
    }
    case "click": {
      const locator = await locate(session, input);
      await locator.click({ timeout: 5_000 });
      await settle(page);
      await page.waitForTimeout(250);
      return await observe(session);
    }
    case "fill": {
      if (typeof input.value !== "string" || input.value.length > 4_000) {
        throw new WorkerError("invalid_value", "A bounded string value is required.");
      }
      const locator = await locate(session, input);
      await locator.fill(input.value, { timeout: 5_000 });
      if (input.value) {
        if (!session.fillValues.includes(input.value)) session.fillValues.push(input.value);
        if (session.fillValues.length > 50) session.fillValues.shift();
      }
      return await observe(session);
    }
    case "press": {
      const key = String(input.key || "");
      if (!allowedKeys.has(key)) {
        throw new WorkerError("invalid_key", "That key is not allowed.");
      }
      if (input.ref !== undefined || input.selector !== undefined) {
        const locator = await locate(session, input);
        await locator.press(key, { timeout: 5_000 });
      } else {
        await page.keyboard.press(key);
      }
      await settle(page);
      await page.waitForTimeout(200);
      return await observe(session);
    }
    case "select": {
      if (typeof input.value !== "string" || input.value.length > 240) {
        throw new WorkerError("invalid_value", "A bounded select value is required.");
      }
      const locator = await locate(session, input);
      await locator.selectOption(input.value, { timeout: 5_000 });
      await settle(page);
      return await observe(session);
    }
    case "scroll": {
      const direction = String(input.direction || "down");
      if (!["up", "down", "top", "bottom"].includes(direction)) {
        throw new WorkerError("invalid_direction", "Scroll direction is invalid.");
      }
      const amount = Math.max(50, Math.min(Number(input.amount || 600), 5_000));
      await page.evaluate(
        ({ direction, amount }) => {
          if (direction === "top") window.scrollTo(0, 0);
          else if (direction === "bottom") window.scrollTo(0, document.body.scrollHeight);
          else window.scrollBy(0, direction === "down" ? amount : -amount);
        },
        { direction, amount },
      );
      await page.waitForTimeout(200);
      return await observe(session);
    }
    case "back": {
      await page.goBack({ waitUntil: "domcontentloaded", timeout: 10_000 }).catch(() => {});
      await page.waitForTimeout(200);
      return await observe(session);
    }
    case "wait": {
      const seconds = Math.max(0.2, Math.min(Number(input.seconds || 1), 5));
      await page.waitForTimeout(Math.round(seconds * 1000));
      return await observe(session);
    }
    default:
      throw new WorkerError("unsupported_action", "That browser action is not supported.");
  }
}

function attachPageGuards(session, page) {
  page.on("dialog", (dialog) => {
    const message = String(dialog.message() || "").replace(/\s+/g, " ").trim().slice(0, 300);
    session.lastDialog = message || "Page dialog dismissed.";
    void dialog.dismiss().catch(() => {});
  });
  page.on("download", (download) => {
    void download.cancel().catch(() => {});
  });
}

async function installRoute(context, session) {
  await context.route("**/*", async (route) => {
    const requestUrl = route.request().url();
    try {
      const parsed = new URL(requestUrl);
      const protocol = parsed.protocol.toLowerCase();
      if (protocol === "about:" || protocol === "data:" || protocol === "blob:") {
        await route.continue();
        return;
      }
      if (protocol !== "https:") {
        throw new WorkerError("blocked_url", "Blocked request scheme.");
      }
      publicHttpsUrl(requestUrl);
      const request = route.request();
      const isMainFrameNavigation =
        request.isNavigationRequest() &&
        request.resourceType() === "document" &&
        request.frame() === session.page.mainFrame();
      if (isMainFrameNavigation) {
        const targetSite = siteOf(requestUrl);
        if (!session.allowedSites.has(targetSite)) {
          session.blockedSite = targetSite || "unapproved-site";
          throw new WorkerError("blocked_site", "Site is not approved for this session.");
        }
      }
      await route.continue();
    } catch {
      session.blockedRequests += 1;
      await route.abort("blockedbyclient").catch(() => {});
    }
  });
}

const browser = await chromium.launch({
  headless: true,
  proxy: { server: proxy },
  args: [
    "--disable-dev-shm-usage",
    "--disable-extensions",
    "--no-first-run",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--disable-default-apps",
    "--metrics-recording-only",
    "--disable-features=Translate,MediaRouter,OptimizationHints",
  ],
});

const sessions = new Map();

async function closeSession(session) {
  if (session.closed) return;
  session.closed = true;
  sessions.delete(session.id);
  await session.context.close().catch(() => {});
}

async function createSession(input) {
  if (sessions.size >= maxSessions) {
    throw new WorkerError("session_limit", "The isolated browser is busy. Try again shortly.", 429);
  }
  const rawSites = Array.isArray(input.allowed_sites) ? input.allowed_sites.slice(0, 50) : [];
  const allowedSites = new Set(rawSites.map((site) => normalizeApprovedSite(site)));
  if (allowedSites.size === 0) {
    throw new WorkerError("site_required", "At least one approved site is required to start a browser session.");
  }
  const requestedTtl = Number(input.ttl_seconds || defaultTtlMs / 1000) * 1000;
  const ttl = Math.max(30_000, Math.min(Number.isFinite(requestedTtl) ? requestedTtl : defaultTtlMs, hardTtlMs));
  const context = await browser.newContext({
    acceptDownloads: false,
    serviceWorkers: "block",
    javaScriptEnabled: true,
    ignoreHTTPSErrors: false,
    viewport: { width: 1280, height: 900 },
    locale: "en-US",
    timezoneId: "UTC",
  });
  const session = {
    id: crypto.randomUUID(),
    context,
    page: null,
    createdAt: Date.now(),
    expiresAt: Date.now() + ttl,
    actions: 0,
    site: "",
    allowedSites,
    blockedRequests: 0,
    blockedSite: "",
    lastDialog: "",
    fillValues: [],
    closed: false,
  };
  const page = await context.newPage();
  session.page = page;
  attachPageGuards(session, page);
  context.on("page", (newPage) => {
    if (newPage !== session.page) {
      attachPageGuards(session, newPage);
      void newPage.close().catch(() => {});
    }
  });
  await installRoute(context, session);
  sessions.set(session.id, session);
  return {
    session_id: session.id,
    expires_at: new Date(session.expiresAt).toISOString(),
    site: "",
  };
}

const cleanupTimer = setInterval(() => {
  const now = Date.now();
  for (const session of sessions.values()) {
    if (now >= session.expiresAt) void closeSession(session);
  }
}, 15_000);
cleanupTimer.unref?.();

async function handle(req, res) {
  const method = req.method || "GET";
  const path = new URL(req.url || "/", "http://worker.local").pathname;
  if (method === "GET" && path === "/health") {
    sendJson(res, 200, { ok: true, sessions: sessions.size, max_sessions: maxSessions });
    return;
  }
  if (!authorized(req)) {
    sendJson(res, 404, { error: "not_found", message: "Not found." });
    return;
  }
  let body = {};
  if (method === "POST") body = await readJson(req);
  if (method === "POST" && path === "/sessions") {
    sendJson(res, 201, await createSession(body));
    return;
  }
  const actionMatch = path.match(/^\/sessions\/([a-f0-9-]{36})\/(act|observe)$/);
  if (method === "POST" && actionMatch) {
    const session = sessionById(actionMatch[1]);
    const input = actionMatch[2] === "observe" ? { action: "observe" } : body;
    const result = await Promise.race([
      runAction(session, input),
      new Promise((_, reject) =>
        setTimeout(
          () => reject(new WorkerError("action_timeout", "Browser action timed out.", 504)),
          20_000,
        ),
      ),
    ]);
    if (session.expiresAt < session.createdAt + hardTtlMs) {
      session.expiresAt = Math.min(session.expiresAt + 30_000, session.createdAt + hardTtlMs);
    }
    sendJson(res, 200, result);
    return;
  }
  const screenshotMatch = path.match(/^\/sessions\/([a-f0-9-]{36})\/screenshot$/);
  if (method === "GET" && screenshotMatch) {
    const session = sessionById(screenshotMatch[1]);
    const page = session.page;
    const reqUrl = new URL(req.url || "/", "http://worker.local");
    const reqW = Number(reqUrl.searchParams.get("w"));
    const reqH = Number(reqUrl.searchParams.get("h"));
    if (Number.isFinite(reqW) && Number.isFinite(reqH) && reqW >= 320 && reqH >= 320) {
      const targetW = Math.round(Math.max(360, Math.min(1920, reqW)));
      const targetH = Math.round(Math.max(360, Math.min(1600, reqH)));
      const current = page.viewportSize();
      if (!current || Math.abs(current.width - targetW) > 1 || Math.abs(current.height - targetH) > 1) {
        await page.setViewportSize({ width: targetW, height: targetH }).catch(() => {});
      }
    }
    const buffer = await Promise.race([
      page.screenshot({
        type: "jpeg",
        quality: 62,
        scale: "css",
        animations: "disabled",
      }),
      new Promise((_, reject) =>
        setTimeout(
          () => reject(new WorkerError("screenshot_timeout", "Browser screenshot timed out.", 504)),
          10_000,
        ),
      ),
    ]);
    let safeTitle = "";
    try {
      safeTitle = String((await page.title()) || "").replace(/[\r\n]+/g, " ").slice(0, 140);
    } catch {
      safeTitle = "";
    }
    const safeUrl = sanitizeUrl(page.url());
    res.writeHead(200, {
      "Content-Type": "image/jpeg",
      "Cache-Control": "no-store",
      "Content-Length": String(buffer.length),
      "X-Browser-Url": encodeURIComponent(safeUrl),
      "X-Browser-Title": encodeURIComponent(safeTitle),
    });
    res.end(buffer);
    return;
  }
  const inputMatch = path.match(/^\/sessions\/([a-f0-9-]{36})\/input$/);
  if (method === "POST" && inputMatch) {
    const session = sessionById(inputMatch[1]);
    const page = session.page;
    const kind = String(body.kind || "").trim();
    const vp = page.viewportSize() || { width: 1280, height: 900 };
    if (kind === "click") {
      const nx = Math.max(0, Math.min(1, Number(body.x)));
      const ny = Math.max(0, Math.min(1, Number(body.y)));
      if (!Number.isFinite(nx) || !Number.isFinite(ny)) {
        throw new WorkerError("invalid_input", "Click coordinates must be valid numbers.");
      }
      await page.mouse.click(Math.round(nx * vp.width), Math.round(ny * vp.height));
    } else if (kind === "type") {
      const text = String(body.text || "");
      if (!text || text.length > 2000) {
        throw new WorkerError("invalid_input", "Text must be between 1 and 2000 characters.");
      }
      await page.keyboard.type(text);
    } else if (kind === "key") {
      const key = String(body.key || "").trim();
      if (!allowedKeys.has(key)) {
        throw new WorkerError("invalid_input", "Unsupported key.");
      }
      await page.keyboard.press(key);
    } else if (kind === "scroll") {
      const dx = Math.max(-2000, Math.min(2000, Number(body.delta_x || 0) || 0));
      const dy = Math.max(-2000, Math.min(2000, Number(body.delta_y || 0) || 0));
      await page.mouse.wheel(dx, dy);
    } else if (kind === "back") {
      await page.goBack({ waitUntil: "domcontentloaded", timeout: 10_000 }).catch(() => {});
    } else if (kind === "forward") {
      await page.goForward({ waitUntil: "domcontentloaded", timeout: 10_000 }).catch(() => {});
    } else if (kind === "reload") {
      await page.reload({ waitUntil: "domcontentloaded", timeout: 15_000 }).catch(() => {});
    } else {
      throw new WorkerError("invalid_input", "Unsupported input kind.");
    }
    if (session.expiresAt < session.createdAt + hardTtlMs) {
      session.expiresAt = Math.min(session.expiresAt + 30_000, session.createdAt + hardTtlMs);
    }
    let safeTitle = "";
    try {
      safeTitle = String((await page.title()) || "").replace(/[\r\n]+/g, " ").slice(0, 140);
    } catch {
      safeTitle = "";
    }
    sendJson(res, 200, {
      ok: true,
      url: sanitizeUrl(page.url()),
      title: safeTitle,
    });
    return;
  }
  const sitesMatch = path.match(/^\/sessions\/([a-f0-9-]{36})\/sites$/);
  if (method === "POST" && sitesMatch) {
    const session = sessionById(sitesMatch[1]);
    session.allowedSites.add(normalizeApprovedSite(body.site));
    sendJson(res, 200, {
      session_id: session.id,
      allowed_sites: Array.from(session.allowedSites).sort(),
    });
    return;
  }
  const sessionMatch = path.match(/^\/sessions\/([a-f0-9-]{36})$/);
  if (method === "DELETE" && sessionMatch) {
    const session = sessions.get(sessionMatch[1]);
    if (session) await closeSession(session);
    sendJson(res, 200, { closed: true });
    return;
  }
  sendJson(res, 404, { error: "not_found", message: "Not found." });
}

const server = http.createServer((req, res) => {
  handle(req, res).catch((error) => {
    if (error instanceof WorkerError) {
      sendJson(res, error.status, { error: error.code, message: error.message });
      return;
    }
    console.warn("Browser worker request failed:", error instanceof Error ? error.name : "unknown");
    sendJson(res, 500, { error: "worker_error", message: "Browser operation failed safely." });
  });
});

async function shutdown() {
  clearInterval(cleanupTimer);
  await Promise.allSettled([...sessions.values()].map((session) => closeSession(session)));
  await browser.close().catch(() => {});
  server.close(() => process.exit(0));
}
process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);

server.listen(port, "0.0.0.0");
