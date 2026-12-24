import { fetchWithAuth } from "@/lib/api";
import { getBriefingOpenUIPrompt } from "./library";

export interface BriefingLaneStatus {
  id: string;
  label: string;
  status: "running" | "ready" | "skipped" | "empty" | "error";
}

export interface BriefingOpenUIMeta {
  provider: string | null;
  model: string | null;
  lanes?: BriefingLaneStatus[];
  snapshot?: Record<string, unknown>;
}

export interface PersistedBriefingOpenUI {
  code: string;
  provider: string | null;
  model: string | null;
  lanes: BriefingLaneStatus[];
  snapshot?: Record<string, unknown>;
  generated_at: string | null;
  updated_at: string | null;
}

export interface StreamBriefingOpenUIOptions {
  signal?: AbortSignal;
  onMeta?: (meta: BriefingOpenUIMeta) => void;
  onLane?: (code: string, lanes: BriefingLaneStatus[], laneId: string, status: string) => void;
  onChunk?: (delta: string) => void;
  onDone?: (payload: { ok: boolean; code?: string; lanes?: BriefingLaneStatus[]; generatedAt?: string | null }) => void;
  onError?: (message: string, code?: string) => void;
}

/** Load the latest persisted OpenUI Lang Daily Briefing from PostgreSQL. */
export async function fetchLatestBriefingOpenUI(): Promise<PersistedBriefingOpenUI | null> {
  const response = await fetchWithAuth("/workspace/briefing/openui/latest", {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    return null;
  }
  const data = (await response.json()) as PersistedBriefingOpenUI | null;
  if (!data || typeof data.code !== "string" || data.code.trim().length === 0) {
    return null;
  }
  return data;
}

/** Stream parallel multi-lane OpenUI Lang statements from POST /api/v1/workspace/briefing/openui/stream. */
export async function streamBriefingOpenUI(
  options: StreamBriefingOpenUIOptions,
): Promise<void> {
  const response = await fetchWithAuth("/workspace/briefing/openui/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({
      library_prompt: getBriefingOpenUIPrompt(),
    }),
    signal: options.signal,
    timeoutMs: 180_000,
  });

  if (!response.ok || !response.body) {
    options.onError?.(
      `OpenUI briefing stream failed (${response.status}).`,
      "http_error",
    );
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const processBlock = (rawBlock: string) => {
    const lines = rawBlock.split(/\r?\n/);
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return;
    let payload: Record<string, unknown>;
    try {
      payload = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
    } catch {
      return;
    }

    if (eventName === "meta") {
      options.onMeta?.({
        provider: typeof payload.provider === "string" ? payload.provider : null,
        model: typeof payload.model === "string" ? payload.model : null,
        lanes: Array.isArray(payload.lanes)
          ? (payload.lanes as BriefingLaneStatus[])
          : undefined,
        snapshot:
          payload.snapshot && typeof payload.snapshot === "object"
            ? (payload.snapshot as Record<string, unknown>)
            : undefined,
      });
    } else if (eventName === "lane") {
      const code = typeof payload.code === "string" ? payload.code : "";
      const lanes = Array.isArray(payload.lanes)
        ? (payload.lanes as BriefingLaneStatus[])
        : [];
      options.onLane?.(
        code,
        lanes,
        typeof payload.lane_id === "string" ? payload.lane_id : "",
        typeof payload.status === "string" ? payload.status : "ready",
      );
    } else if (eventName === "chunk") {
      if (typeof payload.delta === "string" && payload.delta.length > 0) {
        options.onChunk?.(payload.delta);
      }
    } else if (eventName === "done") {
      options.onDone?.({
        ok: Boolean(payload.ok),
        code: typeof payload.code === "string" ? payload.code : undefined,
        lanes: Array.isArray(payload.lanes)
          ? (payload.lanes as BriefingLaneStatus[])
          : undefined,
        generatedAt:
          typeof payload.generated_at === "string"
            ? payload.generated_at
            : null,
      });
    } else if (eventName === "error") {
      options.onError?.(
        typeof payload.message === "string"
          ? payload.message
          : "Unable to stream OpenUI briefing.",
        typeof payload.code === "string" ? payload.code : undefined,
      );
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let splitIdx = buffer.indexOf("\n\n");
    while (splitIdx !== -1) {
      const block = buffer.slice(0, splitIdx);
      buffer = buffer.slice(splitIdx + 2);
      if (block.trim()) {
        processBlock(block);
      }
      splitIdx = buffer.indexOf("\n\n");
    }
  }

  if (buffer.trim()) {
    processBlock(buffer);
  }
}
