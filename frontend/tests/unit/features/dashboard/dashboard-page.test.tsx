import type { ReactNode } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import DashboardPage from "@/app/dashboard/page";

type RealtimeEvent = { type?: string; resource: string };

const state = vi.hoisted(() => ({
  roles: ["user"] as string[],
  theme: "dark" as "dark" | "light",
  failOverview: false,
  failBriefing: false,
  failMCP: false,
  operationalMode: "populated" as "populated" | "empty" | "invalid",
  intervalCallback: null as null | (() => void),
  realtimeCallback: null as null | ((event: RealtimeEvent) => void),
  realtimeState: "connected" as "connected" | "connecting" | "disconnected" | "reconnecting",
}));

const fetchWithAuthMock = vi.hoisted(() => vi.fn());
const workspaceApiMock = vi.hoisted(() => ({
  listTodos: vi.fn(),
  getBriefingSummary: vi.fn(),
  getBriefing: vi.fn(),
  listMemories: vi.fn(),
  getInbox: vi.fn(),
  getCalendar: vi.fn(),
  listPersonas: vi.fn(),
  listPins: vi.fn(),
}));

const overviewFixture = {
  stats: {
    total_documents: 3,
    total_queries: 7,
    storage_used_bytes: 2048,
    active_jobs: 1,
  },
  document_breakdown: {
    indexed: 2,
    processing: 1,
    failed: 0,
    queued: 0,
    quarantined: 0,
  },
  recent_documents: [],
  provider_runtimes: [],
  collections: [
    {
      collection_id: "col-1",
      name: "Research",
      document_count: 2,
      updated_at: "2026-12-16T10:00:00Z",
    },
  ],
  collections_total: 4,
  recent_activity: [],
  activity_trend: [],
  provider_trend: [],
};

const capabilitiesFixture = {
  ocr_enabled: true,
  vision_enabled: false,
  research_enabled: true,
  browser_renderer_enabled: false,
  sandbox_enabled: false,
  voice_enabled: true,
  voice_webrtc_available: false,
  voice_local_stt_available: true,
  voice_local_tts_available: false,
  voice_provider_configured: false,
};

const briefingFixture = {
  generated_at: "2026-12-17T08:00:00Z",
  greeting: "Good morning",
  summary: "Two tasks need attention.",
  stats: {
    open_todos: 2,
    overdue_todos: 1,
    due_today_todos: 1,
    unread_notifications: 2,
    active_schedules: 1,
    pinned_items: 2,
  },
  overdue_todos: [],
  due_today_todos: [],
  top_todos: [
    {
      id: "todo-1",
      title: "Finish audit",
      status: "pending",
      priority: "high",
      tags: [],
      subtasks: [],
      source: "deepspace",
    },
  ],
  unread_notifications: [],
  active_schedules: [],
  recent_pins: [],
  connected_sources: ["Gmail"],
  active_persona: {
    id: "persona-1",
    kind: "persona",
    name: "Executive Assistant",
    system_instructions: "Be concise.",
    steps: [],
    default_mode: "both",
  },
};

const todosFixture = {
  items: [],
  counts: { total: 4, pending: 2, in_progress: 1, completed: 1, archived: 0 },
};

const memoriesFixture = {
  items: [
    {
      id: "mem-1",
      key: "stack",
      value: "FastAPI",
      scope: "user",
      tags: [],
      importance_score: 0.8,
    },
    {
      id: "mem-2",
      key: "timezone",
      value: "UTC",
      scope: "user",
      tags: [],
      importance_score: 0.5,
    },
  ],
  preferences: {
    automatic_capture_enabled: false,
    review_inferred_memories: false,
    memory_retrieval_enabled: true,
  },
};

const inboxFixture = {
  connected: true,
  servers: [{ id: "mcp-mail", name: "Gmail" }],
  messages: [{ id: "msg-1", subject: "Weekly report" }],
};

const calendarFixture = {
  connected: true,
  servers: [{ id: "mcp-cal", name: "Google Calendar" }],
  events: [{ id: "evt-1", summary: "Standup" }],
};

