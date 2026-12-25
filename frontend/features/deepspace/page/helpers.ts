import { Globe, LayoutGrid, ShieldCheck } from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import type { StructuredBlock } from "@/app/dashboard/deepspace/_lib/stream";

export interface DeepSpaceNote {
  id: string;
  title: string;
  updated_at: string;
  content_html?: string | null;
}

export type WorkspacePanel =
  | "notes"
  | "chat"
  | "memory"
  | "schedules"
  | "library"
  | "browser-sites";
export type SplitWorkspacePanel = Exclude<WorkspacePanel, "chat">;
export type RightPanelSurface = "start" | "browser" | "browser-sites";
export const RIGHT_PANEL_SURFACES = [
  { id: "start", label: "Start", icon: LayoutGrid },
  { id: "browser", label: "Browser", icon: Globe },
  { id: "browser-sites", label: "Browser sites", icon: ShieldCheck },
] as const;

export const STORAGE_KEY = "averqel_deepspace_draft";
export const ACTIVE_NOTE_KEY = "averqel_deepspace_active_conversation";
export const MIN_LEFT_WIDTH = 32;
export const MAX_LEFT_WIDTH = 68;
export const DEEPSPACE_BROWSER_PANE_WIDTH_KEY = "averqel_deepspace_browser_pane_width";
export const MIN_BROWSER_PANE_WIDTH = 320;
export const MAX_BROWSER_PANE_WIDTH = 720;
export const DEFAULT_BROWSER_PANE_WIDTH = 560;
export const MIN_CHAT_WIDTH_WITH_BROWSER = 400;
export const DEFAULT_NOTE_TITLE = "Untitled Note";
export const MOBILE_STACKED_BREAKPOINT = 1024;
export const DEEPSPACE_INITIAL_LOAD_GRACE_MS = 2_500;
export const NOTE_AUTOSAVE_DEBOUNCE_MS = 1_500;

export type NoteSaveState = "idle" | "saving" | "saved" | "local" | "failed";


export function stripHtml(html: string): string {
  return html
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function deriveNoteTitleFromContent(html: string): string | null {
  const plainText = stripHtml(html);
  if (!plainText) return null;
  const normalized = plainText.slice(0, 60).trim();
  if (!normalized) return null;
  return normalized.length < plainText.length ? `${normalized}...` : normalized;
}

export function replaceVisualBlockInNoteHtml(html: string, block: StructuredBlock): string | null {
  if (typeof DOMParser === "undefined") return null;
  const documentNode = new DOMParser().parseFromString(`<body>${html}</body>`, "text/html");
  const candidates = Array.from(
    documentNode.body.querySelectorAll<HTMLElement>("[data-rich-content-source]"),
  );
  for (const candidate of candidates) {
    const source = candidate.dataset.richContentSource ?? "";
    let matches = false;
    try {
      const parsed = JSON.parse(source) as { id?: unknown; block_id?: unknown };
      matches =
        parsed.id === block.id ||
        parsed.block_id === block.id ||
        (typeof (block as { source_markdown?: unknown }).source_markdown === "string" &&
          source.trim() === String((block as { source_markdown?: string }).source_markdown).trim());
    } catch {
      matches = new RegExp(
        `(?:deepspace-block-id|block-id)\\s*:\\s*${escapeRegExp(block.id)}`,
      ).test(source);
    }
    if (!matches) continue;
    const nextSource =
      block.type === "diagram" && block.source === "mermaid"
        ? `%% deepspace-block-id: ${block.id}\n${block.syntax}`
        : JSON.stringify(block, null, 2);
    candidate.dataset.richContentSource = nextSource;
    return documentNode.body.innerHTML;
  }
  return null;
}

export function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function extractPersistedVisualBlocks(html: string): StructuredBlock[] {
  if (typeof DOMParser === "undefined") return [];
  const documentNode = new DOMParser().parseFromString(`<body>${html}</body>`, "text/html");
  const blocks: StructuredBlock[] = [];
  for (const candidate of Array.from(
    documentNode.body.querySelectorAll<HTMLElement>("[data-rich-content-source]"),
  )) {
    const source = candidate.dataset.richContentSource ?? "";
    try {
      const parsed = JSON.parse(source) as Record<string, unknown>;
      const kind = candidate.dataset.richContentKind;
      if (!parsed || typeof parsed !== "object") continue;
      const id =
        typeof parsed.id === "string"
          ? parsed.id
          : typeof parsed.block_id === "string"
            ? parsed.block_id
            : null;
      if (!id) continue;
      if (typeof parsed.type === "string") {
        blocks.push({ ...parsed, id } as StructuredBlock);
      } else if (
        kind === "chart" ||
        kind === "card" ||
        kind === "gallery" ||
        kind === "infographic"
      ) {
        blocks.push({ ...parsed, id, type: kind } as StructuredBlock);
      } else if (kind === "graph" && parsed.graph && typeof parsed.graph === "object") {
        blocks.push({
          ...parsed,
          id,
          type: "diagram",
          diagram_type: "graph_canvas",
          source: "graph_json",
          syntax: JSON.stringify(parsed),
          graph: parsed.graph,
        } as StructuredBlock);
      }
    } catch {
      // Mermaid source is intentionally left to the existing text editor path.
    }
  }
  return blocks;
}

export function visualRevisionInMessage(
  message: {
    content?: unknown;
    metadata_json?: unknown;
  },
  blockId: string,
  sourceMarkdown?: string | null,
): number | null {
  const revisions: number[] = [];
  const addRevision = (value: unknown) => {
    if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
      revisions.push(value);
    }
  };
  const metadata =
    message.metadata_json && typeof message.metadata_json === "object"
      ? (message.metadata_json as Record<string, unknown>)
      : {};
  const visualBlocks = metadata.visual_blocks;
  if (visualBlocks && typeof visualBlocks === "object") {
    const record = (visualBlocks as Record<string, unknown>)[blockId];
    if (record && typeof record === "object") {
      addRevision((record as Record<string, unknown>).revision);
    }
  }

  const metadataBlocks = metadata.blocks;
  if (Array.isArray(metadataBlocks)) {
    const block = metadataBlocks.find(
      (candidate) =>
        candidate &&
        typeof candidate === "object" &&
        ((candidate as Record<string, unknown>).id === blockId ||
          (candidate as Record<string, unknown>).block_id === blockId),
    ) as Record<string, unknown> | undefined;
    if (block) {
      addRevision(block.revision);
    }
  }

  const content = typeof message.content === "string" ? message.content : "";
  if (sourceMarkdown?.trim() && content.includes(sourceMarkdown.trim())) revisions.push(0);

  const fences = /```(?:chart|card|graph|gallery|infographic|visual)[^\r\n]*\r?\n([\s\S]*?)\r?\n```/gi;
  for (const match of content.matchAll(fences)) {
    try {
      const block = JSON.parse(match[1] ?? "") as Record<string, unknown>;
      const deepSpace = block._deepSpace;
      const stableId = deepSpace && typeof deepSpace === "object"
        ? (deepSpace as Record<string, unknown>).id
        : null;
      if (block.id !== blockId && block.block_id !== blockId && stableId !== blockId) continue;
      addRevision(
        deepSpace && typeof deepSpace === "object"
          ? (deepSpace as Record<string, unknown>).revision ?? block.revision ?? 0
          : block.revision ?? 0,
      );
    } catch {
      // Malformed visual fences are not a revision source.
    }
  }
  return revisions.length ? Math.max(...revisions) : null;
}

