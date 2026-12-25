// Frontend API helpers for global automations.

import { fetchWithAuth } from "@/lib/api";
export type AutomationTriggerKind = "time" | "event";
export type AutomationStatus = "active" | "paused" | "pending_confirmation" | "deleted";
export type AutomationTargetProduct = "query" | "deepspace" | "aevora";
export type AutomationCadence = "interval" | "hourly" | "daily" | "weekly";

export type AutomationEventFilterRule = {
  field: string;
  operator:
    | "equals"
    | "not_equals"
    | "contains"
    | "not_contains"
    | "exists"
    | "not_exists";
  value: unknown;
};

export type AutomationEventFilter = {
  match: "all" | "any";
  rules: AutomationEventFilterRule[];
};

export type Automation = {
  id: string;
  tenant_id: string;
  user_id: string;
  name: string;
  description: string | null;
  trigger_kind: AutomationTriggerKind;
  cadence: AutomationCadence | null;
  interval_seconds: number | null;
  timezone: string | null;
  run_time: string | null;
  weekday: number | null;
  target_product: AutomationTargetProduct;
  target_prompt: string | null;
  target_conversation_id: string | null;
  status: AutomationStatus;
  confirmation_state: string;
  confirmed_at: string | null;
  next_run_at: string | null;
  last_run_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type AutomationRun = {
  id: string;
  automation_id: string;
  trigger_source: string;
  request_id: string;
  status: string;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
};

export type TriggerType = {
  slug: string;
  name: string;
  description: string;
  instructions: string;
  type: string;
  version: string;
  requires_webhook_endpoint_setup: boolean;
  config: Record<string, unknown>;
  payload: Record<string, unknown>;
  toolkit: { slug: string; name: string; logo: string };
};

export type ConnectedAccount = {
  connected_account_id: string;
  toolkit_slug: string;
  toolkit_name: string;
  status: string;
  account_id: string;
  auth_config_id: string;
  auth_scheme: string;
  created_at: string | null;
  updated_at: string | null;
};

export type TriggerInstance = {
  trigger_id: string;
  slug: string;
  toolkit_slug: string;
  connected_account_id: string;
  user_id: string;
  status: string;
  trigger_config: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
  deprecated: boolean;
};

export type WebhookSubscription = {
  external_subscription_id: string;
  webhook_url: string;
  enabled_events: string[];
  secret?: string;
  created_at: string | null;
  updated_at: string | null;
};

export type AutomationCreateInput = {
  name: string;
  description?: string;
  trigger_kind: AutomationTriggerKind;
  cadence?: AutomationCadence;
  interval_seconds?: number;
  timezone?: string;
  run_time?: string;
  weekday?: number;
  target_product: AutomationTargetProduct;
  target_prompt?: string;
  target_conversation_id?: string;
  trigger_slug?: string;
  connected_account_id?: string;
  event_filter?: AutomationEventFilter;
  trigger_config?: Record<string, unknown>;
};

export type AutomationUpdateInput = {
  name?: string;
  description?: string;
  cadence?: AutomationCadence;
  interval_seconds?: number;
  timezone?: string;
  run_time?: string;
  weekday?: number;
  target_product?: AutomationTargetProduct;
  target_prompt?: string;
  target_conversation_id?: string;
  status?: "active" | "paused";
  trigger_slug?: string;
  connected_account_id?: string;
  event_filter?: AutomationEventFilter;
  trigger_config?: Record<string, unknown>;
};

const weekdays = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

export function formatScheduleDescription(a: Automation): string {
  if (a.trigger_kind === "event") {
    return `Event: ${a.metadata_json.trigger_slug ?? a.name}`;
  }
  if (a.cadence === "interval") {
    const secs = a.interval_seconds ?? 3600;
    if (secs % 86_400 === 0)
      return `Every ${secs / 86_400} day${secs === 86_400 ? "" : "s"} · ${a.timezone}`;
    if (secs % 3_600 === 0)
      return `Every ${secs / 3_600} hour${secs === 3_600 ? "" : "s"} · ${a.timezone}`;
    if (secs % 60 === 0)
      return `Every ${secs / 60} minute${secs === 60 ? "" : "s"} · ${a.timezone}`;
    return `Every ${secs} seconds · ${a.timezone}`;
  }
  if (a.cadence === "hourly") return `Every hour · ${a.timezone}`;
  if (a.cadence === "weekly") {
    return `Every ${weekdays[a.weekday ?? 0]} at ${a.run_time ?? "00:00"} · ${a.timezone}`;
  }
  return `Every day at ${a.run_time ?? "00:00"} · ${a.timezone}`;
}

export function automationTargetLabel(p: AutomationTargetProduct): string {
  if (p === "query") return "Query";
  if (p === "deepspace") return "DeepSpace";
  return "Aevora";
}

async function handleResponse(response: Response): Promise<unknown> {
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(text || `Request failed with status ${response.status}`);
  }
  if (response.status === 204) return null;
  return response.json();
}

