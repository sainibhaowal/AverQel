import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../app/context/AuthContext";
import DeepSpaceChatClient from "../app/dashboard/deepspace/_components/DeepSpaceChatClient";
import type { StructuredBlock } from "../app/dashboard/deepspace/_lib/deepspace-stream";

const fetchWithAuthMock = vi.fn();
const startMock = vi.fn();
const cancelMock = vi.fn();
const queueEventHandler: {
  current: ((event: { data?: Record<string, unknown> }) => void) | null;
} = { current: null };
const visualBlockChangeHandler: {
  current: ((messageId: string, block: StructuredBlock) => void | Promise<void>) | null;
} = { current: null };
const voiceRoomMock = vi.hoisted(() => {
  type LiveKitMockHandler = (...args: unknown[]) => void;
  const handlers = new Map<string, LiveKitMockHandler>();
  const localParticipant = {
    setMicrophoneEnabled: vi.fn(async () => undefined),
    publishData: vi.fn(async (data: Uint8Array, options?: Record<string, unknown>) => {
      void options;
      const message = JSON.parse(new TextDecoder().decode(data));
      if (message.type === "set-mode" && typeof message.request_id === "string") {
        queueMicrotask(() => {
          handlers.get("dataReceived")?.(
            new TextEncoder().encode(
              JSON.stringify({
                type: "voice-mode-result",
                stt: message.stt,
                tts: message.tts,
                request_id: message.request_id,
              }),
            ),
          );
        });
      }
    }),
  };
  return {
    handlers,
    localParticipant,
    remoteParticipants: new Map(),
    on: vi.fn((event: string, handler: LiveKitMockHandler) => {
      handlers.set(event, handler);
    }),
    off: vi.fn((event: string) => {
      handlers.delete(event);
    }),
    startAudio: vi.fn(async () => undefined),
    connect: vi.fn(async () => undefined),
    disconnect: vi.fn(),
  };
});

function renderChat(props: Partial<ComponentProps<typeof DeepSpaceChatClient>> = {}) {
  const { activeConversationId = null, ...rest } = props;
  return render(
    <AuthProvider>
      <DeepSpaceChatClient activeConversationId={activeConversationId} {...rest} />
    </AuthProvider>,
  );
}

async function waitForSelectedConversationReady() {
  await waitFor(() => {
    const composer = screen.getByLabelText("DeepSpace composer draft");
    expect(composer.closest("[aria-busy]")).toHaveAttribute("aria-busy", "false");
  });
}

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
  isDesktopEnvironment: () => false,
  getAccessTokenExpiry: () => null,
}));

vi.mock("@/lib/providers-api", () => ({
  listProviders: vi.fn(async () => []),
  listProviderModels: vi.fn(async () => []),
  refreshProviderModels: vi.fn(async () => []),
  listAssignments: vi.fn(async () => []),
  createAssignment: vi.fn(),
  updateAssignment: vi.fn(),
}));

vi.mock("@/lib/realtime", () => ({
  useRealtimeEvents: (
    handler: (event: { data?: Record<string, unknown> }) => void,
    resources: string[],
  ) => {
    if (resources.length === 1 && resources[0] === "queues") {
      queueEventHandler.current = handler;
    }
  },
}));

vi.mock("../app/dashboard/deepspace/_hooks/useDeepSpaceStream", () => ({
  useDeepSpaceStream: (options: {
    onEvent: (event: Record<string, unknown>) => void;
    onTransportError?: (error: { code: string; message: string }) => void;
    onFinally?: () => void;
    onUserCancel?: () => void;
  }) => ({
    start: (...args: unknown[]) => startMock(options, ...args),
    cancel: (...args: unknown[]) => {
      cancelMock(...args);
      options.onUserCancel?.();
    },
    detach: vi.fn(),
    resume: vi.fn(),
  }),
}));

vi.mock("../app/dashboard/deepspace/_components/DeepSpaceComposer", () => ({
  default: ({
    query,
    isStreaming = false,
    stopping = false,
    onQueryChange,
    onSubmit,
    onStop,
    showActiveResponseControls = false,
    editingQueuedTurnId = null,
    onCancelQueueEdit,
    onSaveQueueEdit,
    sttActive = false,
    ttsActive = false,
    voiceState = "idle",
    voiceActivityLevel = 0,
    onSttToggle,
    onTtsToggle,
    voiceLabel,
  }: {
    query: string;
    isStreaming?: boolean;
    stopping?: boolean;
    onQueryChange: (value: string) => void;
    onSubmit: (
      attachments?: Array<{
        id: string;
        name: string;
        content_type: string;
        size_bytes: number;
      }>,
    ) => void;
    onStop: () => void;
    showActiveResponseControls?: boolean;
    editingQueuedTurnId?: string | null;
    onCancelQueueEdit?: () => void;
    onSaveQueueEdit?: (requestId: string, message: string) => Promise<boolean>;
    onRetryFailedTurn?: (requestId: string) => void;
    sttActive?: boolean;
    ttsActive?: boolean;
    voiceState?: "idle" | "listening" | "thinking" | "speaking";
    voiceActivityLevel?: number;
    onSttToggle?: () => void;
    onTtsToggle?: () => void;
    voiceLabel?: string;
  }) => (
    <div>
      <button type="button" onClick={() => onQueryChange("hi")}>
        Set Query
      </button>
      <button
        type="button"
        onClick={() => {
          onQueryChange("CHECK THE DATA");
          onSubmit();
        }}
      >
        Set and submit query
      </button>
      <textarea
        aria-label="DeepSpace composer draft"
        value={query}
        onChange={(event) => onQueryChange(event.target.value)}
      />
      <button type="button" onClick={() => onSubmit()}>
        Submit Query
      </button>
      <button
        type="button"
        onClick={() =>
          onSubmit([
            {
              id: "library-image-2",
              name: "image (2).png",
              content_type: "image/png",
              size_bytes: 2048,
            },
          ])
        }
      >
        Submit Query with image
      </button>
      <button type="button" aria-pressed={sttActive} onClick={onSttToggle}>
        Dictate to composer
      </button>
      <button type="button" aria-pressed={ttsActive} onClick={onTtsToggle}>
        Voice conversation
      </button>
      {voiceState !== "idle" ? (
        <div
          role="status"
          aria-label={`Voice mode is ${voiceState === "thinking" ? "working" : voiceState}`}
          data-voice-state={voiceState}
        >
          <span
            data-testid="deepspace-voice-waveform"
            data-voice-level={voiceActivityLevel.toFixed(2)}
          />
        </div>
      ) : null}
      {voiceLabel ? <span>{voiceLabel}</span> : null}
      {isStreaming ? (
        <button
          type="button"
          onClick={onStop}
          disabled={stopping}
          aria-label={stopping ? "Stopping response" : "Stop response"}
        >
          {stopping ? "Stopping response" : "Stop response"}
        </button>
      ) : null}
      <span data-testid="active-response-controls">{String(showActiveResponseControls)}</span>
      {editingQueuedTurnId ? (
        <>
          <button type="button" onClick={onCancelQueueEdit}>
            Cancel queue edit
          </button>
          <button type="button" onClick={() => void onSaveQueueEdit?.(editingQueuedTurnId, query)}>
            Save queue edit
          </button>
        </>
      ) : null}
    </div>
  ),
}));