export function apiErrorMessage(payload: unknown): string | null {
  if (!payload || typeof payload !== "object") return null;
  const record = payload as Record<string, unknown>;
  const detail = record.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = (detail as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message;
  }
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        item && typeof item === "object" ? (item as Record<string, unknown>).msg : null,
      )
      .filter((message): message is string => typeof message === "string" && Boolean(message.trim()));
    if (messages.length) return messages.join("; ");
  }
  const error = record.error;
  if (error && typeof error === "object") {
    const message = (error as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message;
  }
  return null;
}

export async function getResponseErrorMessage(response: Response, fallback: string): Promise<string> {
  const payload = await response.json().catch(() => null);
  return (
    apiErrorMessage(payload) ??
    `${fallback} (HTTP ${response.status}). Retry the edit; your saved Library copy is preserved.`
  );
}

export async function getVisualBlockChatRevision(
  conversationId: string,
  blockId: string,
  sourceMarkdown?: string | null,
): Promise<number | null> {
  const response = (await fetchWithAuth(`/deepspace/chats/${conversationId}/messages`)) as Response;
  if (!response.ok) {
    throw new Error(
      await getResponseErrorMessage(response, "The chat visual revision could not be loaded"),
    );
  }
  const history = (await response.json()) as {
    messages?: Array<{ role?: string; content?: unknown; metadata_json?: unknown }>;
  };
  const messages = Array.isArray(history.messages) ? history.messages : [];
  for (const message of [...messages].reverse()) {
    if (message.role !== "assistant") continue;
    const revision = visualRevisionInMessage(message, blockId, sourceMarkdown);
    if (revision !== null) return revision;
  }
  return null;
}

export function preserveLatestVisualBlockRevisions(
  html: string,
  latestSources: Map<string, string>,
): string {
  let synchronizedHtml = html;
  for (const incomingBlock of extractPersistedVisualBlocks(html)) {
    const latestSource = latestSources.get(incomingBlock.id);
    if (!latestSource) continue;
    try {
      const latestBlock = JSON.parse(latestSource) as StructuredBlock & { revision?: number };
      const incomingRevision = (incomingBlock as StructuredBlock & { revision?: number }).revision;
      if (
        typeof latestBlock.revision === "number" &&
        typeof incomingRevision === "number" &&
        latestBlock.revision > incomingRevision
      ) {
        synchronizedHtml =
          replaceVisualBlockInNoteHtml(synchronizedHtml, latestBlock) ?? synchronizedHtml;
      }
    } catch {
      // Ignore malformed cached sources; normal note validation handles them.
    }
  }
  return synchronizedHtml;
}
