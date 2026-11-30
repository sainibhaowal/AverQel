import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import DeepSpaceComposer from "../app/dashboard/deepspace/_components/DeepSpaceComposer";
import { useStreamingStt } from "../app/dashboard/deepspace/_hooks/useStreamingStt";

describe("DeepSpaceComposer mic dictation control", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders only the single speech-recognition mic button and omits Voice conversation", () => {
    const onSttToggle = vi.fn();

    render(
      <DeepSpaceComposer
        conversationId="conv-1"
        query=""
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
        onSttToggle={onSttToggle}
      />,
    );

    const micButton = screen.getByRole("button", { name: "Dictate to composer" });
    expect(micButton).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Voice conversation" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Finish dictation" })).not.toBeInTheDocument();

    fireEvent.click(micButton);
    expect(onSttToggle).toHaveBeenCalledTimes(1);
  });

  it("uses the single mic button to stop when active and omits any checkmark button", () => {
    const onSttToggle = vi.fn();

    render(
      <DeepSpaceComposer
        conversationId="conv-1"
        query=""
        isStreaming={false}
        sttActive
        dictationSessionOpen
        dictationElapsedSeconds={130}
        voiceState="listening"
        voiceActivityLevel={0.45}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
        onSttToggle={onSttToggle}
      />,
    );

    const stopMicButton = screen.getByRole("button", { name: "Stop dictation" });
    expect(stopMicButton).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Finish dictation" })).not.toBeInTheDocument();
    expect(screen.getByTestId("dictation-elapsed")).toHaveTextContent("2:10 / 10:00");

    fireEvent.click(stopMicButton);
    expect(onSttToggle).toHaveBeenCalledTimes(1);
  });

  it("streams AudioWorklet PCM chunks over WebSocket and delivers interim and final words", async () => {
    const sentMessages: Array<unknown> = [];
    const createdSockets: Array<{
      url: string;
      binaryType: string;
      readyState: number;
      onmessage: ((e: { data: string }) => void) | null;
      onerror: (() => void) | null;
      onclose: (() => void) | null;
      send: (data: unknown) => void;
      close: (code?: number) => void;
    }> = [];

    class MockWebSocket {
      static OPEN = 1;
      url: string;
      binaryType = "blob";
      readyState = 1;
      onmessage: ((e: { data: string }) => void) | null = null;
      onerror: (() => void) | null = null;
      onclose: (() => void) | null = null;

      constructor(url: string) {
        this.url = url;
        createdSockets.push(this);
        queueMicrotask(() => {
          this.onmessage?.({ data: JSON.stringify({ type: "ready", sample_rate: 16000 }) });
        });
      }

      send(data: unknown) {
        sentMessages.push(data);
      }

      close() {
        this.readyState = 3;
      }
    }

    const workletPortMessages: Array<unknown> = [];
    let workletOnMessage: ((e: { data: { pcmBuffer: ArrayBuffer; level: number } }) => void) | null =
      null;

    class MockAudioWorkletNode {
      port = {
        postMessage: (msg: unknown) => workletPortMessages.push(msg),
        set onmessage(
          fn: ((e: { data: { pcmBuffer: ArrayBuffer; level: number } }) => void) | null,
        ) {
          workletOnMessage = fn;
        },
        get onmessage() {
          return workletOnMessage;
        },
      };
      connect = vi.fn();
      disconnect = vi.fn();
    }

    class MockAudioContext {
      state = "running";
      destination = {};
      audioWorklet = {
        addModule: vi.fn().mockResolvedValue(undefined),
      };
      createMediaStreamSource = vi.fn(() => ({ connect: vi.fn() }));
      createGain = vi.fn(() => ({ gain: { value: 1 }, connect: vi.fn() }));
      close = vi.fn().mockResolvedValue(undefined);
    }

    const trackStop = vi.fn();
    Object.defineProperty(globalThis, "WebSocket", { value: MockWebSocket, configurable: true });
    Object.defineProperty(globalThis, "AudioContext", {
      value: MockAudioContext,
      configurable: true,
    });
    Object.defineProperty(globalThis, "AudioWorkletNode", {
      value: MockAudioWorkletNode,
      configurable: true,
    });
    Object.defineProperty(navigator, "mediaDevices", {
      value: {
        getUserMedia: vi.fn().mockResolvedValue({
          getTracks: () => [{ stop: trackStop }],
        }),
      },
      configurable: true,
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({ ticket: "stt-ticket-123" }),
    } as Response);

    const onInterim = vi.fn();
    const onFinal = vi.fn();
    const onLevel = vi.fn();
    const onError = vi.fn();

    const { result } = renderHook(() =>
      useStreamingStt({ onInterim, onFinal, onLevel, onError }),
    );

    let started = false;
    await act(async () => {
      started = await result.current.start();
    });

    expect(started).toBe(true);
    expect(onError).not.toHaveBeenCalled();
    expect(createdSockets[0].url).toContain("/deepspace/stt/stream?ticket=stt-ticket-123");

    const chunk = new Int16Array([100, -100]).buffer;
    act(() => {
      workletOnMessage?.({ data: { pcmBuffer: chunk, level: 0.4 } });
    });
    expect(onLevel).toHaveBeenCalledWith(0.4);
    expect(sentMessages[0]).toBe(chunk);

    act(() => {
      createdSockets[0].onmessage?.({ data: JSON.stringify({ type: "interim", text: "hello" }) });
      createdSockets[0].onmessage?.({
        data: JSON.stringify({ type: "final", text: "hello world" }),
      });
    });
    expect(onInterim).toHaveBeenCalledWith("hello");
    expect(onFinal).toHaveBeenCalledWith("hello world");

    act(() => {
      result.current.setPaused(true);
    });
    expect(workletPortMessages).toContainEqual({ paused: true });

    await act(async () => {
      await result.current.stop();
    });
    expect(trackStop).toHaveBeenCalled();
    expect(sentMessages).toContain(JSON.stringify({ type: "stop" }));
  });
});
