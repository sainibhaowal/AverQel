import type { ReactNode } from "react";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";

const fetchWithAuthMock = vi.fn();

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
}));

vi.mock("@/components/ui/AverQelDialogHost", () => ({
  averqelConfirm: vi.fn().mockResolvedValue(true),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    prefetch,
    title,
  }: {
    href: string;
    children: ReactNode;
    prefetch?: boolean;
    title?: string;
  }) => (
    <a
      href={href}
      title={title}
      data-prefetch={prefetch === undefined ? "default" : String(prefetch)}
    >
      {children}
    </a>
  ),
}));

import AutomationsPage from "@/app/dashboard/automations/page";

describe("automations page", () => {
  beforeEach(() => {
    fetchWithAuthMock.mockReset();
    fetchWithAuthMock.mockImplementation((path: string) => {
      if (path.startsWith("/deepspace/chats")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            items: [{ id: "ds-conversation-1", title: "Research chat" }],
            total: 1,
          }),
        });
      }
      if (path.startsWith("/voice/aevora/sessions")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            items: [{ session_id: "ae-session-1", title: "Morning session" }],
          }),
        });
      }
      if (path.startsWith("/chats")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            items: [{ id: "q-conversation-1", title: "Query chat" }],
            total: 1,
          }),
        });
      }
      if (path === "/automations") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ items: [] }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({}) });
    });
  });

  it("renders an empty state", async () => {
    render(<AutomationsPage />);

    await waitFor(() =>
      expect(screen.getByText(/no automations yet/i)).toBeInTheDocument(),
    );
    expect(
      screen.getByRole("button", { name: /create automation/i }),
    ).toBeInTheDocument();
  });

  it("does not prefetch DeepSpace CSS for automation session links", async () => {
    fetchWithAuthMock.mockImplementation((path: string) => {
      if (path === "/automations") {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            items: [
              {
                id: "automation-1",
                tenant_id: "tenant-1",
                user_id: "user-1",
                name: "Research briefing",
                description: null,
                trigger_kind: "time",
                cadence: "daily",
                interval_seconds: null,
                timezone: "UTC",
                run_time: "08:00",
                weekday: null,
                target_product: "deepspace",
                target_prompt: "Review the research session",
                target_conversation_id: "conversation-1",
                status: "active",
                confirmation_state: "confirmed",
                confirmed_at: null,
                next_run_at: null,
                last_run_at: null,
                metadata_json: {},
                created_at: "2026-01-01T00:00:00Z",
                updated_at: "2026-01-01T00:00:00Z",
              },
            ],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ items: [] }) });
    });

    render(<AutomationsPage />);

    await waitFor(() => expect(fetchWithAuthMock).toHaveBeenCalledWith("/automations"));
    const sessionLink = await screen.findByTitle("Open dedicated DeepSpace session");
    expect(sessionLink).toHaveAttribute("data-prefetch", "false");
    expect(sessionLink).toHaveAttribute(
      "href",
      "/dashboard/deepspace?conversation=conversation-1",
    );
  });

  it("opens the create automation dialog", async () => {
    render(<AutomationsPage />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /create automation/i })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /create automation/i }));

    await waitFor(() =>
      expect(screen.getByRole("dialog")).toBeInTheDocument(),
    );
    expect(screen.getByPlaceholderText("Automation name")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /time schedule/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /composio event/i }),
    ).toBeInTheDocument();
  });

  it("shows a DeepSpace conversation picker when DeepSpace is targeted", async () => {
    render(<AutomationsPage />);

    expect(await screen.findByText(/no automations yet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /create automation/i }));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /^deepspace$/i }));

    // DeepSpace gets a dedicated session by default and existing conversations
    // remain available as an explicit picker option.
    const picker = await screen.findByRole("button", {
      name: /auto-create dedicated deepspace session/i,
    });
    fireEvent.click(picker);
    expect(await screen.findByRole("option", { name: "Research chat" })).toBeInTheDocument();
    expect(fetchWithAuthMock).toHaveBeenCalledWith(
      expect.stringContaining("/deepspace/chats"),
    );
  });

  it("shows an Aevora session picker when Aevora is targeted", async () => {
    render(<AutomationsPage />);

    expect(await screen.findByText(/no automations yet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /create automation/i }));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /^aevora$/i }));

    const picker = await screen.findByRole("button", {
      name: /select an aevora session/i,
    });
    fireEvent.click(picker);
    expect(await screen.findByText("Morning session")).toBeInTheDocument();
    expect(fetchWithAuthMock).toHaveBeenCalledWith(
      expect.stringContaining("/voice/aevora/sessions"),
    );
  });
});