const personasFixture = {
  items: [
    {
      id: "persona-1",
      kind: "persona",
      name: "Executive Assistant",
      system_instructions: "Be concise.",
      steps: [],
      default_mode: "both",
      is_active: true,
    },
  ],
  active_persona: {
    id: "persona-1",
    kind: "persona",
    name: "Executive Assistant",
    system_instructions: "Be concise.",
    steps: [],
    default_mode: "both",
  },
};

const pinsFixture = {
  items: [{ id: "pin-1", source_surface: "deepspace", title: "Architecture", excerpt: "Notes", tags: [] }],
};

const applicationNotifications = [
  {
    id: "n-1",
    title: "Storage warning",
    message: "Approaching plan limit",
    created_at: "2026-12-17T09:00:00Z",
    read_at: null,
  },
  {
    id: "n-2",
    title: "Query completed",
    message: "Your query finished",
    created_at: "2026-12-16T09:00:00Z",
    read_at: "2026-12-16T10:00:00Z",
  },
];

const collectionNotifications = [
  {
    id: "c-1",
    collection_name: "Research",
    event_type: "document_added",
    message: "A new document was added",
    created_at: "2026-12-17T08:00:00Z",
    read_at: null,
  },
];

const mcpConnections = [
  {
    id: "mcp-1",
    name: "Gmail",
    transport: "streamable_http",
    enabled: true,
    account_identity: {},
    catalog_revision: 1,
    status: "connected",
    reconnect_attempts: 0,
  },
  {
    id: "mcp-2",
    name: "Notion",
    transport: "streamable_http",
    enabled: false,
    account_identity: {},
    catalog_revision: 1,
    status: "disconnected",
    reconnect_attempts: 0,
  },
];

function okJson(body: unknown) {
  return {
    ok: true,
    status: 200,
    json: async () => body,
  };
}

function operationalPayload() {
  if (state.operationalMode === "empty") {
    return {
      sample_size: 0,
      failure_rate: 0,
      p50_latency_ms: null,
      p95_latency_ms: null,
      providers: [],
    };
  }
  if (state.operationalMode === "invalid") {
    return { sample_size: -1, providers: [] };
  }
  return {
    sample_size: 4,
    failure_rate: 0.25,
    p50_latency_ms: 420,
    p95_latency_ms: 980,
    providers: [
      {
        provider: "openai:gpt-4.1",
        sample_size: 4,
        failure_rate: 0.25,
        p50_latency_ms: 420,
        p95_latency_ms: 980,
      },
    ],
  };
}

function installDefaults() {
  fetchWithAuthMock.mockReset();
  fetchWithAuthMock.mockImplementation(async (endpoint: string) => {
    if (endpoint === "/dashboard/overview") {
      if (state.failOverview) return { ok: false, status: 503, json: async () => ({}) };
      return okJson(overviewFixture);
    }
    if (endpoint === "/capabilities") return okJson(capabilitiesFixture);
    if (endpoint === "/storage/current") return okJson({ total_bytes: 2048 });
    if (endpoint === "/mcp/servers") {
      if (state.failMCP) return { ok: false, status: 503, json: async () => ({}) };
      return okJson(mcpConnections);
    }
    if (endpoint === "/plans/current") {
      return okJson({
        current_plan: { name: "Pro", storage_limit_bytes: 1024 },
        usage: { total_bytes: 512 },
      });
    }
    if (endpoint === "/deepspace/chats/operational-summary") {
      return okJson(operationalPayload());
    }
    if (endpoint === "/notifications?limit=100&offset=0") return okJson(applicationNotifications);
    if (endpoint === "/collections/notifications?offset=0") {
      return okJson(collectionNotifications);
    }
    throw new Error(`Unexpected endpoint in dashboard test: ${endpoint}`);
  });

  Object.values(workspaceApiMock).forEach((mock) => mock.mockReset());
  workspaceApiMock.listTodos.mockResolvedValue(todosFixture);
  workspaceApiMock.getBriefingSummary.mockImplementation(async () => {
    if (state.failBriefing) throw new Error("briefing unavailable");
    return briefingFixture;
  });
  workspaceApiMock.getBriefing.mockResolvedValue(briefingFixture);
  workspaceApiMock.listMemories.mockResolvedValue(memoriesFixture);
  workspaceApiMock.getInbox.mockResolvedValue(inboxFixture);
  workspaceApiMock.getCalendar.mockResolvedValue(calendarFixture);
  workspaceApiMock.listPersonas.mockResolvedValue(personasFixture);
  workspaceApiMock.listPins.mockResolvedValue(pinsFixture);
}

