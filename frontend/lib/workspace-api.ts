import { fetchWithAuth } from "@/lib/api";

export type TodoStatus = "pending" | "in_progress" | "completed" | "archived";
export type TodoPriority = "low" | "medium" | "high" | "urgent";

export interface WorkspaceSubtask {
  id: string;
  title: string;
  completed: boolean;
}

export interface WorkspaceTodoItem {
  id: string;
  title: string;
  description?: string | null;
  status: TodoStatus;
  priority: TodoPriority;
  due_at?: string | null;
  project?: string | null;
  tags: string[];
  subtasks: WorkspaceSubtask[];
  source: string;
  source_ref?: string | null;
  completed_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface WorkspaceTodoListResponse {
  items: WorkspaceTodoItem[];
  counts: {
    total: number;
    pending: number;
    in_progress: number;
    completed: number;
  };
}

export interface WorkspaceMemoryItem {
  id: string;
  key: string;
  value: string;
  scope: string;
  tags: string[];
  importance_score: number;
  confidence_score?: number;
  status?: string;
  source?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface WorkspaceMemoryPreferences {
  automatic_capture_enabled: boolean;
  review_inferred_memories: boolean;
  memory_retrieval_enabled: boolean;
}

export interface WorkspacePersonaItem {
  id: string;
  kind: "persona" | "playbook";
  name: string;
  description?: string | null;
  system_instructions: string;
  steps: string[];
  default_mode: "deepspace" | "aevora" | "both";
  is_active?: boolean;
  is_builtin?: boolean;
  created_at?: string | null;
}

export interface WorkspacePinItem {
  id: string;
  source_surface: "deepspace" | "query" | "aevora";
  conversation_id?: string | null;
  message_id?: string | null;
  title: string;
  excerpt: string;
  tags: string[];
  metadata?: Record<string, unknown>;
  created_at?: string | null;
}

export interface DailyBriefingResponse {
  generated_at: string;
  greeting: string;
  summary: string;
  stats: {
    open_todos: number;
    overdue_todos: number;
    due_today_todos: number;
    unread_notifications: number;
    active_schedules: number;
    pinned_items: number;
    recent_emails?: number;
    upcoming_events?: number;
  };
  overdue_todos: WorkspaceTodoItem[];
  due_today_todos: WorkspaceTodoItem[];
  top_todos: WorkspaceTodoItem[];
  unread_notifications: Array<{
    id: string;
    title: string;
    message: string;
    event_domain: string;
    count?: number;
    created_at?: string | null;
  }>;
  active_schedules: Array<{
    id: string;
    name: string;
    next_run_at?: string | null;
  }>;
  recent_pins: WorkspacePinItem[];
  recent_emails?: Array<{
    id: string;
    subject: string;
    from: string;
    snippet: string;
    date: string;
  }>;
  upcoming_events?: Array<{
    id: string;
    summary: string;
    start: string;
    end: string;
    location: string;
  }>;
  connected_sources: string[];
  active_persona?: WorkspacePersonaItem | null;
}

export interface BriefingScheduleOut {
  id: string;
  name: string;
  kind: string;
  interval_minutes: number;
  status: "active" | "paused";
  next_run_at: string | null;
  last_run_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(text || `Request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export const workspaceApi = {
  // Todos
  async listTodos(params?: { status?: string; priority?: string; search?: string }) {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.priority) qs.set("priority", params.priority);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return parseJson<WorkspaceTodoListResponse>(
      await fetchWithAuth(`/api/v1/workspace/todos${suffix}`),
    );
  },
  async createTodo(payload: {
    title: string;
    description?: string;
    priority?: TodoPriority;
    due_at?: string | null;
    project?: string;
    tags?: string[];
    subtasks?: WorkspaceSubtask[];
  }) {
    return parseJson<WorkspaceTodoItem>(
      await fetchWithAuth("/api/v1/workspace/todos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async updateTodo(
    todoId: string,
    payload: Partial<{
      title: string;
      description: string | null;
      status: TodoStatus;
      priority: TodoPriority;
      due_at: string | null;
      project: string | null;
      tags: string[];
      subtasks: WorkspaceSubtask[];
    }>,
  ) {
    return parseJson<WorkspaceTodoItem>(
      await fetchWithAuth(`/api/v1/workspace/todos/${encodeURIComponent(todoId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async deleteTodo(todoId: string) {
    return parseJson<{ deleted: boolean; id: string }>(
      await fetchWithAuth(`/api/v1/workspace/todos/${encodeURIComponent(todoId)}`, {
        method: "DELETE",
      }),
    );
  },

  // Daily Briefing
  async getBriefing() {
    return parseJson<DailyBriefingResponse>(await fetchWithAuth("/api/v1/workspace/briefing"));
  },
  async getBriefingSummary() {
    return parseJson<DailyBriefingResponse>(
      await fetchWithAuth("/api/v1/workspace/briefing/summary"),
    );
  },
  async getBriefingSchedule() {
    return parseJson<BriefingScheduleOut | null>(
      await fetchWithAuth("/api/v1/workspace/briefing/schedule"),
    );
  },
  async createBriefingSchedule(payload: {
    name?: string;
    interval_minutes?: number;
    enabled?: boolean;
  }) {
    return parseJson<BriefingScheduleOut>(
      await fetchWithAuth("/api/v1/workspace/briefing/schedule", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async updateBriefingSchedule(payload: {
    name?: string;
    interval_minutes?: number;
    status?: "active" | "paused";
  }) {
    return parseJson<BriefingScheduleOut>(
      await fetchWithAuth("/api/v1/workspace/briefing/schedule", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async deleteBriefingSchedule() {
    const response = await fetchWithAuth("/api/v1/workspace/briefing/schedule", {
      method: "DELETE",
    });
    if (response.status === 204) return { deleted: true };
    return parseJson<{ deleted: boolean }>(response);
  },

  // Memory
  async listMemories(params?: { search?: string; scope?: string }) {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.scope) qs.set("scope", params.scope);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return parseJson<{ items: WorkspaceMemoryItem[]; preferences: WorkspaceMemoryPreferences }>(
      await fetchWithAuth(`/api/v1/workspace/memory${suffix}`),
    );
  },
  async createMemory(payload: {
    key: string;
    value: string;
    scope?: "user" | "session";
    tags?: string[];
    importance_score?: number;
  }) {
    return parseJson<WorkspaceMemoryItem>(
      await fetchWithAuth("/api/v1/workspace/memory", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async updateMemory(
    memoryId: string,
    payload: Partial<{ value: string; tags: string[]; importance_score: number }>,
  ) {
    return parseJson<WorkspaceMemoryItem>(
      await fetchWithAuth(`/api/v1/workspace/memory/${encodeURIComponent(memoryId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async deleteMemory(memoryId: string) {
    return parseJson<{ deleted: boolean; id: string }>(
      await fetchWithAuth(`/api/v1/workspace/memory/${encodeURIComponent(memoryId)}`, {
        method: "DELETE",
      }),
    );
  },
  async updateMemoryPreferences(payload: Partial<WorkspaceMemoryPreferences>) {
    return parseJson<WorkspaceMemoryPreferences>(
      await fetchWithAuth("/api/v1/workspace/memory/preferences", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },

  // Inbox & Calendar
  async getInbox(limit = 15) {
    return parseJson<{
      connected: boolean;
      servers: Array<{ id: string; name: string }>;
      messages: Array<Record<string, unknown>>;
      message?: string;
      error?: string;
    }>(await fetchWithAuth(`/api/v1/workspace/inbox?limit=${limit}`));
  },
  async createEmailDraft(payload: { to: string; subject: string; body: string }) {
    return parseJson<{ created: boolean; message?: string; error?: string }>(
      await fetchWithAuth("/api/v1/workspace/inbox/draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async emailToTodo(payload: {
    subject: string;
    sender?: string;
    snippet?: string;
    message_id?: string;
    priority?: TodoPriority;
  }) {
    return parseJson<WorkspaceTodoItem>(
      await fetchWithAuth("/api/v1/workspace/inbox/to-todo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async getCalendar(limit = 15) {
    return parseJson<{
      connected: boolean;
      servers: Array<{ id: string; name: string }>;
      events: Array<Record<string, unknown>>;
      message?: string;
      error?: string;
    }>(await fetchWithAuth(`/api/v1/workspace/calendar?limit=${limit}`));
  },

  // Personas & Playbooks
  async listPersonas(kind?: "persona" | "playbook") {
    const suffix = kind ? `?kind=${kind}` : "";
    return parseJson<{
      items: WorkspacePersonaItem[];
      active_persona: WorkspacePersonaItem | null;
    }>(await fetchWithAuth(`/api/v1/workspace/personas${suffix}`));
  },
  async createPersona(payload: {
    kind: "persona" | "playbook";
    name: string;
    description?: string;
    system_instructions: string;
    steps?: string[];
    default_mode?: "deepspace" | "aevora" | "both";
    is_active?: boolean;
  }) {
    return parseJson<WorkspacePersonaItem>(
      await fetchWithAuth("/api/v1/workspace/personas", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async activatePersona(personaId: string) {
    return parseJson<WorkspacePersonaItem>(
      await fetchWithAuth(`/api/v1/workspace/personas/${encodeURIComponent(personaId)}/activate`, {
        method: "POST",
      }),
    );
  },
  async deletePersona(personaId: string) {
    return parseJson<{ deleted: boolean; id: string }>(
      await fetchWithAuth(`/api/v1/workspace/personas/${encodeURIComponent(personaId)}`, {
        method: "DELETE",
      }),
    );
  },

  // Pins
  async listPins(params?: { surface?: string; search?: string }) {
    const qs = new URLSearchParams();
    if (params?.surface) qs.set("surface", params.surface);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return parseJson<{ items: WorkspacePinItem[] }>(
      await fetchWithAuth(`/api/v1/workspace/pins${suffix}`),
    );
  },
  async createPin(payload: {
    source_surface: "deepspace" | "query" | "aevora";
    conversation_id?: string;
    message_id?: string;
    title: string;
    excerpt: string;
    tags?: string[];
  }) {
    return parseJson<WorkspacePinItem>(
      await fetchWithAuth("/api/v1/workspace/pins", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
  },
  async deletePin(pinId: string) {
    return parseJson<{ deleted: boolean; id: string }>(
      await fetchWithAuth(`/api/v1/workspace/pins/${encodeURIComponent(pinId)}`, {
        method: "DELETE",
      }),
    );
  },
};
