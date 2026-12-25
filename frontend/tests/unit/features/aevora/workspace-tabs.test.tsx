import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import AevoraRightWorkspacePane, {
  type AevoraRightTab,
} from "@/app/dashboard/aevora/_components/Workspace";
import { closeBrowserSession, getBrowserSessionState } from "@/lib/api/browser-api";

vi.mock("@/providers/VoiceAssistantContext", () => ({
  useVoiceAssistant: () => null,
}));

vi.mock("@/lib/api/browser-api", () => ({
  listBrowserSites: vi.fn(async () => []),
  revokeBrowserSite: vi.fn(async () => ({ revoked: true, site: "", closed_sessions: 0 })),
  getBrowserSessionState: vi.fn(async () => ({
    active: false,
    session_id: null,
    site: null,
    url: null,
    expires_at: null,
  })),
  fetchBrowserSessionFrame: vi.fn(async () => ({
    blob: new Blob([], { type: "image/png" }),
    url: "",
    title: "",
  })),
  openBrowserSessionUrl: vi.fn(async () => ({
    active: true,
    session_id: "s1",
    site: null,
    url: null,
    expires_at: null,
  })),
  sendBrowserSessionInput: vi.fn(async () => ({ ok: true })),
  closeBrowserSession: vi.fn(async () => ({ closed: true, closed_sessions: 1 })),
}));

vi.mock("@/app/dashboard/aevora/_lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/dashboard/aevora/_lib/api")>();
  return {
    ...actual,
    listAevoraFiles: vi.fn(async () => []),
  };
});

function Harness({ onClose = vi.fn() }: { onClose?: () => void }) {
  const [tab, setTab] = useState<AevoraRightTab>("start");
  return (
    <AevoraRightWorkspacePane
      activeTab={tab}
      width={384}
      onTabChange={setTab}
      onClose={onClose}
      sources={null}
      selectedSourceId={null}
    />
  );
}

describe("AevoraRightWorkspacePane tabs and Start launcher", () => {
  it("closes the Aevora browser session when its workspace tab is closed", async () => {
    vi.mocked(closeBrowserSession).mockClear();
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: /^Browser Full-page/i }));
    expect(await screen.findByLabelText("Enter an HTTPS address")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close Browser tab" }));

    await waitFor(() =>
      expect(closeBrowserSession).toHaveBeenCalledWith({ product: "aevora", conversationId: null }),
    );
    expect(screen.queryByRole("button", { name: "Close Browser tab" })).not.toBeInTheDocument();
    expect(await screen.findByText("Aevora Workspace")).toBeInTheDocument();
  });

  it("closes the Browser tab and shows an error when session cleanup fails", async () => {
    vi.mocked(closeBrowserSession).mockRejectedValueOnce(new Error("Browser service unavailable"));
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: /^Browser Full-page/i }));
    expect(await screen.findByLabelText("Enter an HTTPS address")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close Browser tab" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Browser service unavailable");
    expect(screen.queryByRole("button", { name: "Close Browser tab" })).not.toBeInTheDocument();
  });

  it("closes the Aevora browser session when the whole right pane is closed", async () => {
    vi.mocked(closeBrowserSession).mockClear();
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);

    fireEvent.click(screen.getByRole("button", { name: /^Browser Full-page/i }));
    fireEvent.click(screen.getByRole("button", { name: "Close right pane" }));

    await waitFor(() => {
      expect(closeBrowserSession).toHaveBeenCalledWith({ product: "aevora", conversationId: null });
      expect(onClose).toHaveBeenCalledOnce();
    });
  });

  it("hides the right pane even if browser session cleanup is unavailable", async () => {
    vi.mocked(closeBrowserSession).mockRejectedValueOnce(new Error("Browser service unavailable"));
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);

    fireEvent.click(screen.getByRole("button", { name: /^Browser Full-page/i }));
    fireEvent.click(screen.getByRole("button", { name: "Close right pane" }));

    expect(onClose).toHaveBeenCalledOnce();
  });

  it("opens surfaces from the Start launcher and allows closing individual tabs", () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);

    expect(screen.getByText("Aevora Workspace")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Workspace files/i }));
    expect(screen.getByRole("button", { name: "Close Files tab" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open workspace launcher" }));
    fireEvent.click(screen.getByRole("button", { name: /Sources/i }));
    expect(screen.getByRole("button", { name: "Close Sources tab" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close Sources tab" }));
    expect(screen.queryByRole("button", { name: "Close Sources tab" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close Files tab" }));
    expect(screen.getByRole("button", { name: "Close Start tab" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close Start tab" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renders the Orb Preview box inside the States tab", async () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: /States/i }));
    const preview = await screen.findByTestId("aevora-orb-state-preview");
    expect(preview).toBeInTheDocument();
    expect(preview).toHaveTextContent("Orb Preview");
    expect(preview).toHaveTextContent("Idle");

    fireEvent.click(screen.getByRole("button", { name: /^Thinking$/i }));
    expect(preview).toHaveTextContent("Thinking");
    fireEvent.click(screen.getByRole("button", { name: "Live" }));
    expect(preview).toHaveTextContent("Idle");
  });

  it("opens Diagnostics & Logs tab and exposes pause & sensitivity controls in Settings", async () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: /Diagnostics & Logs/i }));
    expect(screen.getByRole("button", { name: "Close Logs tab" })).toBeInTheDocument();
    expect(await screen.findByText("End-to-End Turn Telemetry")).toBeInTheDocument();
    expect(screen.getByText(/Turn Trajectory & Logs/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open workspace launcher" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Settings/i }));
    expect(await screen.findByLabelText("Turn pause tolerance")).toBeInTheDocument();
    expect(screen.getByLabelText("Interruption sensitivity")).toBeInTheDocument();

    const customCheckbox = screen.getByLabelText("Use custom assistant name");
    fireEvent.click(customCheckbox);
    const nameInput = screen.getByLabelText("Custom assistant name");
    fireEvent.change(nameInput, { target: { value: "Alex" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(screen.getByText("Alex")).toBeInTheDocument();
  });

  it("opens the full-page sandbox Browser tab in the right pane (aevora product)", async () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: /^Browser Full-page/i }));
    expect(screen.getByRole("button", { name: "Close Browser tab" })).toBeInTheDocument();
    expect(
      await screen.findByLabelText("Enter an HTTPS address"),
    ).toBeInTheDocument();
    expect(screen.getByText("Enter an HTTPS address to start browsing")).toBeInTheDocument();
    await waitFor(() =>
      expect(getBrowserSessionState).toHaveBeenCalledWith(
        expect.objectContaining({ product: "aevora" }),
      ),
    );
  });
});