beforeEach(() => {
  state.roles = ["user"];
  state.theme = "dark";
  state.failOverview = false;
  state.failBriefing = false;
  state.failMCP = false;
  state.operationalMode = "populated";
  state.intervalCallback = null;
  state.realtimeCallback = null;
  state.realtimeState = "connected";
  installDefaults();
});

afterEach(() => {
  cleanup();
});

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    prefetch,
    ...props
  }: {
    href: string;
    children: ReactNode;
    prefetch?: boolean;
  }) => {
    void prefetch;
    return (
      <a href={href} {...props}>
        {children}
      </a>
    );
  },
}));

vi.mock("next/image", () => ({
  default: (props: {
    src: string | { src: string };
    alt?: string;
    unoptimized?: boolean;
    priority?: boolean;
    fill?: boolean;
  }) => {
    const { src: imageSource, alt, unoptimized, priority, fill, ...imageProps } = props;
    void unoptimized;
    void priority;
    void fill;
    const src = typeof imageSource === "string" ? imageSource : imageSource.src;
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={src} alt={alt ?? ""} {...imageProps} />;
  },
}));

vi.mock("@/app/context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-1", email: "member@example.test", roles: state.roles },
  }),
}));

vi.mock("@/app/context/ThemeContext", () => ({
  useTheme: () => ({ theme: state.theme, toggleTheme: vi.fn(), setTheme: vi.fn() }),
}));

vi.mock("@/components/dashboard/ParticleAccelerator", () => ({ default: () => null }));

vi.mock("@/components/dashboard/documents/UploadModal", () => ({
  default: ({ isOpen }: { isOpen: boolean }) => (
    <div data-testid="upload-modal" data-open={String(isOpen)} />
  ),
}));

vi.mock("@/hooks/useVisibilityAwareInterval", () => ({
  useVisibilityAwareInterval: (callback: () => void) => {
    state.intervalCallback = callback;
  },
}));

vi.mock("@/lib/realtime", () => ({
  useRealtimeEvents: (callback: (event: RealtimeEvent) => void) => {
    state.realtimeCallback = callback;
    return state.realtimeState;
  },
}));

vi.mock("@/lib/api", () => ({
  fetchWithAuth: fetchWithAuthMock,
}));

vi.mock("@/lib/workspace-api", () => ({
  workspaceApi: workspaceApiMock,
}));

