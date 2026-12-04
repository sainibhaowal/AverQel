import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  resolveAevoraDiagnosticLevel,
  resolveAevoraDisconnectMessage,
  VoiceAssistantProvider,
} from "@/app/context/VoiceAssistantContext";
import AevoraPage from "@/app/dashboard/aevora/page";
import { isModelEligibleForRole } from "@/app/dashboard/aevora/_components/AevoraPipelinePicker";
import {
  getPipelineMicrophoneResumeDeadline,
  loadVoiceOrbSettings,
  resolveAevoraTransportMode,
  resolveEffectiveAssistantName,
  saveVoiceOrbSettings,
  shouldSendPipelineMicrophoneFrame,
  DEFAULT_VOICE_ORB_SETTINGS,
} from "@/app/dashboard/aevora/_lib/settings";

const listProvidersMock = vi.fn();
const listProviderModelsMock = vi.fn();
const refreshProviderModelsMock = vi.fn();
const listProviderVoiceOptionsMock = vi.fn();
const listSessionsMock = vi.fn();

vi.mock("@/lib/providers-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/providers-api")>();
  return {
    ...actual,
    listProviders: (...args: unknown[]) => listProvidersMock(...args),
    listProviderModels: (...args: unknown[]) => listProviderModelsMock(...args),
    refreshProviderModels: (...args: unknown[]) => refreshProviderModelsMock(...args),
    listProviderVoiceOptions: (...args: unknown[]) => listProviderVoiceOptionsMock(...args),
  };
});

vi.mock("@/app/dashboard/aevora/_lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/dashboard/aevora/_lib/api")>();
  return {
    ...actual,
    listAevoraSessions: (...args: unknown[]) => listSessionsMock(...args),
  };
});

vi.mock("@/app/dashboard/aevora/_components/OrbView", () => ({
  default: () => <div data-testid="voice-orb" />,
}));

vi.mock("@/app/dashboard/aevora/_components/Workspace", () => ({
  default: () => null,
}));

vi.mock("@/app/dashboard/aevora/_components/Sessions", () => ({
  default: () => null,
}));

function makeProvider(
  id: string,
  displayName: string,
  providerType: string,
  options: { supportsChat?: boolean; supportsVoice?: boolean; isLocal?: boolean } = {},
) {
  return {
    id,
    tenant_id: "tenant-1",
    workspace_id: null,
    provider_type: providerType,
    display_name: displayName,
    api_base_url: null,
    auth_mode: "api_key",
    enabled: true,
    is_local: Boolean(options.isLocal),
    supports_chat: Boolean(options.supportsChat),
    supports_embeddings: false,
    supports_voice: Boolean(options.supportsVoice),
    supports_model_listing: true,
    supports_model_install: false,
    default_chat_model: null,
    default_embedding_model: null,
    timeout_seconds: 30,
    priority: 100,
    metadata_json: { supports_voice: Boolean(options.supportsVoice) },
  };
}