vi.mock("../app/dashboard/deepspace/_components/DeepSpaceThread", () => ({
  default: ({
    messages,
    queuedAssistantId,
    onRegenerate,
    onStartEdit,
    onCancelEdit,
    onUpdateDraft,
    onSaveEdit,
    onActivateVersion,
    onSubmitUserQuestion,
    onRetryFailedTurn,
    onVisualBlockChange,
  }: {
    messages: Array<{
      role: string;
      content: string;
      id: string;
      error?: { message?: string } | null;
      clientRequestId?: string | null;
      activeVersionIndex?: number;
      versionCount?: number;
      versions?: Array<{ id: string; version_index: number }>;
      isEditing?: boolean;
      draftContent?: string | null;
      attachments?: Array<{ id: string; name: string }>;
    }>;
    queuedAssistantId?: string | null;
    onRegenerate?: (messageId: string) => void;
    onStartEdit?: (messageId: string) => void;
    onCancelEdit?: (messageId: string) => void;
    onUpdateDraft?: (messageId: string, value: string) => void;
    onSaveEdit?: (messageId: string, value: string) => void;
    onActivateVersion?: (messageId: string, versionId: string) => void;
    onSubmitUserQuestion?: (answer: string) => Promise<void>;
    onRetryFailedTurn?: (requestId: string) => void;
    onVisualBlockChange?: (messageId: string, block: StructuredBlock) => void | Promise<void>;
  }) => {
    visualBlockChangeHandler.current = onVisualBlockChange ?? null;
    return (
      <div data-testid="deepspace-thread" data-queued-assistant={queuedAssistantId ?? ""}>
        {messages.map((message) => `${message.role}:${message.content}`).join("|")}
        {messages.flatMap((message) =>
          (message.attachments ?? []).map((attachment) => (
            <span key={`${message.id}-${attachment.id}`}>{attachment.name}</span>
          )),
        )}
        {(() => {
          const latestEditablePromptId = messages.findLast(
            (message, index) =>
              message.role === "user" && messages[index + 1]?.role === "assistant",
          )?.id;
          return messages
            .filter((message) => message.id === latestEditablePromptId)
            .map((message) =>
              message.isEditing ? (
                <span key={message.id}>
                  <textarea
                    aria-label="Edit prompt draft"
                    value={message.draftContent ?? message.content}
                    onChange={(event) => onUpdateDraft?.(message.id, event.target.value)}
                  />
                  <button
                    type="button"
                    onClick={() =>
                      onSaveEdit?.(message.id, message.draftContent ?? message.content)
                    }
                  >
                    Save edited prompt
                  </button>
                  <button type="button" onClick={() => onCancelEdit?.(message.id)}>
                    Cancel prompt edit
                  </button>
                </span>
              ) : (
                <button key={message.id} type="button" onClick={() => onStartEdit?.(message.id)}>
                  Edit prompt
                </button>
              ),
            );
        })()}
        {messages
          .map((message) => message.error?.message ?? "")
          .filter(Boolean)
          .join("|")}
        {messages
          .filter((message) => message.error?.message && message.clientRequestId)
          .map((message) => (
            <button
              key={`retry-${message.id}`}
              type="button"
              onClick={() => onRetryFailedTurn?.(message.clientRequestId!)}
            >
              Retry {message.clientRequestId}
            </button>
          ))}
        {messages
          .map((message) => message.error?.message ?? "")
          .filter(Boolean)
          .join("|")}
        {messages
          .filter((message) => message.role === "assistant" && (message.versionCount ?? 0) > 1)
          .map((message) => {
            const previousVersion = message.versions?.find(
              (version) => version.version_index === (message.activeVersionIndex ?? 1) - 1,
            );
            const nextVersion = message.versions?.find(
              (version) => version.version_index === (message.activeVersionIndex ?? 1) + 1,
            );
            return (
              <span key={message.id}>
                <button
                  type="button"
                  aria-label="Previous response version"
                  disabled={!previousVersion}
                  onClick={() =>
                    previousVersion && onActivateVersion?.(message.id, previousVersion.id)
                  }
                >
                  Previous response version
                </button>
                <span>
                  {message.activeVersionIndex} / {message.versionCount}
                </span>
                <button
                  type="button"
                  aria-label="Next response version"
                  disabled={!nextVersion}
                  onClick={() => nextVersion && onActivateVersion?.(message.id, nextVersion.id)}
                >
                  Next response version
                </button>
              </span>
            );
          })}
        <button type="button" onClick={() => onRegenerate?.(messages[0]?.id ?? "assistant-1")}>
          Regenerate
        </button>
        <button type="button" onClick={() => void onSubmitUserQuestion?.("Markdown")}>
          Answer Clarification
        </button>
      </div>
    );
  },
}));

vi.mock("../app/components/dashboard/ChatSidebar", () => ({
  default: () => <div data-testid="mock-chat-sidebar" />,
}));

vi.mock("../app/dashboard/query/_components/DeepSpaceScrollTracker", () => ({
  default: () => null,
}));