describe("DashboardPage", () => {
  it("wires workspace surfaces and reads the DB-only briefing summary", async () => {
    const { container } = render(<DashboardPage />);

    expect(await screen.findByText("Good morning")).toBeInTheDocument();
    expect(screen.getByText("Two tasks need attention.")).toBeInTheDocument();
    expect(screen.getByText("Finish audit")).toBeInTheDocument();
    expect(workspaceApiMock.getBriefingSummary).toHaveBeenCalledTimes(1);
    expect(workspaceApiMock.getBriefing).not.toHaveBeenCalled();

    const fetchedUrls = fetchWithAuthMock.mock.calls.map(([endpoint]) => String(endpoint));
    expect(fetchedUrls.some((url) => url.endsWith("/workspace/briefing"))).toBe(false);
    expect(fetchedUrls.some((url) => url.endsWith("/workspace/briefing/summary"))).toBe(false);

    const notifications = screen.getByTestId("notifications-summary");
    expect(
      within(notifications).getByText("2 unread · 3 recent notifications"),
    ).toBeInTheDocument();
    expect(within(notifications).getByText("Storage warning")).toBeInTheDocument();
    expect(within(notifications).getByText("Research")).toBeInTheDocument();

    expect(
      screen.getByText("1 connected · 2 saved — enabled connected servers are ready"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("destination-documents")).toHaveTextContent("3 documents");
    expect(screen.getByTestId("destination-collections")).toHaveTextContent("4 collections");
    expect(screen.getByTestId("destination-collections")).toHaveAttribute(
      "href",
      "/dashboard/collections",
    );
    expect(screen.getByTestId("destination-document-organization")).toHaveAttribute(
      "href",
      "/dashboard/documents/organization",
    );
    expect(screen.getByTestId("destination-document-organization")).toHaveTextContent(
      "Available for all roles",
    );
    expect(screen.getByTestId("destination-deepspace")).toHaveTextContent("4 samples · p50 420 ms");

    for (const id of [
      "todos",
      "briefing",
      "memory",
      "inbox-calendar",
      "personas",
      "pins",
      "quick-spotlight",
      "aevora",
    ]) {
      expect(screen.getByTestId(`workspace-card-${id}`)).toBeInTheDocument();
    }
    expect(screen.getByTestId("workspace-card-todos")).toHaveTextContent(
      "3 open · 1 completed · 4 total",
    );
    expect(
      within(screen.getByTestId("workspace-card-quick-spotlight")).getByRole("link"),
    ).toHaveAttribute("href", "/dashboard/quick-ask");
    const aevoraCard = screen.getByTestId("workspace-card-aevora");
    expect(within(aevoraCard).getByRole("link")).toHaveAttribute("href", "/dashboard/aevora");
    expect(aevoraCard).toHaveTextContent("Native Aevora voice pipeline ready · local STT");
    expect(screen.getByTestId("workspace-card-inbox-calendar")).toHaveTextContent(
      "Mail · 1 message · Calendar · 1 event",
    );

    const planUsage = screen.getByTestId("plan-usage");
    expect(planUsage).toHaveTextContent("Pro · 512 Bytes of 1 KB used");
    expect(within(planUsage).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "50");

    const settings = screen.getByTestId("settings-shortcuts");
    for (const href of [
      "/dashboard/settings/profile",
      "/dashboard/settings/security",
      "/dashboard/settings/sessions",
      "/dashboard/settings/privacy",
      "/dashboard/settings/notifications",
      "/dashboard/settings/storage",
      "/dashboard/settings/plan",
      "/dashboard/settings/voice",
      "/dashboard/settings/providers",
    ]) {
      expect(settings.querySelector(`a[href="${href}"]`)).not.toBeNull();
    }

    expect(container.querySelector('a[href="/dashboard/collections/col-1"]')).not.toBeNull();
    expect(screen.getByText("Showing 1 of 4 collections.")).toBeInTheDocument();
    expect(screen.queryByText("Connected", { exact: true })).not.toBeInTheDocument();
    expect(container.textContent).not.toMatch(/LiveKit/i);

    expect(screen.getByTestId("operational-summary")).toHaveTextContent("Provider breakdown");
    expect(screen.getByTestId("operational-summary")).toHaveTextContent("openai");
    expect(screen.getByTestId("operational-summary")).toHaveTextContent("25%");

    const quickActions = screen.getByRole("button", {
      name: /Bring PDFs and text files/,
    });
    expect(screen.getByTestId("upload-modal")).toHaveAttribute("data-open", "false");
    fireEvent.click(quickActions);
    expect(screen.getByTestId("upload-modal")).toHaveAttribute("data-open", "true");

    const activitySection = screen.getByLabelText("Workspace activity and resources");
    for (const action of [
      "Ask a grounded query",
      "Capture a task",
      "Open Daily Briefing",
      "Review MCP connections",
      "Open Quick Spotlight",
      "Review providers",
    ]) {
      expect(within(activitySection).getByText(action)).toBeInTheDocument();
    }
  });

  it("exposes Document Organization and keeps Provider settings role-gated", async () => {
    state.roles = ["feedback_manager"];
    const { container } = render(<DashboardPage />);

    expect(await screen.findByText("Good morning")).toBeInTheDocument();
    expect(screen.getByTestId("destination-document-organization")).toHaveAttribute(
      "href",
      "/dashboard/documents/organization",
    );
    expect(screen.getByTestId("workspace-card-quick-spotlight")).toBeInTheDocument();
    expect(container.querySelector('a[href="/dashboard/settings/providers"]')).toBeNull();
    expect(container.querySelector('a[href="/dashboard/collections/col-1"]')).not.toBeNull();
    expect(screen.queryByText("Review providers")).not.toBeInTheDocument();
  });

  it("isolates resource failures and recovers through per-widget retries", async () => {
    state.failOverview = true;
    state.failBriefing = true;
    state.failMCP = true;
    render(<DashboardPage />);

    expect(
      await screen.findByText("Today’s briefing summary could not be loaded."),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("MCP connection details could not be loaded."),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Dashboard overview could not be refreshed."),
    ).toBeInTheDocument();

    // Unrelated resources still load when other widgets fail.
    expect(screen.getByTestId("plan-usage")).toHaveTextContent("Pro · 512 Bytes of 1 KB used");
    expect(screen.getByTestId("workspace-card-todos")).toHaveTextContent(
      "3 open · 1 completed · 4 total",
    );

    state.failOverview = false;
    state.failBriefing = false;
    state.failMCP = false;

    fireEvent.click(screen.getByRole("button", { name: "Retry dashboard overview" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Retry daily briefing summary" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry MCP connections" }));

    await waitFor(() =>
      expect(screen.getByTestId("hero-stat-documents")).toHaveTextContent("3"),
    );
    expect(await screen.findByText("Good morning")).toBeInTheDocument();
    expect(
      screen.getByText("1 connected · 2 saved — enabled connected servers are ready"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Dashboard overview could not be refreshed."),
    ).not.toBeInTheDocument();
  });

  it("renders an honest empty operational summary and rejects invalid payloads", async () => {
    state.operationalMode = "empty";
    render(<DashboardPage />);

    expect(await screen.findByText("No DeepSpace usage recorded yet")).toBeInTheDocument();
    expect(screen.getByTestId("operational-summary")).not.toHaveTextContent(/p50/i);
    expect(screen.getByTestId("destination-deepspace")).toHaveTextContent(
      "No chat usage recorded yet",
    );
    expect(screen.getByText("Operational endpoint available · no chat usage recorded yet")).toBeInTheDocument();

    cleanup();
    state.operationalMode = "invalid";
    render(<DashboardPage />);

    expect(
      await screen.findByText("DeepSpace operational summary could not be loaded."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("destination-deepspace")).toHaveTextContent(
      "Operational summary unavailable",
    );

    state.operationalMode = "populated";
    fireEvent.click(screen.getByRole("button", { name: "Retry operational summary" }));
    await waitFor(() => expect(screen.getByTestId("operational-summary")).toHaveTextContent("4 samples"));
    expect(screen.getByTestId("operational-summary")).toHaveTextContent("Provider breakdown");
  });

  it("refreshes only system resources on interval and reloads inbox/calendar from realtime", async () => {
    const getUserMedia = vi.fn();
    const originalMediaDevices = Object.getOwnPropertyDescriptor(navigator, "mediaDevices");
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia },
    });

    try {
      render(<DashboardPage />);
      expect(await screen.findByText("Good morning")).toBeInTheDocument();
      expect(getUserMedia).not.toHaveBeenCalled();

      workspaceApiMock.getInbox.mockClear();
      workspaceApiMock.getCalendar.mockClear();
      workspaceApiMock.getBriefingSummary.mockClear();
      workspaceApiMock.getBriefing.mockClear();
      fetchWithAuthMock.mockClear();

      act(() => {
        state.intervalCallback?.();
      });

      await waitFor(() =>
        expect(fetchWithAuthMock).toHaveBeenCalledWith("/dashboard/overview"),
      );
      expect(workspaceApiMock.getInbox).not.toHaveBeenCalled();
      expect(workspaceApiMock.getCalendar).not.toHaveBeenCalled();
      expect(workspaceApiMock.getBriefingSummary).not.toHaveBeenCalled();
      expect(workspaceApiMock.getBriefing).not.toHaveBeenCalled();

      act(() => {
        state.realtimeCallback?.({ type: "event", resource: "mcp" });
      });

      await waitFor(() => expect(workspaceApiMock.getInbox).toHaveBeenCalledTimes(1));
      expect(workspaceApiMock.getCalendar).toHaveBeenCalledTimes(1);
      expect(workspaceApiMock.getBriefingSummary).toHaveBeenCalledTimes(1);
      expect(workspaceApiMock.getBriefing).not.toHaveBeenCalled();
      expect(getUserMedia).not.toHaveBeenCalled();
    } finally {
      if (originalMediaDevices) {
        Object.defineProperty(navigator, "mediaDevices", originalMediaDevices);
      } else {
        Reflect.deleteProperty(navigator, "mediaDevices");
      }
    }
  });
});