export async function listAutomations(): Promise<Automation[]> {
  const response = await fetchWithAuth("/automations");
  const data = (await handleResponse(response)) as { items: Automation[] };
  return data.items ?? [];
}

export async function getAutomation(id: string): Promise<Automation> {
  const response = await fetchWithAuth(`/automations/${id}`);
  return (await handleResponse(response)) as Automation;
}

export type AutomationDraftResponse = {
  draft: AutomationCreateInput;
  source: string;
  needs_confirmation: boolean;
  explanation: string;
  warnings: string[];
  matched_trigger: TriggerType | null;
  matched_account: ConnectedAccount | null;
};

export async function draftAutomation(
  prompt: string,
  timezone = "UTC",
): Promise<AutomationDraftResponse> {
  const response = await fetchWithAuth("/automations/draft", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, timezone }),
  });
  return (await handleResponse(response)) as AutomationDraftResponse;
}

export async function createAutomation(input: AutomationCreateInput): Promise<Automation> {
  const response = await fetchWithAuth("/automations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return (await handleResponse(response)) as Automation;
}

export async function updateAutomation(
  id: string,
  input: AutomationUpdateInput,
): Promise<Automation> {
  const response = await fetchWithAuth(`/automations/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return (await handleResponse(response)) as Automation;
}

export async function confirmAutomation(id: string): Promise<Automation> {
  const response = await fetchWithAuth(`/automations/${id}/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  return (await handleResponse(response)) as Automation;
}

export async function pauseAutomation(id: string): Promise<Automation> {
  const response = await fetchWithAuth(`/automations/${id}/pause`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  });
  return (await handleResponse(response)) as Automation;
}

export async function resumeAutomation(id: string): Promise<Automation> {
  const response = await fetchWithAuth(`/automations/${id}/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  });
  return (await handleResponse(response)) as Automation;
}

export async function deleteAutomation(id: string): Promise<void> {
  await fetchWithAuth(`/automations/${id}`, { method: "DELETE" });
}

export async function runAutomationNow(
  id: string,
  triggerSource: "manual" = "manual",
): Promise<AutomationRun> {
  const response = await fetchWithAuth(`/automations/${id}/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ trigger_source: triggerSource }),
  });
  return (await handleResponse(response)) as AutomationRun;
}

export async function listAutomationRuns(
  automationId: string,
): Promise<AutomationRun[]> {
  const response = await fetchWithAuth(`/automations/${automationId}/runs`);
  const data = (await handleResponse(response)) as { items: AutomationRun[] };
  return data.items ?? [];
}