describe("Aevora cross-platform voice pipeline picker", () => {
  it("keeps the provider error visible when the WebSocket then closes abnormally", () => {
    expect(resolveAevoraDisconnectMessage(1006, "", "Pipeline LLM failed: invalid API key")).toBe(
      "Pipeline LLM failed: invalid API key",
    );
    expect(resolveAevoraDisconnectMessage(1006, "", null)).toContain(
      "connection was lost unexpectedly (1006)",
    );
  });

  it("marks Pipeline failures and empty stage results as errors in Logs", () => {
    expect(resolveAevoraDiagnosticLevel("failed")).toBe("error");
    expect(resolveAevoraDiagnosticLevel("empty_result")).toBe("error");
    expect(resolveAevoraDiagnosticLevel("empty_response")).toBe("error");
    expect(resolveAevoraDiagnosticLevel("fallback")).toBe("warn");
    expect(resolveAevoraDiagnosticLevel("prewarm_warning")).toBe("warn");
    expect(resolveAevoraDiagnosticLevel("audio_received")).toBe("info");
  });

  it("gates pipeline microphone frames unless barge-in and echo cancellation are both active", () => {
    expect(
      resolveAevoraTransportMode({ serverWebRtcAvailable: true, browserWebRtcSupported: true }),
    ).toBe("webrtc");
    expect(
      resolveAevoraTransportMode({ serverWebRtcAvailable: false, browserWebRtcSupported: true }),
    ).toBe("websocket_pcm");
    expect(getPipelineMicrophoneResumeDeadline(1_000)).toBe(1_650);
    expect(getPipelineMicrophoneResumeDeadline(1_000, true)).toBe(1_000);
    expect(
      shouldSendPipelineMicrophoneFrame({
        pipelineMode: true,
        outputPlaying: true,
        resumeAfterMs: 0,
        nowMs: 1_000,
        interruptOnVoice: false,
      }),
    ).toBe(false);
    expect(
      shouldSendPipelineMicrophoneFrame({
        pipelineMode: true,
        outputPlaying: false,
        resumeAfterMs: 1_350,
        nowMs: 1_200,
        interruptOnVoice: false,
      }),
    ).toBe(false);
    expect(
      shouldSendPipelineMicrophoneFrame({
        pipelineMode: true,
        outputPlaying: false,
        resumeAfterMs: 1_350,
        nowMs: 1_400,
        interruptOnVoice: false,
      }),
    ).toBe(true);
    expect(
      shouldSendPipelineMicrophoneFrame({
        pipelineMode: true,
        outputPlaying: true,
        resumeAfterMs: 2_000,
        nowMs: 1_000,
        interruptOnVoice: true,
        echoCancellationEnabled: false,
      }),
    ).toBe(false);
    expect(
      shouldSendPipelineMicrophoneFrame({
        pipelineMode: true,
        outputPlaying: true,
        resumeAfterMs: 2_000,
        nowMs: 1_000,
        interruptOnVoice: true,
        echoCancellationEnabled: true,
      }),
    ).toBe(true);
    expect(
      shouldSendPipelineMicrophoneFrame({
        pipelineMode: false,
        outputPlaying: true,
        resumeAfterMs: 2_000,
        nowMs: 1_000,
      }),
    ).toBe(true);
  });

  it("resolves assistant identity from voice persona or custom name override", () => {
    expect(
      resolveEffectiveAssistantName({
        useCustomAssistantName: false,
        customAssistantName: "Jarvis",
        voiceName: "Charon",
        voiceLabel: "Charon (Deep Male)",
      }),
    ).toBe("Charon");
    expect(
      resolveEffectiveAssistantName({
        useCustomAssistantName: true,
        customAssistantName: "Jarvis",
        voiceName: "Charon",
        voiceLabel: "Charon (Deep Male)",
      }),
    ).toBe("Jarvis");
    expect(
      resolveEffectiveAssistantName({
        useCustomAssistantName: false,
        voiceName: "af_heart",
      }),
    ).toBe("Heart");
    expect(resolveEffectiveAssistantName({})).toBe("Aevora");
  });

  it("keeps nemotron LLM models eligible while filtering true STT/TTS/embedding models", () => {
    const nimProvider = makeProvider(
      "prov-nim",
      "NVIDIA NIM",
      "nvidia_nim",
    ) as unknown as Parameters<typeof isModelEligibleForRole>[0];
    const baseModel = {
      id: "m1",
      provider_config_id: "prov-nim",
      model_kind: "chat",
      display_name: null,
      context_window: 128000,
      capabilities_json: {},
      is_available: true,
      last_seen_at: null,
    };

    expect(
      isModelEligibleForRole(
        nimProvider,
        { ...baseModel, model_name: "nvidia/llama-3.1-nemotron-70b-instruct" },
        "llm",
      ),
    ).toBe(true);
    expect(
      isModelEligibleForRole(
        nimProvider,
        { ...baseModel, model_name: "nvidia/nemotron-mini-4b-instruct" },
        "llm",
      ),
    ).toBe(true);
    expect(
      isModelEligibleForRole(
        nimProvider,
        { ...baseModel, model_name: "nvidia/parakeet-tdt-0.6b-v2" },
        "stt",
      ),
    ).toBe(true);
    expect(
      isModelEligibleForRole(
        nimProvider,
        { ...baseModel, model_name: "nvidia/parakeet-tdt-0.6b-v2" },
        "llm",
      ),
    ).toBe(false);
  });

  it("persists and restores voiceMode, pipelineConfig, native provider, and voice tuning across reloads", () => {
    window.localStorage.clear();
    saveVoiceOrbSettings({
      ...DEFAULT_VOICE_ORB_SETTINGS,
      voiceMode: "pipeline",
      turnPauseMs: 950,
      bargeInSensitivity: "low",
      useCustomAssistantName: true,
      customAssistantName: "Alex",
      nativeProviderId: "prov-openai",
      nativeModel: "gpt-4o-realtime-preview",
      pipelineConfig: {
        sttProviderId: "builtin-local-stt",
        sttModel: "sherpa-zipformer-en",
        llmProviderId: "prov-nim",
        llmModel: "nvidia/llama-3.1-nemotron-70b-instruct",
        ttsProviderId: "builtin-local-tts",
        ttsModel: "kokoro-int8-en-v0_19",
        ttsVoice: "af_heart",
        backupLlmProviderId: "prov-openai",
        backupLlmModel: "gpt-4o-mini",
      },
    });

    const restored = loadVoiceOrbSettings();
    expect(restored.voiceMode).toBe("pipeline");
    expect(restored.turnPauseMs).toBe(950);
    expect(restored.bargeInSensitivity).toBe("low");
    expect(restored.useCustomAssistantName).toBe(true);
    expect(restored.customAssistantName).toBe("Alex");
    expect(restored.nativeProviderId).toBe("prov-openai");
    expect(restored.nativeModel).toBe("gpt-4o-realtime-preview");
    expect(restored.pipelineConfig?.llmProviderId).toBe("prov-nim");
    expect(restored.pipelineConfig?.llmModel).toBe("nvidia/llama-3.1-nemotron-70b-instruct");
    expect(restored.pipelineConfig?.ttsModel).toBe("kokoro-int8-en-v0_19");
    expect(restored.pipelineConfig?.backupLlmProviderId).toBe("prov-openai");
  });

  it("migrates existing barge-in preferences to the echo-safe default once", () => {
    window.localStorage.setItem(
      "averqel_voice_orb_settings_v1",
      JSON.stringify({ ...DEFAULT_VOICE_ORB_SETTINGS, interruptOnVoice: true }),
    );
    expect(loadVoiceOrbSettings().interruptOnVoice).toBe(false);

    saveVoiceOrbSettings({ ...loadVoiceOrbSettings(), interruptOnVoice: true });
    expect(loadVoiceOrbSettings().interruptOnVoice).toBe(true);
  });

  it("switches to Pipeline mode and strictly filters STT, LLM (including LM Studio), and TTS tiles", async () => {
    window.localStorage.clear();
    listSessionsMock.mockResolvedValue([
      {
        session_id: "sess-1",
        title: "Test",
        messages: [],
        updated_at: "2026-12-02T00:00:00Z",
      },
    ]);
    listProvidersMock.mockResolvedValue([
      makeProvider("prov-gemini", "Google Gemini Live", "gemini_live", { supportsVoice: true }),
      makeProvider("prov-cartesia", "Cartesia", "cartesia", { supportsVoice: true }),
      makeProvider("prov-lmstudio", "LM Studio", "lmstudio", {
        supportsChat: true,
        isLocal: true,
      }),
    ]);
    listProviderModelsMock.mockImplementation(async (providerId: string) => {
      if (providerId === "prov-cartesia") {
        return [
          { model_name: "ink-whisper", display_name: "Ink Whisper (STT)" },
          { model_name: "sonic-3", display_name: "Sonic 3 (TTS)" },
        ];
      }
      if (providerId === "prov-lmstudio") {
        return [{ model_name: "qwen2.5-7b-instruct", display_name: "Qwen 2.5 7B Instruct" }];
      }
      return [{ model_name: "gemini-2.5-flash-native-audio-latest", display_name: "Gemini 2.5" }];
    });
    listProviderVoiceOptionsMock.mockResolvedValue([
      { id: "paige", label: "Paige" },
      { id: "skylar", label: "Skylar" },
    ]);
    refreshProviderModelsMock.mockResolvedValue([
      { model_name: "gemini-2.5-flash-native-audio-latest", display_name: "Gemini 2.5" },
    ]);

    render(
      <VoiceAssistantProvider>
        <AevoraPage />
      </VoiceAssistantProvider>,
    );

    fireEvent.click(await screen.findByRole("button", { name: "Select voice model" }));
    const nativeModelDialog = await screen.findByRole("dialog", { name: "Select voice model" });
    fireEvent.click(
      within(nativeModelDialog).getByRole("button", {
        name: "Refresh models for Google Gemini Live",
      }),
    );
    await waitFor(() => expect(refreshProviderModelsMock).toHaveBeenCalledWith("prov-gemini"));
    expect(await within(nativeModelDialog).findByRole("status")).toHaveTextContent(
      "Updated Google Gemini Live catalog: 1 model returned.",
    );

    const pipelineToggle = await screen.findByRole("button", { name: "Pipeline" });
    fireEvent.click(pipelineToggle);

    const configureBtn = await screen.findByRole("button", {
      name: "Configure cross-platform voice pipeline",
    });
    fireEvent.click(configureBtn);

    expect(screen.getByText("1. Ears (STT)")).toBeInTheDocument();
    expect(screen.getByText("2. Brain (LLM)")).toBeInTheDocument();
    expect(screen.getByText("3. Voice (TTS)")).toBeInTheDocument();

    // 1. Ears (STT) -> only ink-whisper
    fireEvent.click(screen.getByRole("button", { name: "Select 1. Ears (STT) model" }));
    const sttDialog = await screen.findByRole("dialog", { name: "Select 1. Ears (STT)" });
    fireEvent.click(
      within(sttDialog).getByRole("button", {
        name: "Refresh 1. Ears (STT) models for Cartesia",
      }),
    );
    await waitFor(() => expect(refreshProviderModelsMock).toHaveBeenCalledWith("prov-cartesia"));
    expect(await within(sttDialog).findByText("Ink Whisper (STT)")).toBeInTheDocument();
    expect(within(sttDialog).queryByText("Sonic 3 (TTS)")).not.toBeInTheDocument();
    expect(within(sttDialog).queryByText("Qwen 2.5 7B Instruct")).not.toBeInTheDocument();
    fireEvent.click(within(sttDialog).getByText("Ink Whisper (STT)"));

    // 2. Brain (LLM) -> includes LM Studio loaded model, excludes STT/TTS
    fireEvent.click(screen.getByRole("button", { name: "Select 2. Brain (LLM) model" }));
    const llmDialog = await screen.findByRole("dialog", { name: "Select 2. Brain (LLM)" });
    expect(within(llmDialog).getByText("Qwen 2.5 7B Instruct")).toBeInTheDocument();
    expect(within(llmDialog).queryByText("Ink Whisper (STT)")).not.toBeInTheDocument();
    expect(within(llmDialog).queryByText("Sonic 3 (TTS)")).not.toBeInTheDocument();
    fireEvent.click(within(llmDialog).getByText("Qwen 2.5 7B Instruct"));

    // 3. Voice (TTS) -> only sonic-3
    fireEvent.click(screen.getByRole("button", { name: "Select 3. Voice (TTS) model" }));
    const ttsDialog = await screen.findByRole("dialog", { name: "Select 3. Voice (TTS)" });
    fireEvent.click(within(ttsDialog).getByRole("button", { name: /Cartesia/ }));
    expect(within(ttsDialog).getByText("Sonic 3 (TTS)")).toBeInTheDocument();
    expect(within(ttsDialog).queryByText("Ink Whisper (STT)")).not.toBeInTheDocument();
    expect(within(ttsDialog).queryByText("Qwen 2.5 7B Instruct")).not.toBeInTheDocument();
    fireEvent.click(within(ttsDialog).getByText("Sonic 3 (TTS)"));

    const voicePersonaButton = await screen.findByRole("button", { name: "Voice persona: Paige" });
    fireEvent.click(voicePersonaButton);
    const voiceOptions = screen.getByRole("listbox", { name: "Voice persona options" });
    expect(within(voiceOptions).getByRole("option", { name: "Paige" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.click(within(voiceOptions).getByRole("option", { name: "Skylar" }));
    expect(await screen.findByRole("button", { name: "Voice persona: Skylar" })).toBeInTheDocument();

    // Mic button becomes enabled with Start Live Voice
    await waitFor(() => {
      const micBtn = screen.getByRole("button", { name: "Start Live Voice" });
      expect(micBtn).not.toBeDisabled();
    });
  });
});
