import { fetchWithAuth } from "@/lib/api";

export interface BrowserSiteApprovalItem {
  site: string;
  approved_at?: string | null;
  created_at?: string | null;
}

export interface BrowserPendingApproval {
  approval_id: string;
  product?: string;
  conversation_id?: string | null;
  kind: string;
  approval_kind?: string;
  action?: string;
  site?: string | null;
  status?: string;
  message?: string;
  resolution_note?: string | null;
  expires_at?: string | null;
  tool_input?: Record<string, unknown>;
}

export interface BrowserApprovalResolution {
  approval_id: string;
  kind?: string;
  approval_kind?: string;
  product?: string;
  conversation_id?: string | null;
  decision: "approved" | "denied";
  status?: string;
  site?: string | null;
  note?: string | null;
  resume_prompt?: string | null;
}

export class BrowserApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "BrowserApiError";
    this.code = code;
    this.status = status;
  }
}

async function parseError(response: Response): Promise<BrowserApiError> {
  let code = "BROWSER_REQUEST_FAILED";
  let message = `Browser request failed (${response.status}).`;
  try {
    const payload = (await response.json()) as {
      error?: { code?: string; message?: string };
      code?: string;
      message?: string;
    };
    code = payload.error?.code || payload.code || code;
    message = payload.error?.message || payload.message || message;
  } catch {
    // Keep the status-based fallback message.
  }
  return new BrowserApiError(message, code, response.status);
}

function approvalQuery(product?: string, conversationId?: string | null): string {
  const params = new URLSearchParams();
  if (product) params.set("product", product);
  if (conversationId) params.set("conversation_id", conversationId);
  const query = params.toString();
  return query ? `?${query}` : "";
}

export async function listBrowserSites(): Promise<BrowserSiteApprovalItem[]> {
  const response = await fetchWithAuth("/browser/sites");
  if (!response.ok) throw await parseError(response);
  const data = (await response.json()) as { items?: BrowserSiteApprovalItem[] };
  return Array.isArray(data.items) ? data.items : [];
}

export async function revokeBrowserSite(site: string): Promise<{
  revoked: boolean;
  site: string;
  closed_sessions: number;
}> {
  const response = await fetchWithAuth(`/browser/sites/${encodeURIComponent(site)}`, {
    method: "DELETE",
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as {
    revoked: boolean;
    site: string;
    closed_sessions: number;
  };
}

export async function listPendingBrowserApprovals(options?: {
  product?: "deepspace" | "aevora";
  conversationId?: string | null;
}): Promise<BrowserPendingApproval[]> {
  const response = await fetchWithAuth(
    `/browser/approvals${approvalQuery(options?.product, options?.conversationId)}`,
  );
  if (!response.ok) throw await parseError(response);
  const data = (await response.json()) as { items?: BrowserPendingApproval[] };
  return Array.isArray(data.items) ? data.items : [];
}

export async function resolveBrowserApproval(
  approvalId: string,
  decision: "approved" | "denied",
  options?: {
    product?: "deepspace" | "aevora";
    conversationId?: string | null;
    note?: string | null;
  },
): Promise<BrowserApprovalResolution> {
  const response = await fetchWithAuth(
    `/browser/approvals/${encodeURIComponent(approvalId)}${approvalQuery(
      options?.product,
      options?.conversationId,
    )}`,
    {
      method: "POST",
      body: JSON.stringify({
        decision,
        ...(options?.note ? { note: options.note } : {}),
      }),
    },
  );
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as BrowserApprovalResolution;
}

export interface BrowserSessionState {
  active: boolean;
  session_id: string | null;
  site: string | null;
  url: string | null;
  title?: string;
  expires_at: string | null;
  approved_sites?: string[];
}

export interface BrowserFrameResult {
  blob: Blob;
  url: string;
  title: string;
}

export async function getBrowserSessionState(options?: {
  product?: "deepspace" | "aevora";
  conversationId?: string | null;
}): Promise<BrowserSessionState> {
  const response = await fetchWithAuth(
    `/browser/session${approvalQuery(options?.product ?? "deepspace", options?.conversationId)}`,
  );
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as BrowserSessionState;
}

export async function openBrowserSessionUrl(
  url: string,
  options?: {
    product?: "deepspace" | "aevora";
    conversationId?: string | null;
  },
): Promise<BrowserSessionState> {
  const response = await fetchWithAuth(
    `/browser/session/open${approvalQuery(options?.product ?? "deepspace", options?.conversationId)}`,
    {
      method: "POST",
      body: JSON.stringify({ url }),
    },
  );
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as BrowserSessionState;
}

export async function fetchBrowserSessionFrame(options?: {
  product?: "deepspace" | "aevora";
  conversationId?: string | null;
  width?: number;
  height?: number;
}): Promise<BrowserFrameResult> {
  const params = new URLSearchParams();
  params.set("product", options?.product ?? "deepspace");
  if (options?.conversationId) params.set("conversation_id", options.conversationId);
  if (options?.width && options?.height) {
    params.set("width", String(Math.max(360, Math.min(1920, Math.round(options.width)))));
    params.set("height", String(Math.max(360, Math.min(1600, Math.round(options.height)))));
  }
  const response = await fetchWithAuth(`/browser/session/frame?${params.toString()}`, {
    cache: "no-store",
  });
  if (!response.ok) throw await parseError(response);
  const blob = await response.blob();
  const url = decodeURIComponent(response.headers.get("X-Browser-Url") || "");
  const title = decodeURIComponent(response.headers.get("X-Browser-Title") || "");
  return { blob, url, title };
}

export async function sendBrowserSessionInput(
  payload: {
    kind: "click" | "type" | "key" | "scroll" | "back" | "forward" | "reload";
    x?: number;
    y?: number;
    text?: string;
    key?: string;
    delta_x?: number;
    delta_y?: number;
  },
  options?: {
    product?: "deepspace" | "aevora";
    conversationId?: string | null;
  },
): Promise<{ ok: boolean; url?: string; title?: string }> {
  const response = await fetchWithAuth(
    `/browser/session/input${approvalQuery(options?.product ?? "deepspace", options?.conversationId)}`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as { ok: boolean; url?: string; title?: string };
}

export async function closeBrowserSession(options?: {
  product?: "deepspace" | "aevora";
  conversationId?: string | null;
}): Promise<{ closed: boolean; closed_sessions: number }> {
  const response = await fetchWithAuth(
    `/browser/session${approvalQuery(options?.product ?? "deepspace", options?.conversationId)}`,
    { method: "DELETE" },
  );
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as { closed: boolean; closed_sessions: number };
}