export async function listTriggerTypes(
  params?: {
    toolkitSlugs?: string[];
    toolkitVersions?: string;
    cursor?: string;
    limit?: number;
  },
): Promise<{
  items: TriggerType[];
  nextCursor: string | null;
  currentPage: number;
  totalItems: number;
  totalPages: number;
}> {
  const search = new URLSearchParams();
  if (params?.toolkitSlugs?.length)
    search.set("toolkit_slugs", params.toolkitSlugs.join(","));
  if (params?.toolkitVersions) search.set("toolkit_versions", params.toolkitVersions);
  if (params?.cursor) search.set("cursor", params.cursor);
  if (params?.limit) search.set("limit", String(params.limit));
  const response = await fetchWithAuth(`/automations/triggers/catalog?${search}`);
  const data = (await handleResponse(response)) as {
    items: TriggerType[];
    next_cursor: string | null;
    current_page: number;
    total_items: number;
    total_pages: number;
  };
  return {
    items: data.items ?? [],
    nextCursor: data.next_cursor ?? null,
    currentPage: data.current_page ?? 1,
    totalItems: data.total_items ?? 0,
    totalPages: data.total_pages ?? 1,
  };
}

export async function getTriggerType(slug: string): Promise<TriggerType> {
  const response = await fetchWithAuth(`/automations/triggers/${slug}`);
  return (await handleResponse(response)) as TriggerType;
}

export async function listConnectedAccounts(
  params?: {
    toolkitSlugs?: string[];
    statuses?: string[];
    cursor?: string;
    limit?: number;
  },
): Promise<ConnectedAccount[]> {
  const search = new URLSearchParams();
  if (params?.toolkitSlugs?.length)
    search.set("toolkit_slugs", params.toolkitSlugs.join(","));
  if (params?.statuses?.length) search.set("statuses", params.statuses.join(","));
  if (params?.cursor) search.set("cursor", params.cursor);
  if (params?.limit) search.set("limit", String(params.limit));
  const response = await fetchWithAuth(
    `/automations/connected-accounts?${search}`,
  );
  const data = (await handleResponse(response)) as ConnectedAccount[];
  return data ?? [];
}

export async function listActiveTriggers(): Promise<TriggerInstance[]> {
  const response = await fetchWithAuth("/automations/active-triggers");
  const data = (await handleResponse(response)) as TriggerInstance[];
  return data ?? [];
}

export async function getWebhookSubscription(): Promise<WebhookSubscription | null> {
  const response = await fetchWithAuth("/automations/webhook-subscription");
  if (response.status === 404) return null;
  return (await handleResponse(response)) as WebhookSubscription;
}

export async function setWebhookSubscription(
  webhookUrl: string,
  enabledEvents?: string[],
): Promise<WebhookSubscription> {
  const response = await fetchWithAuth("/automations/webhook-subscription", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ webhook_url: webhookUrl, enabled_events: enabledEvents }),
  });
  return (await handleResponse(response)) as WebhookSubscription;
}

export type TargetConversation = {
  id: string;
  label: string;
};

export async function listTargetConversations(
  product: AutomationTargetProduct,
): Promise<TargetConversation[]> {
  if (product === "deepspace") {
    const response = await fetchWithAuth("/deepspace/chats?limit=50");
    const data = (await handleResponse(response)) as {
      items?: Array<{ id: string; title?: string | null }>;
    };
    return (data.items ?? []).map((item) => ({
      id: item.id,
      label: item.title?.trim() || "Untitled DeepSpace conversation",
    }));
  }
  if (product === "aevora") {
    const response = await fetchWithAuth("/voice/aevora/sessions");
    const data = (await handleResponse(response)) as {
      items?: Array<{ session_id: string; title?: string | null }>;
    };
    return (data.items ?? []).map((item) => ({
      id: item.session_id,
      label: item.title?.trim() || "Untitled Aevora session",
    }));
  }
  const response = await fetchWithAuth("/chats?limit=50");
  const data = (await handleResponse(response)) as {
    items?: Array<{ id: string; title?: string | null }>;
  };
  return (data.items ?? []).map((item) => ({
    id: item.id,
    label: item.title?.trim() || "Untitled Query conversation",
  }));
}

export async function deleteWebhookSubscription(): Promise<void> {
  await fetchWithAuth("/automations/webhook-subscription", { method: "DELETE" });
}
