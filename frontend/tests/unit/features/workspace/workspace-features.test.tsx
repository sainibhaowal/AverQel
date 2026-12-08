import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

import { matchesAevoraWakeWord } from "@/lib/wake-word";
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
    expect(matchesAevoraWakeWord("hello world")).toBe(false);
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
});
