import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { VoiceAssistantProvider, useVoiceAssistant } from "@/providers/VoiceAssistantContext";
import { PROVIDERS_CHANGED_EVENT } from "@/lib/api/providers-api";
import { AEVORA_WAKE_WORD_STORAGE_KEY } from "@/lib/wake-word";

const listProvidersMock = vi.fn();
const listProviderModelsMock = vi.fn();
const listProviderVoiceOptionsMock = vi.fn();
const fetchWithAuthMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  void input;
  void init;
  return {
    ok: false,
    json: async () => ({}),
  };
});

vi.mock("@/lib/api/providers-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/providers-api")>();
  return {
    ...actual,
    listProviders: (...args: unknown[]) => listProvidersMock(...args),
    listProviderModels: (...args: unknown[]) => listProviderModelsMock(...args),
    listProviderVoiceOptions: (...args: unknown[]) => listProviderVoiceOptionsMock(...args),
  };
});

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    fetchWithAuth: (input: RequestInfo | URL, init?: RequestInit) => fetchWithAuthMock(input, init),
  };
});

function makeProvider(id: string, displayName: string, providerType: string) {
  return {
    id,
    tenant_id: "tenant-1",
    workspace_id: null,
    provider_type: providerType,
    display_name: displayName,
    api_base_url: null,
    auth_mode: "api_key",
    enabled: true,
    is_local: false,
    supports_chat: false,
    supports_embeddings: false,
    supports_voice: true,
    supports_model_listing: true,
    supports_model_install: false,
    default_chat_model: null,
    default_embedding_model: null,
    timeout_seconds: 30,
    priority: 100,
    metadata_json: { supports_voice: true },
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    secrets: [],
    latest_health: null,
  };
}

function makeModel(providerId: string, modelName: string) {
  return {
    id: `${providerId}-${modelName}`,
    provider_config_id: providerId,
    model_name: modelName,
    model_kind: "voice",
    display_name: modelName,
    context_window: null,
    capabilities_json: {},
    is_available: true,
    last_seen_at: "2026-12-01T00:00:00Z",
  };
}

function VoicePermissionState() {
  const voice = useVoiceAssistant();
  return (
    <>
      <div data-testid="wake-enabled">{String(voice?.wakeWordEnabled)}</div>
      <div data-testid="mic-enabled">{String(voice?.micEnabled)}</div>
      <div data-testid="voice-mode-active">{String(voice?.voiceModeActive)}</div>
      <div data-testid="active-provider">{voice?.activeProvider?.display_name ?? "none"}</div>
      <div data-testid="voice-error">{voice?.voiceError ?? ""}</div>
      <button type="button" onClick={() => void voice?.setWakeWordEnabled(!voice?.wakeWordEnabled)}>
        Toggle wake word
      </button>
      <button type="button" onClick={() => void voice?.toggleMic()}>
        Toggle live voice
      </button>
    </>
  );
}

const originalMediaDevicesDescriptor = Object.getOwnPropertyDescriptor(navigator, "mediaDevices");
const originalSpeechRecognitionDescriptor = Object.getOwnPropertyDescriptor(
  window,
  "SpeechRecognition",
);

function installMediaDevices(getUserMedia: ReturnType<typeof vi.fn>) {
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia },
  });
}

function installSpeechRecognition() {
  const startSpy = vi.fn();
  const stopSpy = vi.fn();
  class MockSpeechRecognition {
    continuous = false;
    interimResults = false;
    lang = "en-US";
    onresult = null;
    onerror = null;
    onend = null;
    start = startSpy;
    stop = stopSpy;
  }
  Object.defineProperty(window, "SpeechRecognition", {
    configurable: true,
    writable: true,
    value: MockSpeechRecognition,
  });
  return { startSpy, stopSpy };
}

function createMicStream() {
  const track = { stop: vi.fn() };
  return {
    track,
    stream: {
      getTracks: () => [track],
      getAudioTracks: () => [],
    } as unknown as MediaStream,
  };
}

afterEach(() => {
  if (originalMediaDevicesDescriptor) {
    Object.defineProperty(navigator, "mediaDevices", originalMediaDevicesDescriptor);
  } else {
    delete (navigator as unknown as { mediaDevices?: unknown }).mediaDevices;
  }
  if (originalSpeechRecognitionDescriptor) {
    Object.defineProperty(window, "SpeechRecognition", originalSpeechRecognitionDescriptor);
  } else {
    delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition;
  }
  window.localStorage.clear();
  vi.clearAllMocks();
});

