import type { DocumentItem, DocumentListResponse } from "./types";

export const DEFAULT_AVATAR_SVG = `data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="%23f59e0b"/><stop offset="100%" stop-color="%2310b981"/></linearGradient></defs><circle cx="50" cy="50" r="50" fill="url(%23g)"/><path d="M50 30a15 15 0 1 0 0 30 15 15 0 0 0 0-30zM50 67c-18 0-32 10-32 20v3h64v-3c0-10-14-20-32-20z" fill="%230f172a"/></svg>`;

export function normalizeDocumentItems(payload: DocumentListResponse | DocumentItem[] | null | undefined) {
  if (Array.isArray(payload)) {
    return payload;
  }
  return Array.isArray(payload?.items) ? payload.items : [];
}

export function getCollectionDeviceId(): string {
  const storageKey = "averqel.collection.device_id";
  try {
    const existing = window.localStorage.getItem(storageKey);
    if (existing && /^[A-Za-z0-9._:-]{8,128}$/.test(existing)) return existing;
    const next = `browser-${crypto.randomUUID()}`;
    window.localStorage.setItem(storageKey, next);
    return next;
  } catch {
    return "legacy";
  }
}

export async function extractApiErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const data = (await res.json()) as {
      message?: string;
      detail?: string;
      details?: { errors?: Array<{ msg?: string }> };
    };
    const validationMessage = data.details?.errors?.[0]?.msg;
    return data.message || data.detail || validationMessage || fallback;
  } catch {
    return fallback;
  }
}


export function formatTime(secs: number): string {
  if (isNaN(secs)) return "0:00";
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  return `${m}:${s < 10 ? "0" : ""}${s}`;
}
