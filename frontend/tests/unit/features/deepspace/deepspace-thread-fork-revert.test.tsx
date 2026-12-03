import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import DeepSpaceThread from "@/app/dashboard/deepspace/_components/DeepSpaceThread";

describe("DeepSpaceThread fork and revert controls", () => {
  it("renders Fork and Revert controls on assistant messages and invokes callbacks", () => {
    const onForkFromMessage = vi.fn();
    const onRevertToMessage = vi.fn();

    render(
      <DeepSpaceThread
        messages={[
          {
            id: "msg-user-1",
            role: "user",
            content: "First prompt",
            rawContent: "First prompt",
            status: "ready",
            createdAt: "2026-11-30T00:00:00Z",
          },
          {
            id: "msg-assistant-1",
            role: "assistant",
            content: "First response",
            rawContent: "First response",
            status: "ready",
            createdAt: "2026-11-30T00:01:00Z",
          },
          {
            id: "msg-assistant-2",
            role: "assistant",
            content: "Second response",
            rawContent: "Second response",
            status: "ready",
            createdAt: "2026-11-30T00:02:00Z",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={vi.fn()}
        onInsertLatestAnswer={vi.fn()}
        onForkFromMessage={onForkFromMessage}
        onRevertToMessage={onRevertToMessage}
      />,
    );

    const forkButtons = screen.getAllByRole("button", { name: "Fork session from here" });
    expect(forkButtons.length).toBeGreaterThanOrEqual(1);
    fireEvent.click(forkButtons[0]!);
    expect(onForkFromMessage).toHaveBeenCalledWith("msg-assistant-1");

    const revertButtons = screen.getAllByRole("button", { name: "Revert session to here" });
    expect(revertButtons).toHaveLength(1);
    fireEvent.click(revertButtons[0]!);
    expect(onRevertToMessage).toHaveBeenCalledWith("msg-assistant-1");
  });
});