describe("DeepSpaceChatClient history sync", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  beforeEach(() => {
    fetchWithAuthMock.mockReset();
    startMock.mockReset();
    cancelMock.mockReset();
    queueEventHandler.current = null;
    visualBlockChangeHandler.current = null;
    voiceRoomMock.handlers.clear();
    voiceRoomMock.on.mockClear();
    voiceRoomMock.off.mockClear();
    voiceRoomMock.startAudio.mockClear();
    voiceRoomMock.connect.mockClear();
    voiceRoomMock.disconnect.mockClear();
    voiceRoomMock.localParticipant.setMicrophoneEnabled.mockClear();
    voiceRoomMock.localParticipant.publishData.mockClear();
    voiceRoomMock.remoteParticipants.clear();

    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url.startsWith("/voice/token?")) {
        return { ok: true, json: async () => ({ token: "voice-token" }) };
      }

      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-1",
                role: "assistant",
                content: "Saved DeepSpace answer.",
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
            ],
          }),
        };
      }

      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }

      return { ok: true, json: async () => ({}) };
    });

    startMock.mockImplementation(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
          },
        });
        options.onFinally?.();
      },
    );
  });

  it("clears the completion pulse timer when the chat unmounts", async () => {
    const setTimeoutSpy = vi.spyOn(window, "setTimeout");
    const clearTimeoutSpy = vi.spyOn(window, "clearTimeout");
    const view = renderChat({ activeConversationId: "conv-1" });

    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));
    await waitFor(() => expect(startMock).toHaveBeenCalled());

    const completionPulseTimeoutIndex = setTimeoutSpy.mock.calls.findIndex(
      ([, delay]) => delay === 950,
    );
    expect(completionPulseTimeoutIndex).toBeGreaterThanOrEqual(0);
    const completionPulseTimeout = setTimeoutSpy.mock.results[completionPulseTimeoutIndex]?.value;
    expect(completionPulseTimeout).toBeDefined();

    view.unmount();

    expect(clearTimeoutSpy).toHaveBeenCalledWith(completionPulseTimeout);
  });

  it("shows an attached image on the optimistic user message before the response finishes", async () => {
    let finishStream: (() => void) | undefined;
    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        await new Promise<void>((resolve) => {
          finishStream = () => {
            options.onFinally?.();
            resolve();
          };
        });
      },
    );

    try {
      renderChat({ activeConversationId: "conv-1" });
      await waitForSelectedConversationReady();
      fireEvent.click(screen.getByRole("button", { name: "Submit Query with image" }));

      await waitFor(() => expect(startMock).toHaveBeenCalledOnce());
      expect(await screen.findByText("image (2).png")).toBeInTheDocument();
      expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
        "user:Attached Library file(s)",
      );
      expect(
        (startMock.mock.calls[0]?.[1] as { body: { attachment_file_ids: string[] } }).body
          .attachment_file_ids,
      ).toEqual(["library-image-2"]);
    } finally {
      finishStream?.();
    }
  });

  it("submits the latest composer draft even when editing and sending happen in one event", async () => {
    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();

    fireEvent.click(screen.getByRole("button", { name: "Set and submit query" }));

    await waitFor(() => expect(startMock).toHaveBeenCalledOnce());
    expect((startMock.mock.calls[0]?.[1] as { body: { message: string } }).body.message).toBe(
      "CHECK THE DATA",
    );
    expect(screen.getByTestId("deepspace-thread")).toHaveTextContent("user:CHECK THE DATA");
  });

  it("queues a second message while the first stream is still open and shows the queue bar", async () => {
    let releaseStream: (() => void) | undefined;
    let queuePostCount = 0;
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/queue" && init?.method === "POST") {
        queuePostCount += 1;
        const body = JSON.parse(String(init.body)) as { client_request_id: string; message: string };
        return {
          ok: true,
          json: async () => ({
            client_request_id: body.client_request_id,
            prompt: body.message,
            priority: 0,
            sequence: queuePostCount,
            status: "queued",
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-active-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
          },
        });
        await new Promise<void>((resolve) => {
          releaseStream = () => {
            options.onFinally?.();
            resolve();
          };
        });
      },
    );

    try {
      renderChat({ activeConversationId: "conv-1" });
      await waitForSelectedConversationReady();

      fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
      fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));
      await waitFor(() => expect(startMock).toHaveBeenCalledOnce());

      fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
      fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

      await waitFor(() => {
        expect(queuePostCount).toBe(1);
        expect(screen.getByRole("region", { name: "Queue bar" })).toHaveTextContent("hi");
      });
    } finally {
      releaseStream?.();
    }
  });

  it("keeps dictation in the composer without submitting it", async () => {
    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();

    fireEvent.click(screen.getByRole("button", { name: "Dictate to composer" }));
    await waitFor(() => expect(voiceRoomMock.localParticipant.publishData).toHaveBeenCalled());
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Dictate to composer" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });

    const dataHandler = voiceRoomMock.handlers.get("dataReceived");
    expect(dataHandler).toBeDefined();
    act(() => {
      dataHandler?.(
        new TextEncoder().encode(
          JSON.stringify({ state: "listening", text: "...", segment_id: 1 }),
        ),
      );
      dataHandler?.(
        new TextEncoder().encode(
          JSON.stringify({ type: "dictation-result", text: "Search this", segment_id: 1 }),
        ),
      );
    });

    await waitFor(() => {
      expect(screen.getByLabelText("DeepSpace composer draft")).toHaveValue("Search this");
    });
    expect(startMock).not.toHaveBeenCalled();
  });

  it("keeps the voice connection error visible after controls reset", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url.startsWith("/voice/token?")) {
        return { ok: false, status: 503, json: async () => ({}) };
      }
      return { ok: true, json: async () => ({ messages: [] }) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));

    await waitFor(() => {
      expect(screen.getByText("Voice server unreachable.")).toBeVisible();
    });
    expect(screen.getByRole("button", { name: "Voice conversation" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("reports a speech service startup failure instead of activating voice", async () => {
    voiceRoomMock.localParticipant.publishData.mockImplementationOnce(async (bytes) => {
      const request = JSON.parse(new TextDecoder().decode(bytes));
      queueMicrotask(() => {
        voiceRoomMock.handlers.get("dataReceived")?.(
          new TextEncoder().encode(
            JSON.stringify({
              type: "voice-mode-result",
              request_id: request.request_id,
              stt: request.stt,
              tts: request.tts,
              ready: false,
            }),
          ),
        );
      });
    });
    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    await waitFor(() =>
      expect(
        screen.getByText("Voice services could not start. Check the voice agent and model setup."),
      ).toBeVisible(),
    );
    expect(screen.getByRole("button", { name: "Voice conversation" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(voiceRoomMock.disconnect).toHaveBeenCalled();
  });

  it("does not mark dictation active when browser microphone setup fails", async () => {
    voiceRoomMock.localParticipant.setMicrophoneEnabled.mockRejectedValueOnce(
      new DOMException("Microphone permission denied", "NotAllowedError"),
    );

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Dictate to composer" }));

    await waitFor(() => {
      expect(
        screen.getByText("Microphone unavailable. Check browser permission and input device."),
      ).toBeVisible();
    });
    expect(screen.getByRole("button", { name: "Dictate to composer" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(screen.queryByTestId("dictation-elapsed")).not.toBeInTheDocument();
  });

  it("cancels an in-flight room start when voice is turned off", async () => {
    let resolveTokenRequest!: (response: {
      ok: boolean;
      json: () => Promise<{ token: string }>;
    }) => void;
    const tokenRequest = new Promise<{
      ok: boolean;
      json: () => Promise<{ token: string }>;
    }>((resolve) => {
      resolveTokenRequest = resolve;
    });
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url.startsWith("/voice/token?")) return tokenRequest;
      return { ok: true, json: async () => ({ messages: [] }) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    await waitFor(() => {
      expect(fetchWithAuthMock).toHaveBeenCalledWith(
        expect.stringContaining("/voice/token?"),
        expect.objectContaining({ signal: expect.anything() }),
      );
    });
    const tokenRequestCall = fetchWithAuthMock.mock.calls.find(([url]) =>
      String(url).startsWith("/voice/token?"),
    );
    const tokenRequestSignal = (tokenRequestCall?.[1] as RequestInit | undefined)?.signal;

    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    expect(tokenRequestSignal?.aborted).toBe(true);
    expect(voiceRoomMock.disconnect).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Voice conversation" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    await act(async () => {
      resolveTokenRequest({ ok: true, json: async () => ({ token: "stale-token" }) });
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });

    expect(voiceRoomMock.connect).not.toHaveBeenCalled();
    expect(voiceRoomMock.localParticipant.setMicrophoneEnabled).not.toHaveBeenCalled();
    expect(voiceRoomMock.localParticipant.publishData).not.toHaveBeenCalled();
  });

  it("ignores LiveKit data arriving after its room has been disconnected", async () => {
    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    await waitFor(() => expect(voiceRoomMock.localParticipant.publishData).toHaveBeenCalled());

    const dataHandler = voiceRoomMock.handlers.get("dataReceived");
    expect(dataHandler).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    act(() => {
      dataHandler?.(
        new TextEncoder().encode(JSON.stringify({ type: "user-command", text: "stale request" })),
      );
    });

    expect(startMock).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Voice conversation" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("reuses a pending room when voice mode changes during connection", async () => {
    let resolveTokenRequest!: (response: {
      ok: boolean;
      json: () => Promise<{ token: string }>;
    }) => void;
    const tokenRequest = new Promise<{
      ok: boolean;
      json: () => Promise<{ token: string }>;
    }>((resolve) => {
      resolveTokenRequest = resolve;
    });
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url.startsWith("/voice/token?")) return tokenRequest;
      return { ok: true, json: async () => ({ messages: [] }) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    await waitFor(() => expect(voiceRoomMock.startAudio).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "Dictate to composer" }));

    await act(async () => {
      resolveTokenRequest({ ok: true, json: async () => ({ token: "voice-token" }) });
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });

    await waitFor(() => expect(voiceRoomMock.localParticipant.publishData).toHaveBeenCalled());
    expect(voiceRoomMock.connect).toHaveBeenCalledTimes(1);
    expect(voiceRoomMock.localParticipant.setMicrophoneEnabled).toHaveBeenCalledTimes(1);
    const modeMessages = voiceRoomMock.localParticipant.publishData.mock.calls
      .map(([bytes]) => JSON.parse(new TextDecoder().decode(bytes)))
      .filter((message) => message.type === "set-mode");
    expect(modeMessages).toEqual([expect.objectContaining({ stt: true, tts: false })]);
  });

  it("submits voice turns to the selected DeepSpace chat and speaks only new visible output", async () => {
    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: { event: string; data: Record<string, unknown> }) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({ event: "start", data: { conversation_id: "conv-1" } });
        options.onEvent({ event: "tool_start", data: { tool_name: "web_search" } });
        options.onEvent({ event: "thinking", data: { text: "private reasoning" } });
        options.onEvent({ event: "tool_result", data: { output: "private tool payload" } });
        options.onEvent({ event: "delta", data: { text: "I found two useful reports." } });
        options.onEvent({ event: "done", data: {} });
        options.onFinally?.();
      },
    );

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));

    await waitFor(() => {
      const modeMessages = voiceRoomMock.localParticipant.publishData.mock.calls
        .map(([bytes]) => JSON.parse(new TextDecoder().decode(bytes)))
        .filter((message) => message.type === "set-mode");
      expect(modeMessages).toContainEqual(
        expect.objectContaining({ type: "set-mode", stt: true, tts: true }),
      );
    });
    const beforeNewTurn = voiceRoomMock.localParticipant.publishData.mock.calls.map(([bytes]) =>
      JSON.parse(new TextDecoder().decode(bytes)),
    );
    expect(beforeNewTurn.some((message) => message.type === "speak-text")).toBe(false);

    const dataHandler = voiceRoomMock.handlers.get("dataReceived");
    expect(dataHandler).toBeDefined();
    act(() => {
      dataHandler?.(
        new TextEncoder().encode(
          JSON.stringify({ type: "dictation-result", text: "What is new today?" }),
        ),
      );
    });

    await waitFor(() => expect(startMock).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("status", { name: "Voice mode is working" })).toHaveAttribute(
      "data-voice-state",
      "thinking",
    );
    const request = startMock.mock.calls[0]?.[1] as {
      body: { message: string; conversation_id: string };
    };
    expect(request.body).toMatchObject({
      message: "What is new today?",
      conversation_id: "conv-1",
    });
    expect(screen.getByLabelText("DeepSpace composer draft")).toHaveValue("hi");

    const activeSpeakersHandler = voiceRoomMock.handlers.get("activeSpeakersChanged");
    expect(activeSpeakersHandler).toBeDefined();
    act(() => {
      dataHandler?.(new TextEncoder().encode(JSON.stringify({ state: "speaking" })));
      activeSpeakersHandler?.([{ identity: "agent-deepspace", audioLevel: 0.74 }]);
    });
    await waitFor(() => {
      expect(screen.getByRole("status", { name: "Voice mode is speaking" })).toHaveAttribute(
        "data-voice-state",
        "speaking",
      );
    });
    expect(screen.getByTestId("deepspace-voice-waveform")).toHaveAttribute(
      "data-voice-level",
      "0.74",
    );

    const speechMessages = voiceRoomMock.localParticipant.publishData.mock.calls
      .map(([bytes]) => JSON.parse(new TextDecoder().decode(bytes)))
      .filter((message) => message.type === "speak-text");
    expect(speechMessages.map((message) => message.text)).toEqual([
      "I’m checking the latest sources now.",
      "I found two useful reports.",
    ]);
    expect(JSON.stringify(speechMessages)).not.toContain("private reasoning");
    expect(JSON.stringify(speechMessages)).not.toContain("private tool payload");
  });

  it("does not issue a second play request for a LiveKit audio track", async () => {
    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Voice conversation" }));
    await waitFor(() => {
      expect(voiceRoomMock.handlers.get("trackSubscribed")).toBeDefined();
    });

    const audio = document.createElement("audio");
    const play = vi.fn(async () => undefined);
    audio.play = play;
    const track = {
      kind: "audio",
      sid: "TR_voice_test",
      attach: vi.fn(() => {
        // LiveKit's attach() starts playback internally.
        void audio.play();
        return audio;
      }),
      detach: vi.fn(() => [audio]),
    };
    const trackSubscribed = voiceRoomMock.handlers.get("trackSubscribed");
    const trackUnsubscribed = voiceRoomMock.handlers.get("trackUnsubscribed");

    act(() => trackSubscribed?.(track));

    expect(track.attach).toHaveBeenCalledTimes(1);
    expect(play).toHaveBeenCalledTimes(1);
    expect(document.body.contains(audio)).toBe(true);

    act(() => trackUnsubscribed?.(track));
    expect(document.body.contains(audio)).toBe(false);
  });

  it("keeps active-response controls hidden in a new empty chat", async () => {
    renderChat();
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });

    expect(screen.getByTestId("active-response-controls")).toHaveTextContent("false");
  });

  it("does not render a decorative logo in an empty chat", async () => {
    renderChat();
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });

    expect(screen.queryByRole("img", { name: "DeepSpace logo" })).not.toBeInTheDocument();
  });

  it("stops queue and history follow-up requests when the selected conversation is gone", async () => {
    const onConversationUnavailable = vi.fn();
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/missing-conversation/messages") {
        return { ok: false, status: 404, json: async () => ({}) };
      }
      throw new Error(`Unexpected request for a missing conversation: ${url}`);
    });

    renderChat({
      activeConversationId: "missing-conversation",
      onConversationUnavailable,
    });

    await waitFor(() => {
      expect(onConversationUnavailable).toHaveBeenCalledWith("missing-conversation");
    });

    expect(
      fetchWithAuthMock.mock.calls
        .map(([url]) => url)
        .filter((url) => url.includes("missing-conversation")),
    ).toEqual(["/deepspace/chats/missing-conversation/messages"]);
    expect(
      fetchWithAuthMock.mock.calls.find(
        ([url]) => url === "/deepspace/chats/missing-conversation/messages",
      )?.[1],
    ).toEqual({ suppressErrorToast: true });
  });

  it("does not retry history after the chat client unmounts during a failed request", async () => {
    let rejectHistoryRequest: ((reason: Error) => void) | null = null;
    fetchWithAuthMock.mockImplementation((url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return new Promise((_, reject) => {
          rejectHistoryRequest = reject;
        });
      }
      return Promise.resolve({ ok: true, json: async () => [] });
    });

    const view = renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => {
      expect(
        fetchWithAuthMock.mock.calls.some(([url]) => url === "/deepspace/chats/conv-1/messages"),
      ).toBe(true);
    });
    expect(rejectHistoryRequest).toBeTypeOf("function");

    view.unmount();
    await act(async () => {
      rejectHistoryRequest?.(new Error("temporary network failure"));
      await Promise.resolve();
    });

    expect(
      fetchWithAuthMock.mock.calls.filter(([url]) => url === "/deepspace/chats/conv-1/messages"),
    ).toHaveLength(1);
  });

  it("uses the server revision from a conflict on the next visual save", async () => {
    let visualSaveAttempts = 0;
    const chartBlock: StructuredBlock = {
      id: "chart-1",
      type: "chart",
      title: "Revenue",
      chart_type: "line",
      series: [{ label: "Q1", value: 42 }],
      revision: 1,
    } as StructuredBlock;

    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-chart",
                role: "assistant",
                content: "Revenue chart",
                created_at: new Date().toISOString(),
                metadata_json: { blocks: [chartBlock] },
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages/assistant-chart/visual-block") {
        visualSaveAttempts += 1;
        const requestBody = JSON.parse(String(init?.body)) as {
          expected_revision?: number;
          block: StructuredBlock;
        };
        if (visualSaveAttempts === 1) {
          expect(requestBody.expected_revision).toBe(0);
          return {
            ok: false,
            status: 409,
            json: async () => ({
              error: {
                message:
                  "A newer version of this visual was saved in another session. Your draft is still open; save again to apply it to the latest version.",
                details: { revision: 4 },
              },
            }),
          };
        }
        expect(requestBody.expected_revision).toBe(4);
        return {
          ok: true,
          json: async () => ({
            content: "Revenue chart",
            metadata_json: {
              visual_blocks: {
                "chart-1": { revision: 5, block: { ...requestBody.block, revision: 5 } },
              },
            },
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    await waitFor(() => expect(visualBlockChangeHandler.current).toBeTypeOf("function"));

    const save = visualBlockChangeHandler.current;
    expect(save).toBeTypeOf("function");
    await expect(save!("assistant-chart", chartBlock)).resolves.not.toBe(false);
    expect(visualSaveAttempts).toBe(2);
  });

  it("reconciles a stopped stream if the worker never sends its terminal event", async () => {
    let cancelAttempts = 0;
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      if (url === "/deepspace/chats/conv-1/cancel" && init?.method === "POST") {
        cancelAttempts += 1;
        if (cancelAttempts === 1) {
          return {
            ok: false,
            status: 503,
            headers: { get: () => "0" },
            json: async () => ({ error: { message: "Temporary database issue." } }),
          };
        }
        return { ok: true, status: 204, headers: { get: () => null } };
      }
      return { ok: true, json: async () => ({}) };
    });
    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    startMock.mockImplementationOnce(
      async (options: { onEvent: (event: Record<string, unknown>) => void }) => {
        options.onEvent({
          event: "start",
          data: { message_id: "assistant-live", conversation_id: "conv-1" },
        });
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));
    await screen.findByRole("button", { name: "Stop response" });

    vi.useFakeTimers();
    try {
      fireEvent.click(screen.getByRole("button", { name: "Stop response" }));

      await act(async () => {
        await vi.advanceTimersByTimeAsync(8_000);
      });

      expect(cancelAttempts).toBe(2);
      expect(cancelMock).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not reattach in a loop after the stream endpoint returns HTTP 503", async () => {
    let historyRequests = 0;
    let submitted = false;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        historyRequests += 1;
        return {
          ok: true,
          json: async () => ({
            messages: submitted
              ? [
                  {
                    id: "user-saved",
                    role: "user",
                    content: "hi",
                    created_at: new Date().toISOString(),
                    metadata_json: {},
                  },
                  {
                    id: "assistant-active",
                    role: "assistant",
                    content: "",
                    created_at: new Date().toISOString(),
                    metadata_json: {
                      status: "streaming",
                      runtime_active: true,
                      client_request_id: "saved-run-id",
                    },
                  },
                ]
              : [],
          }),
        };
      }
      return { ok: true, json: async () => [] };
    });
    startMock.mockImplementation(
      async (options: {
        onTransportError?: (error: { code: string; message: string }) => void;
      }) => {
        submitted = true;
        await Promise.resolve();
        options.onTransportError?.({
          code: "STREAM_HTTP_ERROR",
          message: "The service is temporarily unavailable.",
        });
      },
    );

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();
    const historyRequestsBeforeSubmit = historyRequests;
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
        "The service is temporarily unavailable.",
      );
    });
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 25));
    });

    expect(startMock).toHaveBeenCalledTimes(1);
    expect(historyRequests).toBe(historyRequestsBeforeSubmit);
    expect(screen.queryByRole("button", { name: "Stop response" })).not.toBeInTheDocument();
  });

  it("reloads the saved assistant reply after a blank stream finishes", async () => {
    let queuedRequestId: string | null = null;
    let streamFinished = false;
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: streamFinished
              ? [
                  {
                    id: "assistant-1",
                    role: "assistant",
                    content: "Saved DeepSpace answer.",
                    created_at: new Date().toISOString(),
                    metadata_json: {},
                  },
                ]
              : [],
          }),
        };
      }

      if (url === "/deepspace/chats/conv-1/queue" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as {
          client_request_id: string;
          regenerate_message_id: string;
        };
        queuedRequestId = body.client_request_id;
        return {
          ok: true,
          json: async () => ({
            client_request_id: body.client_request_id,
            regenerate_message_id: body.regenerate_message_id,
            prompt: "",
            priority: 0,
            sequence: 1,
            status: "running",
          }),
        };
      }

      if (url === "/deepspace/chats/conv-1/queue/state") {
        return {
          ok: true,
          json: async () => ({ paused: false, active_request_id: queuedRequestId }),
        };
      }

      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }

      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-generated-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
          },
        });
        streamFinished = true;
        options.onFinally?.();
      },
    );
    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => {
      expect(
        fetchWithAuthMock.mock.calls.some(([url]) => url === "/deepspace/chats/conv-1/messages"),
      ).toBe(true);
    });

    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument();
    });
    await waitForSelectedConversationReady();

    fireEvent.click(screen.getByRole("button", { name: "Regenerate" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalled();
    });
    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
        "assistant:Saved DeepSpace answer.",
      );
    });
  });

  it("switches saved response versions in click order and keeps the latest selection", async () => {
    const versions = [1, 2, 3].map((versionIndex) => ({
      id: `version-${versionIndex}`,
      version_index: versionIndex,
      content: `Saved response version ${versionIndex}.`,
      source_type: "assistant",
      created_at: new Date().toISOString(),
    }));
    let finishFirstActivation: ((response: unknown) => void) | null = null;
    let finishSecondActivation: ((response: unknown) => void) | null = null;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-versioned",
                role: "assistant",
                content: versions[2]!.content,
                created_at: new Date().toISOString(),
                active_version_id: "version-3",
                active_version_index: 3,
                version_count: 3,
                versions,
                metadata_json: {},
              },
            ],
          }),
        };
      }
      if (url.includes("/versions/version-2/activate")) {
        return new Promise((resolve) => {
          finishFirstActivation = resolve;
        });
      }
      if (url.includes("/versions/version-1/activate")) {
        return new Promise((resolve) => {
          finishSecondActivation = resolve;
        });
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    expect(await screen.findByText("assistant:Saved response version 3.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Previous response version" }));
    expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
      "assistant:Saved response version 2.",
    );
    await waitFor(() => expect(finishFirstActivation).toBeTypeOf("function"));

    fireEvent.click(screen.getByRole("button", { name: "Previous response version" }));
    expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
      "assistant:Saved response version 1.",
    );
    expect(finishSecondActivation).toBeNull();

    await act(async () => {
      finishFirstActivation?.({ ok: true, json: async () => ({ versions }) });
    });
    await waitFor(() => expect(finishSecondActivation).toBeTypeOf("function"));
    await act(async () => {
      finishSecondActivation?.({ ok: true, json: async () => ({ versions }) });
    });

    await waitFor(() => {
      expect(fetchWithAuthMock).toHaveBeenCalledWith(
        "/deepspace/chats/conv-1/messages/assistant-versioned/versions/version-1/activate",
        { method: "PATCH" },
      );
      expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
        "assistant:Saved response version 1.",
      );
    });
  });

  it("keeps the old conversation read-only while the selected conversation loads", async () => {
    let resolveSelectedHistory:
      | ((response: {
          ok: boolean;
          json: () => Promise<{ messages: Array<Record<string, unknown>> }>;
        }) => void)
      | null = null;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-conv-1",
                role: "assistant",
                content: "First conversation stays saved.",
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-2/messages") {
        return new Promise((resolve) => {
          resolveSelectedHistory = resolve;
        });
      }
      if (url.endsWith("/queue")) return { ok: true, json: async () => [] };
      return { ok: true, json: async () => ({}) };
    });

    const view = renderChat({ activeConversationId: "conv-1" });
    expect(
      await screen.findByText("assistant:First conversation stays saved."),
    ).toBeInTheDocument();

    view.rerender(
      <AuthProvider>
        <DeepSpaceChatClient activeConversationId="conv-2" />
      </AuthProvider>,
    );

    expect(await screen.findByRole("status")).toHaveTextContent("Loading selected conversation");
    expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
      "assistant:First conversation stays saved.",
    );
    expect(screen.getByTestId("deepspace-thread").parentElement).toHaveAttribute(
      "aria-hidden",
      "true",
    );
    expect(view.container.querySelector(".deepspace-scroll-tracker")).toHaveAttribute("inert");

    const composer = view.container.querySelector('[aria-busy="true"][aria-hidden="true"]');
    expect(composer).toHaveAttribute("inert");
    fireEvent.click(composer!.querySelector("button")!);
    fireEvent.click(composer!.querySelectorAll("button")[1]!);
    expect(startMock).not.toHaveBeenCalled();

    await act(async () => {
      resolveSelectedHistory?.({
        ok: true,
        json: async () => ({
          messages: [
            {
              id: "assistant-conv-2",
              role: "assistant",
              content: "Second conversation is loaded.",
              created_at: new Date().toISOString(),
              metadata_json: {},
            },
          ],
        }),
      });
    });

    expect(await screen.findByText("assistant:Second conversation is loaded.")).toBeInTheDocument();
    expect(screen.queryByText("Loading selected conversation…")).not.toBeInTheDocument();
    expect(view.container.querySelector(".deepspace-scroll-tracker")).not.toHaveAttribute("inert");
  });

  it("restores the server-selected response version when saving a switch fails", async () => {
    const versions = [1, 2].map((versionIndex) => ({
      id: `version-${versionIndex}`,
      version_index: versionIndex,
      content: `Saved response version ${versionIndex}.`,
      source_type: "assistant",
      created_at: new Date().toISOString(),
    }));
    let historyLoads = 0;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        historyLoads += 1;
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-versioned",
                role: "assistant",
                content: versions[1]!.content,
                created_at: new Date().toISOString(),
                active_version_id: "version-2",
                active_version_index: 2,
                version_count: 2,
                versions,
                metadata_json: {},
              },
            ],
          }),
        };
      }
      if (url.includes("/versions/version-1/activate"))
        return { ok: false, json: async () => ({}) };
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    expect(await screen.findByText("assistant:Saved response version 2.")).toBeInTheDocument();
    await waitForSelectedConversationReady();
    const historyLoadsBeforeSwitch = historyLoads;
    fireEvent.click(screen.getByRole("button", { name: "Previous response version" }));

    await waitFor(() => {
      expect(fetchWithAuthMock).toHaveBeenCalledWith(
        "/deepspace/chats/conv-1/messages/assistant-versioned/versions/version-1/activate",
        { method: "PATCH" },
      );
    });
    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveTextContent(
        "assistant:Saved response version 2.",
      );
      expect(historyLoads).toBeGreaterThan(historyLoadsBeforeSwitch);
    });
  });

  it("shows the selected conversation's existing ID in expanded diagnostics", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/operational-summary") {
        return {
          ok: true,
          json: async () => ({
            sample_size: 1,
            failure_rate: 0,
            p50_latency_ms: 220,
            p95_latency_ms: 220,
            providers: [
              {
                provider: "openai:gpt-4.1",
                sample_size: 1,
                failure_rate: 0,
                p50_latency_ms: 220,
                p95_latency_ms: 220,
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    const disclosure = await screen.findByText(/Provider health/);
    fireEvent.click(disclosure.closest("button")!);

    expect(await screen.findByText("conv-1")).toBeInTheDocument();
    expect(fetchWithAuthMock).not.toHaveBeenCalledWith(
      "/deepspace/chats",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("reconnects to an active durable run after a page reload without starting a second run", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "user-running-1",
                role: "user",
                content: "Search recent reports",
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
              {
                id: "assistant-running-1",
                role: "assistant",
                content: "",
                created_at: new Date().toISOString(),
                metadata_json: {
                  status: "streaming",
                  runtime_active: true,
                  client_request_id: "request-running-1",
                },
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "request-running-1",
              prompt: "Search recent reports",
              priority: 0,
              sequence: 1,
              status: "queued",
            },
          ],
        };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(async () => {});

    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({
            conversation_id: "conv-1",
            client_request_id: "request-running-1",
            reconnect: true,
          }),
        }),
      );
    });
    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveAttribute(
        "data-queued-assistant",
        "assistant-running-1",
      );
      expect(screen.queryByLabelText("Queued messages")).not.toBeInTheDocument();
      expect(screen.getByTestId("active-response-controls")).toHaveTextContent("true");
    });
  });

  it("keeps the active queued prompt in the thread instead of listing it twice", async () => {
    let queueRows: Array<Record<string, unknown>> = [];
    let requestId = "";
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => queueRows };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(
      async (_options: unknown, request: { body: { client_request_id: string } }) => {
        requestId = request.body.client_request_id;
      },
    );

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument());
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalled();
    });
    expect(requestId).toBeTruthy();
    expect(queueEventHandler.current).toBeTypeOf("function");

    queueRows = [
      {
        client_request_id: requestId,
        prompt: "hi",
        priority: 0,
        sequence: 1,
        status: "queued",
      },
      {
        client_request_id: "later-request",
        prompt: "Another queued prompt",
        priority: 0,
        sequence: 2,
        status: "queued",
      },
    ];
    act(() => queueEventHandler.current?.({ data: { conversation_id: "conv-1" } }));

    await waitFor(() => {
      expect(
        screen.getByTestId("deepspace-thread").getAttribute("data-queued-assistant"),
      ).toBeTruthy();
      expect(screen.getByLabelText("Queued messages")).toHaveTextContent("Another queued prompt");
    });
    expect(screen.getByTestId("deepspace-thread")).toHaveTextContent("user:hi");
    expect(screen.getByLabelText("Queued messages")).not.toHaveTextContent("hi");

    queueRows = [queueRows[1]!];
    act(() => queueEventHandler.current?.({ data: { conversation_id: "conv-1" } }));

    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveAttribute("data-queued-assistant", "");
      expect(screen.getByLabelText("Queued messages")).toHaveTextContent("Another queued prompt");
    });
  });

  it("refreshes queue events for a conversation created by the stream", async () => {
    let queueRows: Array<Record<string, unknown>> = [];
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => queueRows };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(
      async (options: { onEvent: (event: Record<string, unknown>) => void }) => {
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-created-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
          },
        });
      },
    );

    renderChat();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveAttribute("data-queued-assistant", "");
    });
    queueRows = [
      {
        client_request_id: "follow-up-request",
        prompt: "Follow-up while the worker runs",
        priority: 0,
        sequence: 1,
        status: "queued",
      },
    ];
    act(() => queueEventHandler.current?.({ data: { conversation_id: "conv-1" } }));

    await waitFor(() => {
      expect(screen.getByLabelText("Queued messages")).toHaveTextContent(
        "Follow-up while the worker runs",
      );
    });
  });

  it("never treats a normal composer message as an answer to an older clarification", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-question-1",
                role: "assistant",
                content: "Which format should I use?",
                created_at: new Date().toISOString(),
                metadata_json: {
                  status: "awaiting_user",
                  pending_user_question: {
                    question_id: "question-1",
                    message: "Which format should I use?",
                  },
                  agent_steps: [
                    {
                      id: "question-step-1",
                      type: "ask_user_question",
                      status: "awaiting_approval",
                      data: {
                        question_id: "question-1",
                        message: "Which format should I use?",
                      },
                    },
                  ],
                },
              },
            ],
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument());
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({ message: "hi", conversation_id: "conv-1" }),
        }),
      );
    });
    const body = startMock.mock.calls.at(-1)?.[1]?.body as Record<string, unknown>;
    expect(body.resume_user_question_id).toBeUndefined();
  });

  it("resumes a clarification only from its explicit answer control", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-question-1",
                role: "assistant",
                content: "Which format should I use?",
                created_at: new Date().toISOString(),
                metadata_json: {
                  client_request_id: "question-request-1",
                  status: "awaiting_user",
                  pending_user_question: {
                    question_id: "question-1",
                    message: "Which format should I use?",
                  },
                  agent_steps: [
                    {
                      id: "question-step-1",
                      type: "ask_user_question",
                      status: "awaiting_approval",
                      data: { question_id: "question-1", message: "Which format should I use?" },
                    },
                  ],
                },
              },
            ],
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Answer Clarification" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({
            message: "Markdown",
            client_request_id: "question-request-1",
            resume_user_question_id: "question-1",
          }),
        }),
      );
    });
  });

  it("forwards streamed write-tool markdown to the live note preview and commits the saved note", async () => {
    const onAgentNotePreview = vi.fn();
    const onAgentNoteCommitted = vi.fn();
    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: { message_id: "assistant-1", conversation_id: "conv-1" },
        });
        options.onEvent({
          event: "tool_delta",
          data: {
            step_id: "tool_stream_1_0",
            tool_name: "write",
            text: '{"markdown":"# Live',
          },
        });
        options.onEvent({
          event: "tool_delta",
          data: {
            step_id: "tool_stream_1_0",
            tool_name: "write",
            text: ' note","mode":"replace"}',
          },
        });
        options.onEvent({
          event: "tool_result",
          data: {
            step_id: "tool_stream_1_0",
            tool_name: "write",
            output: JSON.stringify({ content_html: "<h1>Live note</h1>" }),
          },
        });
        options.onEvent({ event: "done", data: {} });
        options.onFinally?.();
      },
    );

    renderChat({
      activeConversationId: "conv-1",
      onAgentNotePreview,
      onAgentNoteCommitted,
    });

    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(onAgentNotePreview).toHaveBeenLastCalledWith({
        conversationId: "conv-1",
        markdown: "# Live note",
        mode: "replace",
        status: "streaming",
      });
      expect(onAgentNoteCommitted).toHaveBeenCalledWith({
        conversationId: "conv-1",
        contentHtml: "<h1>Live note</h1>",
      });
    });
  });

  it("keeps queued work visible without pause or resume controls", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "queued-next",
              prompt: "Run the first pending prompt",
              priority: 0,
              sequence: 1,
              status: "queued",
            },
          ],
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/state") {
        return {
          ok: true,
          json: async () => ({
            paused: true,
            active_request_id: null,
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => {
      expect(screen.getByLabelText("Queued messages")).toHaveTextContent(
        "Run the first pending prompt",
      );
    });
    expect(
      screen.queryByRole("button", { name: /pause queue|resume queue/i }),
    ).not.toBeInTheDocument();
    expect(startMock).not.toHaveBeenCalled();
  });

  it("keeps a retry queued instead of reconnecting before a worker claims it", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-failed",
                role: "assistant",
                content: "",
                metadata_json: {
                  status: "error",
                  client_request_id: "failed-attempt",
                  error_code: "PROVIDER_UNAVAILABLE",
                  error_message: "Provider temporarily unavailable",
                },
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue" && init?.method === "POST") {
        return {
          ok: true,
          json: async () => ({ client_request_id: "retry-attempt" }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "failed-attempt",
              prompt: "Original saved prompt",
              priority: 0,
              sequence: 1,
              status: "failed",
              error: "Provider temporarily unavailable",
            },
            {
              client_request_id: "retry-attempt",
              prompt: "Original saved prompt",
              priority: 1,
              sequence: 2,
              status: "queued",
            },
          ],
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/state") {
        return { ok: true, json: async () => ({ paused: false, active_request_id: null }) };
      }
      if (url === "/deepspace/chats/conv-1/queue/failed-attempt/retry") {
        return {
          ok: true,
          json: async () => ({ client_request_id: "retry-attempt", status: "queued" }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    fireEvent.click(await screen.findByRole("button", { name: "Retry failed-attempt" }));

    await waitFor(() => {
      expect(screen.getByLabelText("Queued messages")).toHaveTextContent("Original saved prompt");
    });
    expect(startMock).not.toHaveBeenCalled();
  });

  it("steers a pending turn without reconnecting until its worker claims it", async () => {
    let activeRequestId: string | null = "active-turn";
    let workerClaimed = false;
    const cancellationBodies: Array<Record<string, unknown>> = [];
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "pending-turn",
              prompt: "Prioritize this pending prompt",
              priority: 0,
              sequence: 2,
              status: "queued",
            },
          ],
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/state") {
        return {
          ok: true,
          json: async () => ({
            paused: false,
            active_request_id: workerClaimed ? "pending-turn" : activeRequestId,
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/pending-turn/steer") {
        return {
          ok: true,
          json: async () => ({
            client_request_id: "pending-turn",
            prompt: "Prioritize this pending prompt",
            priority: 1,
            sequence: 2,
            status: "queued",
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/cancel") {
        cancellationBodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        activeRequestId = null;
        return {
          ok: true,
          status: 204,
          headers: { get: () => "1" },
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => expect(startMock).toHaveBeenCalledTimes(1));
    expect(startMock.mock.calls[0]?.[1]).toMatchObject({
      body: expect.objectContaining({ client_request_id: "active-turn", reconnect: true }),
    });

    fireEvent.click(await screen.findByTitle("Send this queued prompt next"));
    await waitFor(() => expect(cancellationBodies).toEqual([{ client_request_id: "active-turn" }]));
    expect(startMock).toHaveBeenCalledTimes(1);

    workerClaimed = true;
    await act(async () => {
      queueEventHandler.current?.({ data: { conversation_id: "conv-1" } });
      await Promise.resolve();
    });
    await waitFor(() => expect(startMock).toHaveBeenCalledTimes(2));
    expect(startMock.mock.calls[1]?.[1]).toMatchObject({
      body: expect.objectContaining({ client_request_id: "pending-turn", reconnect: true }),
    });
  });

  it("edits a queued prompt through PATCH and keeps it in its original FIFO slot", async () => {
    const queueRows = [
      {
        client_request_id: "first-request",
        prompt: "First queued prompt",
        priority: 0,
        sequence: 1,
        status: "queued",
      },
      {
        client_request_id: "middle-request",
        prompt: "Original middle prompt",
        priority: 0,
        sequence: 2,
        status: "queued",
      },
      {
        client_request_id: "last-request",
        prompt: "Last queued prompt",
        priority: 0,
        sequence: 3,
        status: "queued",
      },
    ];
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue" && !init?.method) {
        return { ok: true, json: async () => queueRows };
      }
      if (url === "/deepspace/chats/conv-1/queue/middle-request" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body)) as { message: string; expected_prompt: string };
        expect(body).toEqual({
          message: "Revised middle prompt",
          expected_prompt: "Original middle prompt",
        });
        return {
          ok: true,
          json: async () => ({
            ...queueRows[1],
            prompt: body.message,
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    fireEvent.click(await screen.findByRole("button", { name: "Set Query" }));
    fireEvent.click(await screen.findByRole("button", { name: "Edit queued message 2" }));

    const composer = screen.getByRole("textbox", { name: "DeepSpace composer draft" });
    expect(composer).toHaveValue("Original middle prompt");
    fireEvent.change(composer, { target: { value: "Revised middle prompt" } });
    // A stale child submit must still update the existing queue row while the
    // parent is in edit mode; it must never start a new DeepSpace request.
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      const queue = screen.getByLabelText("Queued messages");
      expect(queue).toHaveTextContent("First queued prompt");
      expect(queue).toHaveTextContent("Revised middle prompt");
      expect(queue).toHaveTextContent("Last queued prompt");
      expect(composer).toHaveValue("hi");
    });
    expect(
      fetchWithAuthMock.mock.calls.some(
        ([url, init]) =>
          url === "/deepspace/chats/conv-1/queue/middle-request" && init?.method === "PATCH",
      ),
    ).toBe(true);
    expect(startMock).not.toHaveBeenCalled();
  });

  it("can edit and resubmit the same saved prompt repeatedly", async () => {
    let savedPrompt = "Original prompt";
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "user-1",
                role: "user",
                content: savedPrompt,
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
              {
                id: "assistant-1",
                role: "assistant",
                content: `Saved answer for ${savedPrompt}`,
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementation(
      async (
        options: {
          onEvent: (event: Record<string, unknown>) => void;
          onFinally?: () => void;
        },
        args: { endpoint: string; body: Record<string, unknown> },
      ) => {
        savedPrompt = String(args.body.content);
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
            regenerating: true,
          },
        });
        options.onEvent({ event: "delta", data: { text: `Fresh answer for ${savedPrompt}` } });
        options.onEvent({ event: "done", data: { status: "completed" } });
        options.onFinally?.();
      },
    );

    renderChat({ activeConversationId: "conv-1" });
    const thread = await screen.findByTestId("deepspace-thread");
    await waitFor(() => expect(thread).toHaveTextContent("user:Original prompt"));

    for (const [index, revision] of ["First revision", "Second revision"].entries()) {
      fireEvent.click(screen.getByRole("button", { name: "Edit prompt" }));
      const editor = await screen.findByRole("textbox", { name: "Edit prompt draft" });
      fireEvent.change(editor, { target: { value: revision } });
      fireEvent.click(screen.getByRole("button", { name: "Save edited prompt" }));

      await waitFor(() => expect(startMock).toHaveBeenCalledTimes(index + 1));
      expect(startMock.mock.calls[index]?.[1]).toMatchObject({
        endpoint: "/deepspace/chats/conv-1/messages/user-1/edit-and-regenerate/stream",
        body: expect.objectContaining({
          content: revision,
          thinking_enabled: false,
        }),
      });
      await waitFor(() => expect(thread).toHaveTextContent(`user:${revision}`));
    }

    const requestIds = startMock.mock.calls.map(
      ([, args]) => (args as { body: Record<string, unknown> }).body.client_request_id,
    );
    expect(requestIds[0]).toEqual(expect.any(String));
    expect(requestIds[1]).toEqual(expect.any(String));
    expect(requestIds[0]).not.toBe(requestIds[1]);
  });

  it("renders the floating history drawer portalled to document.body below the top bar", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (typeof url === "string" && url.includes("/deepspace/chats/conv-1/messages")) {
        return {
          ok: true,
          json: async () => ({ messages: [], has_more: false }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1", isHistoryOpen: true });

    const sidebar = await screen.findByTestId("mock-chat-sidebar");
    expect(sidebar).toBeInTheDocument();

    const drawerContainer = sidebar.parentElement;
    expect(drawerContainer).not.toBeNull();
    expect(drawerContainer?.className).toContain("top-[5.25rem]");
    expect(drawerContainer?.className).toContain("fixed");
    expect(document.body.contains(drawerContainer)).toBe(true);
  });

  it("does not duplicate the submitted user question after post-stream history reload", async () => {
    let streamFinished = false;
    let postStreamReloadCount = 0;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (typeof url === "string" && url.includes("/deepspace/chats/conv-1/messages")) {
        if (!streamFinished) {
          return {
            ok: true,
            json: async () => ({ messages: [], has_more: false }),
          };
        }
        postStreamReloadCount += 1;
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "server-user-msg-1",
                role: "user",
                content: "any latets infomtion based on tody",
                created_at: "2026-10-27T19:00:00.000Z",
                metadata_json: {},
              },
              {
                id: "server-assistant-msg-1",
                role: "assistant",
                content: "Here is the answer.",
                created_at: "2026-10-27T19:00:01.000Z",
                metadata_json: { status: "ready" },
              },
            ],
            has_more: false,
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: {
            conversation_id: "conv-1",
            message_id: "server-assistant-msg-1",
            started_at: "2026-10-27T19:00:01.000Z",
          },
        });
        options.onEvent({
          event: "delta",
          data: {
            content: "Here is the answer.",
          },
        });
        options.onEvent({
          event: "done",
          data: {},
        });
        streamFinished = true;
        options.onFinally?.();
      },
    );

    renderChat({ activeConversationId: "conv-1" });
    await waitForSelectedConversationReady();

    const textarea = screen.getByLabelText("DeepSpace composer draft");
    fireEvent.change(textarea, { target: { value: "any latets infomtion based on tody" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => expect(startMock).toHaveBeenCalledOnce());
    await waitFor(() => expect(postStreamReloadCount).toBeGreaterThanOrEqual(1));

    const thread = screen.getByTestId("deepspace-thread");
    const userMatches = thread.textContent?.match(/any latets infomtion based on tody/g);
    expect(userMatches).toHaveLength(1);
  });
});
