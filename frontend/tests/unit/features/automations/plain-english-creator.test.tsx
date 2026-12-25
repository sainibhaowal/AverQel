import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  listAutomations: vi.fn(),
  draftAutomation: vi.fn(),
  createAutomation: vi.fn(),
  confirmAutomation: vi.fn(),
  listTriggerTypes: vi.fn(),
  listConnectedAccounts: vi.fn(),
  listTargetConversations: vi.fn(),
  listAutomationRuns: vi.fn(),
}));

vi.mock("@/lib/api/automations-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api/automations-api")>(
    "@/lib/api/automations-api",
  );
  return {
    ...actual,
    listAutomations: apiMocks.listAutomations,
    draftAutomation: apiMocks.draftAutomation,
    createAutomation: apiMocks.createAutomation,
    confirmAutomation: apiMocks.confirmAutomation,
    listTriggerTypes: apiMocks.listTriggerTypes,
    listConnectedAccounts: apiMocks.listConnectedAccounts,
    listTargetConversations: apiMocks.listTargetConversations,
    listAutomationRuns: apiMocks.listAutomationRuns,
  };
});

vi.mock("react-hot-toast", () => ({
  default: {
    success: vi.fn(),
    error: vi.fn(),
  },
}));

vi.mock("@/components/ui/AverQelDialogHost", () => ({
  averqelConfirm: vi.fn().mockResolvedValue(true),
}));

import AutomationsPage from "@/app/dashboard/automations/page";

describe("AutomationsPage plain-English creator", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.listAutomations.mockResolvedValue([]);
    apiMocks.listTriggerTypes.mockResolvedValue({
      items: [],
      nextCursor: null,
      currentPage: 1,
      totalItems: 0,
      totalPages: 1,
    });
    apiMocks.listConnectedAccounts.mockResolvedValue([]);
    apiMocks.listTargetConversations.mockResolvedValue([]);
    apiMocks.listAutomationRuns.mockResolvedValue([]);
  });

  it("does not render a full-screen click-blocking overlay when the dialog is closed", async () => {
    const { container } = render(<AutomationsPage />);
    await screen.findByLabelText("Describe an automation in plain English");
    expect(container.querySelector(".fixed.inset-0")).toBeNull();
  });

  it("loads automation run histories in parallel instead of sequentially", async () => {
    const makeAutomation = (id: string, name: string) => ({
      id,
      tenant_id: "t1",
      user_id: "u1",
      name,
      description: null,
      trigger_kind: "time" as const,
      cadence: "daily" as const,
      interval_seconds: null,
      timezone: "UTC",
      run_time: "09:00",
      weekday: null,
      target_product: "query" as const,
      target_prompt: "Test prompt",
      target_conversation_id: null,
      status: "active" as const,
      confirmation_state: "none",
      confirmed_at: null,
      next_run_at: null,
      last_run_at: null,
      metadata_json: {},
      created_at: "2026-12-20T00:00:00Z",
      updated_at: "2026-12-20T00:00:00Z",
    });

    apiMocks.listAutomations.mockResolvedValue([
      makeAutomation("a1", "First"),
      makeAutomation("a2", "Second"),
    ]);
    let resolveFirst!: (v: unknown[]) => void;
    apiMocks.listAutomationRuns.mockImplementation((id: string) => {
      if (id === "a1") {
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      }
      return Promise.resolve([]);
    });

    render(<AutomationsPage />);

    await waitFor(() => {
      expect(apiMocks.listAutomationRuns).toHaveBeenCalledWith("a1");
      expect(apiMocks.listAutomationRuns).toHaveBeenCalledWith("a2");
    });
    resolveFirst([]);
  });

  it("drafts an event automation from plain English and opens the dialog for review", async () => {
    apiMocks.draftAutomation.mockResolvedValue({
      draft: {
        name: "Gmail: Summarize it in DeepSpace",
        description: "Every time I get an email from boss@acme.com, summarize it in DeepSpace",
        trigger_kind: "event",
        timezone: "UTC",
        target_product: "deepspace",
        target_prompt: "Summarize it in DeepSpace",
        trigger_slug: "GMAIL_NEW_GMAIL_MESSAGE",
        connected_account_id: undefined,
        event_filter: {
          match: "all",
          rules: [{ field: "sender", operator: "contains", value: "boss@acme.com" }],
        },
      },
      source: "deterministic",
      needs_confirmation: true,
      explanation:
        "Drafted an event automation triggered by GMAIL_NEW_GMAIL_MESSAGE (gmail) targeting deepspace.",
      warnings: ["No connected 'gmail' account was found."],
      matched_trigger: null,
      matched_account: null,
    });

    render(<AutomationsPage />);

    const input = await screen.findByLabelText("Describe an automation in plain English");
    fireEvent.change(input, {
      target: {
        value: "Every time I get an email from boss@acme.com, summarize it in DeepSpace",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Draft with AI/i }));

    await waitFor(() => {
      expect(apiMocks.draftAutomation).toHaveBeenCalledWith(
        "Every time I get an email from boss@acme.com, summarize it in DeepSpace",
        expect.any(String),
      );
    });

    const notice = await screen.findByTestId("automation-draft-notice");
    expect(notice).toHaveTextContent("GMAIL_NEW_GMAIL_MESSAGE");
    expect(notice).toHaveTextContent("No connected 'gmail' account was found.");
    expect(notice).toHaveTextContent("Awaiting confirmation");
    expect(screen.getByDisplayValue("Gmail: Summarize it in DeepSpace")).toBeInTheDocument();
    expect(apiMocks.createAutomation).not.toHaveBeenCalled();
    expect(apiMocks.confirmAutomation).not.toHaveBeenCalled();
  });
});
