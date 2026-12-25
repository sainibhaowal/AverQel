import type {
  AevoraBrowserPendingApproval,
  AevoraToolDisplayResult,
  AevoraToolEvent,
  AevoraTranscriptEntry,
} from "./types";

export const AEVORA_IDENTITY_NAME = "Aevora";
export const AEVORA_IDENTITY_PROMPT =
  "You are Aevora, the voice assistant of DeepSpace by AverQel. When asked who you are, always identify yourself as Aevora from DeepSpace.";

export function resolveAevoraDisconnectMessage(
  closeCode: number,
  closeReason: string,
  serverError: string | null,
): string {
  if (serverError) return serverError;
  if (closeReason) return closeReason;
  if (closeCode === 1006) {
    return "Live voice connection was lost unexpectedly (1006); the server closed without sending an error message.";
  }
  return `Live voice disconnected (${closeCode}).`;
}

export function resolveAevoraDiagnosticLevel(eventName: string): "info" | "warn" | "error" {
  if (["failed", "empty_audio", "empty_result", "empty_response"].includes(eventName)) {
    return "error";
  }
  if (["fallback", "retry", "failover"].includes(eventName) || eventName.endsWith("_warning")) {
    return "warn";
  }
  return "info";
}

export function describeMicrophoneAccessError(err: unknown, action: string): string {
  const name =
    typeof err === "object" && err !== null && "name" in err
      ? String((err as { name?: unknown }).name)
      : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
    return `Microphone access was denied. Allow microphone permission for this site in your browser, then ${action}.`;
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No microphone was found. Connect a microphone and try again.";
  }
  return err instanceof Error && err.message
    ? err.message
    : `Could not access the microphone to ${action}.`;
}


export function safeBrowserDisplayUrl(value: unknown): string {
  if (typeof value !== "string" || !value.trim()) return "";
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return "";
    url.search = "";
    url.hash = "";
    return url.toString().slice(0, 1000);
  } catch {
    return "";
  }
}

export function sanitizeBrowserToolInput(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  const input = value as Record<string, unknown>;
  const action = typeof input.action === "string" ? input.action.slice(0, 40) : "";
  const sanitized: Record<string, unknown> = {};
  if (action) sanitized.action = action;
  const safeUrl = safeBrowserDisplayUrl(input.url);
  if (safeUrl) sanitized.url = safeUrl;
  if (typeof input.ref === "string" && /^e[1-9]\d{0,2}$/.test(input.ref)) {
    sanitized.ref = input.ref;
  }
  if (action === "fill" && "value" in input) {
    sanitized.value = "[redacted]";
  } else if (action === "select" && typeof input.value === "string") {
    sanitized.value = input.value.slice(0, 240);
  }
  if (typeof input.key === "string") sanitized.key = input.key.slice(0, 30);
  if (typeof input.direction === "string") sanitized.direction = input.direction.slice(0, 20);
  if (typeof input.amount === "number") sanitized.amount = input.amount;
  if (typeof input.seconds === "number") sanitized.seconds = input.seconds;
  if (typeof input.message === "string") sanitized.message = input.message.slice(0, 1000);
  return sanitized;
}

export function parseAevoraPendingApproval(value: unknown): AevoraBrowserPendingApproval | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const pending = value as Record<string, unknown>;
  const approvalId =
    typeof pending.approval_id === "string" ? pending.approval_id.slice(0, 120) : "";
  if (!approvalId) return undefined;
  const kind =
    typeof pending.approval_kind === "string" && pending.approval_kind
      ? pending.approval_kind.slice(0, 32)
      : typeof pending.kind === "string" && pending.kind
        ? pending.kind.slice(0, 32)
        : "browser_site";
  return {
    status: "pending_approval",
    approval_id: approvalId,
    approval_kind: kind,
    kind,
    site: typeof pending.site === "string" ? pending.site.slice(0, 253) : "",
    action: typeof pending.action === "string" ? pending.action.slice(0, 40) : "open",
    message: typeof pending.message === "string" ? pending.message.slice(0, 500) : "",
    expires_at:
      typeof pending.expires_at === "string" ? pending.expires_at.slice(0, 64) : null,
    tool_input: sanitizeBrowserToolInput(pending.tool_input),
  };
}

