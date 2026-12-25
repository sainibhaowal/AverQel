export const CHUNK_PAGE_SIZE = 25;

export function textToSafeNoteHtml(value: string): string {
  const escaped = value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
  return escaped
    .split(/\n{2,}/)
    .map((paragraph) => `<p>${paragraph.replace(/\n/g, "<br/>")}</p>`)
    .join("");
}

export function extractMentionIds(value: string): string[] {
  return [...new Set(value.match(/@[0-9a-f]{8}-[0-9a-f-]{27,}/gi) ?? [])].map((value) =>
    value.slice(1),
  );
}

export async function getDocumentApiErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const payload = await response.clone().json();
    const message = payload?.error?.message ?? payload?.detail ?? payload?.message;
    if (typeof message === "string" && message.trim()) return message.trim().slice(0, 300);
  } catch {
    // Keep a safe status-based fallback for non-JSON or malformed responses.
  }
  return `${fallback} (HTTP ${response.status})`;
}
