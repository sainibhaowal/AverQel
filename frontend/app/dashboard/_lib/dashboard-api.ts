import { fetchWithAuth } from "@/lib/api";
import type { MCPConnection } from "@/lib/api/mcp-api";
import { parseOperationalSummary, type OperationalSummaryData } from "@/lib/operational-summary";
import {
  workspaceApi,
  type DailyBriefingResponse,
  type WorkspaceMemoryItem,
  type WorkspaceMemoryPreferences,
  type WorkspacePersonaItem,
  type WorkspacePinItem,
  type WorkspaceTodoListResponse,
} from "@/lib/api/workspace-api";

import {
  EMPTY_CAPABILITIES,
  EMPTY_OVERVIEW,
  type DashboardCapabilities,
  type DashboardOverview,
  type DashboardPlanSummary,
} from "./dashboard-types";

async function ensureOk(response: Response, label: string): Promise<Response> {
  if (!response.ok) {
    throw new Error(`${label} request failed (${response.status})`);
  }
  return response;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function requireArray(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) {
    throw new Error(`${label} response was invalid.`);
  }
  return value;
}

export async function loadDashboardOverview(): Promise<DashboardOverview> {
  const response = await ensureOk(
    (await fetchWithAuth("/dashboard/overview")) as Response,
    "Dashboard overview",
  );
  const payload: unknown = await response.json();
  if (!isRecord(payload)) {
    throw new Error("Dashboard overview response was invalid.");
  }
  const collections = Array.isArray(payload.collections) ? payload.collections : [];
  return {
    ...EMPTY_OVERVIEW,
    ...(payload as Partial<DashboardOverview>),
    stats: isRecord(payload.stats)
      ? { ...EMPTY_OVERVIEW.stats, ...(payload.stats as Partial<DashboardOverview["stats"]>) }
      : EMPTY_OVERVIEW.stats,
    document_breakdown: isRecord(payload.document_breakdown)
      ? {
          ...EMPTY_OVERVIEW.document_breakdown,
          ...(payload.document_breakdown as Partial<DashboardOverview["document_breakdown"]>),
        }
      : EMPTY_OVERVIEW.document_breakdown,
    recent_documents: Array.isArray(payload.recent_documents) ? payload.recent_documents : [],
    provider_runtimes: Array.isArray(payload.provider_runtimes) ? payload.provider_runtimes : [],
    collections,
    collections_total:
      typeof payload.collections_total === "number" &&
      Number.isFinite(payload.collections_total) &&
      payload.collections_total >= 0
        ? payload.collections_total
        : collections.length,
    recent_activity: Array.isArray(payload.recent_activity) ? payload.recent_activity : [],
    activity_trend: Array.isArray(payload.activity_trend) ? payload.activity_trend : [],
    provider_trend: Array.isArray(payload.provider_trend) ? payload.provider_trend : [],
  };
}

export async function loadCapabilities(): Promise<DashboardCapabilities> {
  const response = await ensureOk(
    (await fetchWithAuth("/capabilities")) as Response,
    "Capabilities",
  );
  const payload: unknown = await response.json();
  if (
    !isRecord(payload) ||
    typeof payload.ocr_enabled !== "boolean" ||
    typeof payload.vision_enabled !== "boolean" ||
    typeof payload.research_enabled !== "boolean" ||
    typeof payload.browser_renderer_enabled !== "boolean" ||
    typeof payload.sandbox_enabled !== "boolean" ||
    typeof payload.voice_enabled !== "boolean"
  ) {
    throw new Error("Capability response was invalid.");
  }
  return {
    ...EMPTY_CAPABILITIES,
    ...(payload as Partial<DashboardCapabilities>),
    voice_webrtc_available:
      typeof payload.voice_webrtc_available === "boolean"
        ? payload.voice_webrtc_available
        : false,
    voice_local_stt_available:
      typeof payload.voice_local_stt_available === "boolean"
        ? payload.voice_local_stt_available
        : false,
    voice_local_tts_available:
      typeof payload.voice_local_tts_available === "boolean"
        ? payload.voice_local_tts_available
        : false,
    voice_provider_configured:
      typeof payload.voice_provider_configured === "boolean"
        ? payload.voice_provider_configured
        : false,
  };
}

export async function loadStorageStatus(): Promise<boolean> {
  const response = await ensureOk(
    (await fetchWithAuth("/storage/current")) as Response,
    "Storage status",
  );
  await response.json();
  return true;
}

export async function loadMCPConnections(): Promise<MCPConnection[]> {
  const response = await ensureOk(
    (await fetchWithAuth("/mcp/servers")) as Response,
    "MCP connections",
  );
  const payload: unknown = await response.json();
  if (!Array.isArray(payload)) {
    throw new Error("MCP connections response was invalid.");
  }
  return payload as MCPConnection[];
}

export async function loadPlanSummary(): Promise<DashboardPlanSummary> {
  const response = await ensureOk(
    (await fetchWithAuth("/plans/current")) as Response,
    "Plan summary",
  );
  const payload: unknown = await response.json();
  if (
    !isRecord(payload) ||
    !isRecord(payload.current_plan) ||
    !isRecord(payload.usage) ||
    typeof payload.current_plan.name !== "string" ||
    typeof payload.current_plan.storage_limit_bytes !== "number" ||
    typeof payload.usage.total_bytes !== "number"
  ) {
    throw new Error("Plan summary response was invalid.");
  }
  return payload as unknown as DashboardPlanSummary;
}