export function parseAevoraToolDisplayResult(value: unknown): AevoraToolDisplayResult | undefined {
  if (!value || typeof value !== "object") return undefined;
  const result = value as Record<string, unknown>;
  if (result.kind === "web_search" && typeof result.query === "string") {
    const items = Array.isArray(result.results) ? result.results : [];
    return {
      kind: "web_search",
      query: result.query.slice(0, 240),
      results: items
        .flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const row = item as Record<string, unknown>;
          if (
            typeof row.title !== "string" ||
            typeof row.url !== "string" ||
            typeof row.snippet !== "string"
          )
            return [];
          return [
            {
              title: row.title.slice(0, 240),
              url: row.url.slice(0, 1000),
              snippet: row.snippet.slice(0, 600),
              ...(typeof row.source === "string" ? { source: row.source.slice(0, 100) } : {}),
              ...(typeof row.published_date === "string"
                ? { published_date: row.published_date.slice(0, 40) }
                : {}),
            },
          ];
        })
        .slice(0, 8),
    };
  }
  if (
    result.kind === "web_page" &&
    typeof result.url === "string" &&
    typeof result.content === "string"
  ) {
    const links = Array.isArray(result.links) ? result.links : [];
    return {
      kind: "web_page",
      url: result.url.slice(0, 1000),
      title: typeof result.title === "string" ? result.title.slice(0, 240) : "",
      content: result.content.slice(0, 6000),
      links: links
        .flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const row = item as Record<string, unknown>;
          if (typeof row.url !== "string" || typeof row.title !== "string") return [];
          return [{ title: row.title.slice(0, 200), url: row.url.slice(0, 1000) }];
        })
        .slice(0, 8),
      truncated: result.truncated === true,
    };
  }
  if (result.kind === "file_change" && typeof result.path === "string") {
    return {
      kind: "file_change",
      path: result.path.slice(0, 300),
      ...(typeof result.size_bytes === "number" ? { size_bytes: result.size_bytes } : {}),
      ...(typeof result.folder === "boolean" ? { folder: result.folder } : {}),
    };
  }
  if (result.kind === "image_generation" && typeof result.prompt === "string") {
    return {
      kind: "image_generation",
      prompt: result.prompt.slice(0, 500),
      ...(typeof result.image_url === "string"
        ? { image_url: result.image_url.slice(0, 1000) }
        : {}),
    };
  }
  if (result.kind === "memory") {
    const chips = Array.isArray(result.chips) ? result.chips : [];
    return {
      kind: "memory",
      chips: chips
        .flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const row = item as Record<string, unknown>;
          if (
            typeof row.id !== "string" ||
            typeof row.text !== "string" ||
            !["added", "updated", "existing"].includes(String(row.change))
          )
            return [];
          return [
            {
              id: row.id.slice(0, 120),
              text: row.text.slice(0, 300),
              change: row.change as "added" | "updated" | "existing",
            },
          ];
        })
        .slice(0, 20),
    };
  }
  if (result.kind === "browser") {
    const rawElements = Array.isArray(result.elements) ? result.elements : [];
    const elements = rawElements
      .flatMap((item) => {
        if (!item || typeof item !== "object") return [];
        const row = item as Record<string, unknown>;
        if (typeof row.ref !== "string" || !/^e[1-9]\d{0,2}$/.test(row.ref)) return [];
        const href = safeBrowserDisplayUrl(row.href);
        const rawOptions = Array.isArray(row.options) ? row.options : [];
        const options = rawOptions
          .flatMap((option) => {
            if (!option || typeof option !== "object") return [];
            const optionRow = option as Record<string, unknown>;
            return [
              {
                value: typeof optionRow.value === "string" ? optionRow.value.slice(0, 80) : "",
                label: typeof optionRow.label === "string" ? optionRow.label.slice(0, 80) : "",
              },
            ];
          })
          .slice(0, 12);
        return [
          {
            ref: row.ref,
            ...(typeof row.tag === "string" && row.tag.trim()
              ? { tag: row.tag.slice(0, 20) }
              : {}),
            ...(typeof row.role === "string" && row.role.trim()
              ? { role: row.role.slice(0, 40) }
              : {}),
            ...(typeof row.label === "string" && row.label.trim()
              ? { label: row.label.slice(0, 200) }
              : {}),
            ...(typeof row.input_type === "string" && row.input_type.trim()
              ? { input_type: row.input_type.slice(0, 30) }
              : {}),
            ...(href ? { href } : {}),
            ...(typeof row.checked === "boolean" ? { checked: row.checked } : {}),
            ...(row.required === true ? { required: true } : {}),
            ...(options.length ? { options } : {}),
          },
        ];
      })
      .slice(0, 80);
    const remaining =
      typeof result.remaining_actions === "number" && Number.isFinite(result.remaining_actions)
        ? Math.max(0, Math.min(Math.trunc(result.remaining_actions), 1000))
        : 0;
    return {
      kind: "browser",
      action: typeof result.action === "string" ? result.action.slice(0, 40) : "",
      status: typeof result.status === "string" ? result.status.slice(0, 32) : "ok",
      site: typeof result.site === "string" ? result.site.slice(0, 253) : "",
      url: safeBrowserDisplayUrl(result.url),
      title: typeof result.title === "string" ? result.title.slice(0, 300) : "",
      text: typeof result.text === "string" ? result.text.slice(0, 6000) : "",
      elements,
      remaining_actions: remaining,
      ...(typeof result.blocked_site === "string" && result.blocked_site
        ? { blocked_site: result.blocked_site.slice(0, 253) }
        : {}),
      ...(typeof result.dialog === "string" && result.dialog
        ? { dialog: result.dialog.slice(0, 300) }
        : {}),
    };
  }
  return undefined;
}

export function normalizeLoadedAevoraToolEvent(value: AevoraToolEvent): AevoraToolEvent {
  const displayResult = parseAevoraToolDisplayResult(value.displayResult);
  const pendingApproval = parseAevoraPendingApproval(value.pendingApproval);
  return {
    ...value,
    status: pendingApproval ? "pending_approval" : value.status,
    ...(displayResult ? { displayResult } : {}),
    ...(pendingApproval ? { pendingApproval } : {}),
    ...(pendingApproval ? { error: undefined } : {}),
  };
}

export function normalizeLoadedAevoraTranscriptEntries(
  entries: AevoraTranscriptEntry[],
): AevoraTranscriptEntry[] {
  return entries.map((entry) => {
    const rawTimeline = entry.toolTimeline ?? entry.toolEvents;
    if (!rawTimeline) return entry;
    return {
      ...entry,
      toolTimeline: rawTimeline.map(normalizeLoadedAevoraToolEvent),
    };
  });
}
