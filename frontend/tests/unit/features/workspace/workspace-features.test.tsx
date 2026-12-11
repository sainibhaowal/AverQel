import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import {
  AevoraWakeWordListener,
  extractCommandAfterWakeWord,
  matchesAevoraWakeWord,
} from "@/lib/wake-word";
import AevoraMarkdown from "@/app/dashboard/aevora/_components/Markdown";
import { RoundedSelect } from "@/components/ui/rounded-select";
import { PinMessageButton } from "@/components/ui/pin-message-button";
import { workspaceApi } from "@/lib/workspace-api";
import { repairMismatchedVisualFences } from "@/app/dashboard/query/_lib/visual-fences";
import { isInfographicJsonPayload } from "@/components/markdown/infographicUtils";
import WorkspaceTodosPage from "@/app/dashboard/todos/page";
import DailyBriefingPage from "@/app/dashboard/briefing/page";
import WorkspaceMemoryPage from "@/app/dashboard/memory/page";
import WorkspaceInboxCalendarPage from "@/app/dashboard/inbox/page";
import WorkspacePersonasPage from "@/app/dashboard/personas/page";
import WorkspacePinsPage from "@/app/dashboard/pins/page";
import QuickAskPopupPage from "@/app/dashboard/quick-ask/page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/dashboard/todos",
}));

vi.mock("@/lib/workspace-api", () => ({
  workspaceApi: {
    listTodos: vi.fn(async () => ({
      items: [
        {
          id: "todo-1",
          title: "Review Daily Briefing",
          status: "pending",
          priority: "high",
          tags: [],
          subtasks: [],
          source: "deepspace",
        },
      ],
      counts: { total: 1, pending: 1, in_progress: 0, completed: 0 },
    })),
    createTodo: vi.fn(async () => ({ id: "todo-2" })),
    updateTodo: vi.fn(async () => ({ id: "todo-1", status: "completed" })),
    deleteTodo: vi.fn(async () => ({ deleted: true, id: "todo-1" })),
    getBriefing: vi.fn(async () => ({
      generated_at: "2026-12-08T05:00:00Z",
      greeting: "Daily Workspace Briefing",
      summary: "1 open task, 0 overdue.",
      stats: {
        open_todos: 1,
        overdue_todos: 0,
        due_today_todos: 1,
        unread_notifications: 0,
        active_schedules: 0,
        pinned_items: 1,
      },
      overdue_todos: [],
      due_today_todos: [],
      top_todos: [],
      unread_notifications: [],
      active_schedules: [],
      recent_pins: [],
      connected_sources: [],
      active_persona: null,
    })),
    listMemories: vi.fn(async () => ({
      items: [
        {
          id: "mem-1",
          key: "preferred_stack",
          value: "FastAPI + Next.js",
          scope: "user",
          tags: [],
          importance_score: 0.8,
        },
      ],
      preferences: {
        automatic_capture_enabled: true,
        review_inferred_memories: false,
        memory_retrieval_enabled: true,
      },
    })),
    getInbox: vi.fn(async () => ({
      connected: false,
      servers: [],
      messages: [],
      message: "No Mail MCP server connected.",
    })),
    getCalendar: vi.fn(async () => ({
      connected: false,
      servers: [],
      events: [],
      message: "No Calendar MCP server connected.",
    })),
    listPersonas: vi.fn(async () => ({
      items: [
        {
          id: "preset-executive-assistant",
          kind: "persona",
          name: "Executive Assistant",
          description: "Concise partner",
          system_instructions: "Prioritize tasks.",
          steps: [],
          default_mode: "both",
          is_builtin: true,
        },
      ],
      active_persona: null,
    })),
    listPins: vi.fn(async () => ({
      items: [
        {
          id: "pin-1",
          source_surface: "deepspace",
          title: "Pinned Architecture",
          excerpt: "Tenant isolation verified.",
          tags: [],
        },
      ],
    })),
    createPin: vi.fn(async () => ({
      id: "pin-2",
      source_surface: "deepspace",
      title: "Pinned finding",
      excerpt: "Pinned text",
      tags: [],
    })),
  },
}));

