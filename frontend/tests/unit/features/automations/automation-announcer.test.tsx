import { act, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

type RealtimeEvent = {
  event_id?: string;
  type: string;
  resource: string;
  data?: Record<string, unknown>;
};

let capturedCallback: ((event: RealtimeEvent) => void) | null = null;

const mockCtx: {
  voiceModeActive: boolean;
  orbState: string;
  speakText: ReturnType<typeof vi.fn>;
} = {
  voiceModeActive: true,
  orbState: "listening",
  speakText: vi.fn().mockResolvedValue(undefined),
};

vi.mock("@/app/context/VoiceAssistantContext", () => ({
  // Fresh snapshot object per render, mirroring the real provider whose
  // context value changes identity when orb/voice state changes.
  useVoiceAssistant: () => ({ ...mockCtx }),
}));

vi.mock("@/lib/realtime", () => ({
  useRealtimeEvents: (callback: (event: RealtimeEvent) => void) => {
    capturedCallback = callback;
    return "connected";
  },
}));

import { AutomationAnnouncer } from "@/app/dashboard/automations/_components/AutomationAnnouncer";

function emitAutomationEvent(eventId = "evt-1") {
  act(() => {
    capturedCallback?.({
      event_id: eventId,
      type: "automation_completed",
      resource: "automations",
      data: {
        run_id: "run-1",
        automation_id: "auto-1",
        speech_text: "Your Slack automation just finished successfully.",
      },
    });
  });
}

describe("AutomationAnnouncer", () => {
  beforeEach(() => {
    capturedCallback = null;
    mockCtx.voiceModeActive = true;
    mockCtx.orbState = "listening";
    mockCtx.speakText.mockClear();
    mockCtx.speakText.mockResolvedValue(undefined);
  });

  it("speaks the announcement when Aevora voice mode is active", async () => {
    render(<AutomationAnnouncer />);
    emitAutomationEvent();
    await waitFor(() =>
      expect(mockCtx.speakText).toHaveBeenCalledWith(
        "Your Slack automation just finished successfully.",
      ),
    );
  });

  it("does not speak when Aevora is off", async () => {
    mockCtx.voiceModeActive = false;
    render(<AutomationAnnouncer />);
    emitAutomationEvent();
    await waitFor(() => expect(capturedCallback).not.toBeNull());
    expect(mockCtx.speakText).not.toHaveBeenCalled();
  });

  it("queues behind current speech and speaks when Aevora finishes", async () => {
    mockCtx.orbState = "speaking";
    const view = render(<AutomationAnnouncer />);
    emitAutomationEvent();
    expect(mockCtx.speakText).not.toHaveBeenCalled();

    mockCtx.orbState = "listening";
    view.rerender(<AutomationAnnouncer />);

    await waitFor(() =>
      expect(mockCtx.speakText).toHaveBeenCalledWith(
        "Your Slack automation just finished successfully.",
      ),
    );
  });

  it("ignores duplicate deliveries and other resources", async () => {
    render(<AutomationAnnouncer />);
    emitAutomationEvent("evt-dup");
    emitAutomationEvent("evt-dup");
    act(() => {
      capturedCallback?.({
        event_id: "evt-other",
        type: "automation_completed",
        resource: "queues",
        data: { speech_text: "Should not be spoken" },
      });
    });

    await waitFor(() => expect(mockCtx.speakText).toHaveBeenCalledTimes(1));
  });
});
