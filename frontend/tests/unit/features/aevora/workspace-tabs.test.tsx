import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import AevoraRightWorkspacePane, {
  type AevoraRightTab,
} from "@/app/dashboard/aevora/_components/Workspace";

vi.mock("@/app/context/VoiceAssistantContext", () => ({
  useVoiceAssistant: () => null,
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
});