export async function loadOperationalSummary(): Promise<OperationalSummaryData> {
  const response = await ensureOk(
    (await fetchWithAuth("/deepspace/chats/operational-summary")) as Response,
    "Operational summary",
  );
  const parsed = parseOperationalSummary(await response.json());
  if (!parsed) {
    throw new Error("Operational summary response was invalid.");
  }
  return parsed;
}

export interface DashboardNotificationItem {
  id: string;
  source: "application" | "collection";
  event_type?: string;
  title: string;
  message: string;
  created_at: string;
  read_at: string | null;
}

export interface DashboardNotificationsSummary {
  total: number;
  unread: number;
  latest: DashboardNotificationItem[];
}

function normalizeNotification(
  raw: unknown,
  source: DashboardNotificationItem["source"],
): DashboardNotificationItem {
  const item = isRecord(raw) ? raw : {};
  const collectionName =
    typeof item.collection_name === "string" && item.collection_name.trim().length > 0
      ? item.collection_name
      : null;
  const title =
    source === "collection"
      ? (collectionName ?? "Qel Connect update")
      : typeof item.title === "string" && item.title.trim().length > 0
        ? item.title
        : "Notification";
  return {
    id: typeof item.id === "string" ? item.id : String(item.id ?? ""),
    source,
    event_type: typeof item.event_type === "string" ? item.event_type : undefined,
    title,
    message: typeof item.message === "string" ? item.message : "",
    created_at: typeof item.created_at === "string" ? item.created_at : "",
    read_at: typeof item.read_at === "string" ? item.read_at : null,
  };
}

export async function loadNotificationsSummary(): Promise<DashboardNotificationsSummary> {
  const [applicationRaw, collectionRaw] = await Promise.all([
    fetchWithAuth("/notifications?limit=100&offset=0"),
    fetchWithAuth("/collections/notifications?offset=0"),
  ]);
  const [applicationResponse, collectionResponse] = await Promise.all([
    ensureOk(applicationRaw as Response, "Notifications"),
    ensureOk(collectionRaw as Response, "Collection notifications"),
  ]);
  const [applicationPayload, collectionPayload] = await Promise.all([
    applicationResponse.json(),
    collectionResponse.json(),
  ]);
  const applicationItems = requireArray(applicationPayload, "Notifications");
  const collectionItems = requireArray(collectionPayload, "Collection notifications");
  const merged = [
    ...applicationItems.map((item) => normalizeNotification(item, "application")),
    ...collectionItems.map((item) => normalizeNotification(item, "collection")),
  ].sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at));

  return {
    total: merged.length,
    unread: merged.filter((item) => !item.read_at).length,
    latest: merged.slice(0, 3),
  };
}

export async function loadTodos(): Promise<WorkspaceTodoListResponse> {
  const result = await workspaceApi.listTodos();
  requireArray(result?.items, "Todos");
  if (!isRecord(result?.counts)) {
    throw new Error("Todo counts response was invalid.");
  }
  return result;
}

export async function loadBriefingSummary(): Promise<DailyBriefingResponse> {
  const result = await workspaceApi.getBriefingSummary();
  if (
    !result ||
    typeof result !== "object" ||
    !isRecord(result.stats) ||
    !Array.isArray(result.overdue_todos) ||
    !Array.isArray(result.due_today_todos) ||
    !Array.isArray(result.top_todos) ||
    !Array.isArray(result.unread_notifications) ||
    !Array.isArray(result.active_schedules) ||
    !Array.isArray(result.recent_pins) ||
    !Array.isArray(result.connected_sources)
  ) {
    throw new Error("Briefing summary response was invalid.");
  }
  return {
    ...result,
    connected_sources: result.connected_sources,
  };
}

export async function loadMemories(): Promise<{
  items: WorkspaceMemoryItem[];
  preferences: WorkspaceMemoryPreferences;
}> {
  const result = await workspaceApi.listMemories();
  requireArray(result?.items, "Memory");
  if (!isRecord(result?.preferences)) {
    throw new Error("Memory preferences response was invalid.");
  }
  return result;
}

export interface WorkspaceInboxResponse {
  connected: boolean;
  servers: Array<{ id: string; name: string }>;
  messages: Array<Record<string, unknown>>;
  message?: string;
  error?: string;
}

export async function loadInbox(): Promise<WorkspaceInboxResponse> {
  const result = await workspaceApi.getInbox(5);
  if (!result || typeof result.connected !== "boolean") {
    throw new Error("Inbox response was invalid.");
  }
  requireArray(result.servers, "Inbox");
  requireArray(result.messages, "Inbox");
  return result;
}

export interface WorkspaceCalendarResponse {
  connected: boolean;
  servers: Array<{ id: string; name: string }>;
  events: Array<Record<string, unknown>>;
  message?: string;
  error?: string;
}

export async function loadCalendar(): Promise<WorkspaceCalendarResponse> {
  const result = await workspaceApi.getCalendar(5);
  if (!result || typeof result.connected !== "boolean") {
    throw new Error("Calendar response was invalid.");
  }
  requireArray(result.servers, "Calendar");
  requireArray(result.events, "Calendar");
  return result;
}

export async function loadPersonas(): Promise<{
  items: WorkspacePersonaItem[];
  active_persona: WorkspacePersonaItem | null;
}> {
  const result = await workspaceApi.listPersonas();
  requireArray(result?.items, "Personas");
  return {
    items: result.items,
    active_persona: result.active_persona ?? null,
  };
}

export async function loadPins(): Promise<{ items: WorkspacePinItem[] }> {
  const result = await workspaceApi.listPins();
  requireArray(result?.items, "Pins");
  return { items: result.items };
}