describe("AverQel Workspace features end-to-end UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("matches Aevora wake words accurately", () => {
    expect(matchesAevoraWakeWord("Hey Aevora")).toBe(true);
    expect(matchesAevoraWakeWord("Hi Aevora, what is on my schedule")).toBe(true);
    expect(matchesAevoraWakeWord("Aevora")).toBe(true);
    expect(matchesAevoraWakeWord("hey avora")).toBe(true);
    expect(matchesAevoraWakeWord("okay evora check my todos")).toBe(true);
    expect(matchesAevoraWakeWord("hey Jarvis", ["Jarvis"])).toBe(true);
    expect(matchesAevoraWakeWord("hello world")).toBe(false);
    expect(extractCommandAfterWakeWord("Hey Aevora, what is on my schedule")).toBe(
      "what is on my schedule",
    );
  });

  it("stops AevoraWakeWordListener cleanly on network or audio-capture errors without mic cycling", async () => {
    vi.useFakeTimers();
    const startSpy = vi.fn();
    const stopSpy = vi.fn();
    const captured: {
      rec: {
        onerror: ((err: { error?: string }) => void) | null;
        onend: (() => void) | null;
        start: () => void;
        stop: () => void;
      } | null;
    } = { rec: null };

    class MockSpeechRecognition {
      continuous = false;
      interimResults = false;
      lang = "en-US";
      onresult = null;
      onerror = null;
      onend = null;
      start = startSpy;
      stop = stopSpy;
      constructor() {
        captured.rec = this;
      }
    }

    const win = window as unknown as Record<string, unknown>;
    const prev = win.SpeechRecognition;
    win.SpeechRecognition = MockSpeechRecognition;
    try {
      const onError = vi.fn();
      const listener = new AevoraWakeWordListener({
        onWake: vi.fn(),
        onError,
      });
      expect(listener.start()).toBe(true);
      expect(startSpy).toHaveBeenCalledTimes(1);

      captured.rec?.onerror?.({ error: "network" });
      captured.rec?.onend?.();
      await vi.advanceTimersByTimeAsync(2000);

      expect(onError).toHaveBeenCalledWith("network");
      expect(stopSpy).toHaveBeenCalledTimes(1);
      expect(startSpy).toHaveBeenCalledTimes(1);
    } finally {
      win.SpeechRecognition = prev;
      vi.useRealTimers();
    }
  });

  it("renders Workspace Todos page with persisted items", async () => {
    render(<WorkspaceTodosPage />);
    expect(screen.getByText("Workspace Todos")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("Review Daily Briefing")).toBeTruthy();
    });
  });

  it("renders Proactive Daily Briefing page", async () => {
    render(<DailyBriefingPage />);
    expect(screen.getByText("Proactive Daily Briefing")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("1 open task, 0 overdue.")).toBeTruthy();
    });
  });

  it("renders User Memory Manager page", async () => {
    render(<WorkspaceMemoryPage />);
    expect(screen.getByText("User Memory Manager")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("FastAPI + Next.js")).toBeTruthy();
    });
  });

  it("renders Unified Mail & Calendar page", async () => {
    render(<WorkspaceInboxCalendarPage />);
    expect(screen.getByText("Unified Mail & Calendar")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("No Mail MCP server connected.")).toBeTruthy();
    });
  });

  it("renders Personas & Playbooks page", async () => {
    render(<WorkspacePersonasPage />);
    expect(screen.getByText("Personas & Playbooks")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("Executive Assistant")).toBeTruthy();
    });
  });

  it("renders Pinned Messages & Bookmarks page", async () => {
    render(<WorkspacePinsPage />);
    expect(screen.getByText("Pinned Messages & Bookmarks")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("Pinned Architecture")).toBeTruthy();
    });
  });

  it("renders Quick Spotlight popup modes", () => {
    render(<QuickAskPopupPage />);
    expect(screen.getByText("AverQel Quick Spotlight")).toBeTruthy();
    expect(screen.getByText("Ask DeepSpace")).toBeTruthy();
    expect(screen.getByText("Grounded Query")).toBeTruthy();
    expect(screen.getByText("Quick Todo")).toBeTruthy();
  });

  it("opens RoundedSelect animated menu and selects an option", () => {
    const onChange = vi.fn();
    render(
      <RoundedSelect
        ariaLabel="Task priority"
        value="medium"
        onChange={onChange}
        options={[
          { value: "low", label: "Low" },
          { value: "medium", label: "Medium" },
          { value: "high", label: "High" },
          { value: "urgent", label: "Urgent" },
        ]}
      />,
    );
    const trigger = screen.getByRole("button", { name: "Task priority" });
    fireEvent.click(trigger);
    expect(screen.getByRole("listbox", { name: "Task priority" })).toBeTruthy();
    fireEvent.click(screen.getByRole("option", { name: "Urgent" }));
    expect(onChange).toHaveBeenCalledWith("urgent");
  });

  it("pins a message via PinMessageButton into workspaceApi.createPin", async () => {
    render(
      <PinMessageButton
        surface="deepspace"
        messageId="msg-1"
        excerpt={"# Key Finding\nAll workspace endpoints are tenant-scoped."}
      />,
    );
    const btn = screen.getByRole("button", { name: "Pin to Workspace Pins" });
    fireEvent.click(btn);
    await waitFor(() => {
      expect(workspaceApi.createPin).toHaveBeenCalledWith(
        expect.objectContaining({
          source_surface: "deepspace",
          message_id: "msg-1",
          title: "Key Finding",
        }),
      );
    });
  });

  it("splits inline ```json infographic fences onto their own fenced lines", () => {
    const raw =
      'Here is a ready-to-use infographic in JSON:```json {"title": "LLM Infographic", "type": "infographic"}```';
    const repaired = repairMismatchedVisualFences(raw);
    expect(repaired).toContain("\n\n```json\n");
    expect(repaired).toContain('{"title": "LLM Infographic", "type": "infographic"}');
  });

  it("detects infographic JSON payloads inside ```json blocks", () => {
    expect(
      isInfographicJsonPayload(
        JSON.stringify({
          title: "Generative AI / LLM Infographic",
          type: "infographic",
          layout: "dashboard",
          kpi_dashboard: [{ category: "Adoption", metric: "MAU", value: "12,450" }],
        }),
      ),
    ).toBe(true);
    expect(isInfographicJsonPayload(JSON.stringify({ hello: "world" }))).toBe(false);
  });

  it("renders single-line pipe tables in AevoraMarkdown as proper HTML tables", () => {
    render(
      <AevoraMarkdown
        content={
          "| # | Headline | Source | Key Takeaway | |--------|-------|-------------| | 1 | Gemini 2.0 | Artificial Intelligence News | First-party agentic capabilities |"
        }
      />,
    );
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Gemini 2.0")).toBeInTheDocument();
  });

  it("renders comparison infographic JSON blocks in AevoraMarkdown as visual cards instead of raw JSON", () => {
    const { container } = render(
      <AevoraMarkdown
        content={`\`\`\`json
{
  "title": "2024 AI Trend Overview",
  "layout": "comparison",
  "items": [
    {
      "title": "Reasoning Models",
      "description": "o1, DeepSeek-R1 prioritize accuracy over speed.",
      "value": "Major",
      "icon": "🧠"
    },
    {
      "title": "Inference Cost Drop",
      "description": "Cost per token down >70% YoY.",
      "value": "-70%",
      "icon": "💰"
    }
  ]
}
\`\`\``}
      />,
    );
    expect(container.querySelector("pre")).toBeNull();
    expect(screen.getByText("2024 AI Trend Overview")).toBeInTheDocument();
    expect(screen.getByText("Reasoning Models")).toBeInTheDocument();
  });
});