describe("Aevora microphone and wake-word permission lifecycle", () => {
  it("never starts wake-word listening or requests the microphone on mount from a legacy setting", async () => {
    window.localStorage.setItem(AEVORA_WAKE_WORD_STORAGE_KEY, "true");
    const getUserMedia = vi.fn();
    installMediaDevices(getUserMedia);
    const { startSpy } = installSpeechRecognition();
    listProvidersMock.mockResolvedValue([]);

    render(
      <VoiceAssistantProvider>
        <VoicePermissionState />
      </VoiceAssistantProvider>,
    );

    await waitFor(() =>
      expect(window.localStorage.getItem(AEVORA_WAKE_WORD_STORAGE_KEY)).toBeNull(),
    );
    await waitFor(() => expect(listProvidersMock).toHaveBeenCalled());
    expect(screen.getByTestId("wake-enabled")).toHaveTextContent("false");
    expect(startSpy).not.toHaveBeenCalled();
    expect(getUserMedia).not.toHaveBeenCalled();
  });

  it("requests microphone permission only when wake word is explicitly enabled", async () => {
    const getUserMedia = vi.fn();
    const { track, stream } = createMicStream();
    getUserMedia.mockResolvedValue(stream);
    installMediaDevices(getUserMedia);
    const { startSpy, stopSpy } = installSpeechRecognition();
    listProvidersMock.mockResolvedValue([]);

    render(
      <VoiceAssistantProvider>
        <VoicePermissionState />
      </VoiceAssistantProvider>,
    );
    await waitFor(() => expect(listProvidersMock).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: "Toggle wake word" }));
    await waitFor(() => expect(screen.getByTestId("wake-enabled")).toHaveTextContent("true"));
    await waitFor(() => expect(startSpy).toHaveBeenCalledTimes(1));

    expect(getUserMedia).toHaveBeenCalledWith({ audio: true });
    expect(track.stop).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("voice-error")).toHaveTextContent("");

    fireEvent.click(screen.getByRole("button", { name: "Toggle wake word" }));
    await waitFor(() => expect(screen.getByTestId("wake-enabled")).toHaveTextContent("false"));
    expect(stopSpy).toHaveBeenCalled();
  });

  it("does not restart the wake-word listener when provider data refreshes", async () => {
    const getUserMedia = vi.fn();
    const { stream } = createMicStream();
    getUserMedia.mockResolvedValue(stream);
    installMediaDevices(getUserMedia);
    const { startSpy } = installSpeechRecognition();
    listProvidersMock
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([makeProvider("gemini-1", "Google Gemini Live", "gemini_live")]);
    listProviderModelsMock.mockResolvedValue([makeModel("gemini-1", "gemini-live")]);
    listProviderVoiceOptionsMock.mockResolvedValue([]);

    render(
      <VoiceAssistantProvider>
        <VoicePermissionState />
      </VoiceAssistantProvider>,
    );
    await waitFor(() => expect(listProvidersMock).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: "Toggle wake word" }));
    await waitFor(() => expect(startSpy).toHaveBeenCalledTimes(1));

    await act(async () => {
      window.dispatchEvent(
        new CustomEvent(PROVIDERS_CHANGED_EVENT, { detail: { providerId: "gemini-1" } }),
      );
    });
    await waitFor(() =>
      expect(screen.getByTestId("active-provider")).toHaveTextContent("Google Gemini Live"),
    );
    expect(startSpy).toHaveBeenCalledTimes(1);
  });

  it("keeps wake word off and explains denial when microphone permission is rejected", async () => {
    const denied = Object.assign(new Error("Permission denied"), { name: "NotAllowedError" });
    const getUserMedia = vi.fn().mockRejectedValue(denied);
    installMediaDevices(getUserMedia);
    const { startSpy } = installSpeechRecognition();
    listProvidersMock.mockResolvedValue([]);

    render(
      <VoiceAssistantProvider>
        <VoicePermissionState />
      </VoiceAssistantProvider>,
    );
    await waitFor(() => expect(listProvidersMock).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: "Toggle wake word" }));
    await waitFor(() =>
      expect(screen.getByTestId("voice-error")).toHaveTextContent(/Microphone access was denied/i),
    );
    expect(screen.getByTestId("wake-enabled")).toHaveTextContent("false");
    expect(startSpy).not.toHaveBeenCalled();
  });

  it("requests microphone permission from an explicit live-voice start and reports denial", async () => {
    const denied = Object.assign(new Error("Permission denied"), { name: "NotAllowedError" });
    const getUserMedia = vi.fn().mockRejectedValue(denied);
    installMediaDevices(getUserMedia);
    installSpeechRecognition();
    listProvidersMock.mockResolvedValue([
      makeProvider("gemini-1", "Google Gemini Live", "gemini_live"),
    ]);
    listProviderModelsMock.mockResolvedValue([makeModel("gemini-1", "gemini-live")]);
    listProviderVoiceOptionsMock.mockResolvedValue([]);

    render(
      <VoiceAssistantProvider>
        <VoicePermissionState />
      </VoiceAssistantProvider>,
    );
    await waitFor(() =>
      expect(screen.getByTestId("active-provider")).toHaveTextContent("Google Gemini Live"),
    );
    expect(getUserMedia).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Toggle live voice" }));
    await waitFor(() =>
      expect(screen.getByTestId("voice-error")).toHaveTextContent(/Microphone access was denied/i),
    );
    expect(getUserMedia).toHaveBeenCalledWith({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    expect(fetchWithAuthMock).not.toHaveBeenCalledWith("/voice/aevora/ticket", {
      method: "POST",
    });
    expect(screen.getByTestId("mic-enabled")).toHaveTextContent("false");
    expect(screen.getByTestId("voice-mode-active")).toHaveTextContent("false");
  });
});
