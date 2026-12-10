"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { fetchWithAuth, getApiBaseUrl } from "@/lib/api";
import {
  listProviderModels,
  listProviders,
  PROVIDERS_CHANGED_EVENT,
  PROVIDER_MODELS_CHANGED_EVENT,
  type ProviderConfig,
  type ProviderModel,
  type ProviderVoiceOption,
  listProviderVoiceOptions,
} from "@/lib/providers-api";
import { providerMatchesInventoryTab } from "@/components/providers/provider-visibility";
import {
  DEFAULT_VOICE_ORB_SETTINGS,
  getPipelineMicrophoneResumeDeadline,
  loadVoiceOrbSettings,
  resolveEffectiveAssistantName,
  saveVoiceOrbSettings,
  shouldSendPipelineMicrophoneFrame,
  VOICE_ORB_SETTINGS_EVENT,
  type AevoraPipelineConfig,
  type AevoraVoiceMode,
  type VoiceOrbSettings,
} from "@/app/dashboard/aevora/_lib/settings";
import {
  AevoraWakeWordListener,
  isWakeWordSupported,
  loadWakeWordEnabled,
  saveWakeWordEnabled,
} from "@/lib/wake-word";
import type { VoiceOrbBands, VoiceOrbState } from "@/app/dashboard/aevora/_components/OrbView";

export const AEVORA_IDENTITY_NAME = "Aevora";
export const AEVORA_IDENTITY_PROMPT =
  "You are Aevora, the voice assistant of DeepSpace by AverQel. When asked who you are, always identify yourself as Aevora from DeepSpace.";

export function resolveAevoraDisconnectMessage(
  closeCode: number,
  closeReason: string,
  serverError: string | null,
): string {
  if (serverError) return serverError;
  if (closeReason) return closeReason;
  if (closeCode === 1006) {
    return "Live voice connection was lost unexpectedly (1006); the server closed without sending an error message.";
  }
  return `Live voice disconnected (${closeCode}).`;
}

export function resolveAevoraDiagnosticLevel(eventName: string): "info" | "warn" | "error" {
  if (["failed", "empty_audio", "empty_result", "empty_response"].includes(eventName)) {
    return "error";
  }
  if (["fallback", "retry", "failover"].includes(eventName) || eventName.endsWith("_warning")) {
    return "warn";
  }
  return "info";
}

export interface AevoraMessageMetrics {
  ttfaMs?: number;
  audioChunks?: number;
  estTokens?: number;
  sttMs?: number;
  llmFirstMs?: number;
  ttsFirstMs?: number;
  totalMs?: number;
}

export type AevoraToolDisplayResult =
  | {
      kind: "web_search";
      query: string;
      results: Array<{
        title: string;
        url: string;
        snippet: string;
        source?: string;
        published_date?: string;
      }>;
    }
  | {
      kind: "web_page";
      url: string;
      title: string;
      content: string;
      links: Array<{ title: string; url: string }>;
      truncated: boolean;
    }
  | { kind: "file_change"; path: string; size_bytes?: number; folder?: boolean }
  | { kind: "image_generation"; prompt: string; image_url?: string }
  | {
      kind: "memory";
      chips: Array<{ id: string; text: string; change: "added" | "updated" | "existing" }>;
    };

export interface AevoraToolEvent {
  id: string;
  name: string;
  phase: "searching" | "coding" | "executing";
  status: "running" | "done" | "error";
  startedAt: number;
  durationMs?: number;
  request?: string;
  displayResult?: AevoraToolDisplayResult;
  error?: string;
}

export interface AevoraDiagnosticEvent {
  id: string;
  ts: string;
  turnId?: number;
  stage: string;
  event: string;
  provider?: string;
  model?: string;
  durationMs?: number;
  detail?: string;
  level: "info" | "warn" | "error";
}

export interface AevoraLatestTurnMetrics {
  sttMs?: number;
  llmFirstMs?: number;
  ttsFirstMs?: number;
  totalMs?: number;
  retries?: number;
  failovers?: number;
  providersUsed?: { stt?: string; llm?: string; tts?: string };
}

export interface AevoraTranscriptBlock {
  kind: "narration" | "markdown";
  text: string;
}

export interface AevoraTranscriptEntry {
  id: string;
  role: "user" | "assistant";
  text: string;
  narration?: string;
  blocks?: AevoraTranscriptBlock[];
  thinking?: string;
  timestamp: string;
  tools?: string[];
  toolTimeline?: AevoraToolEvent[];
  metrics?: AevoraMessageMetrics;
  feedback?: "up" | "down" | null;
  flagged?: boolean;
}

function parseAevoraToolDisplayResult(value: unknown): AevoraToolDisplayResult | undefined {
  if (!value || typeof value !== "object") return undefined;
  const result = value as Record<string, unknown>;
  if (result.kind === "web_search" && typeof result.query === "string") {
    const items = Array.isArray(result.results) ? result.results : [];
    return {
      kind: "web_search",
      query: result.query.slice(0, 240),
      results: items
        .flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const row = item as Record<string, unknown>;
          if (
            typeof row.title !== "string" ||
            typeof row.url !== "string" ||
            typeof row.snippet !== "string"
          )
            return [];
          return [
            {
              title: row.title.slice(0, 240),
              url: row.url.slice(0, 1000),
              snippet: row.snippet.slice(0, 600),
              ...(typeof row.source === "string" ? { source: row.source.slice(0, 100) } : {}),
              ...(typeof row.published_date === "string"
                ? { published_date: row.published_date.slice(0, 40) }
                : {}),
            },
          ];
        })
        .slice(0, 8),
    };
  }
  if (
    result.kind === "web_page" &&
    typeof result.url === "string" &&
    typeof result.content === "string"
  ) {
    const links = Array.isArray(result.links) ? result.links : [];
    return {
      kind: "web_page",
      url: result.url.slice(0, 1000),
      title: typeof result.title === "string" ? result.title.slice(0, 240) : "",
      content: result.content.slice(0, 6000),
      links: links
        .flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const row = item as Record<string, unknown>;
          if (typeof row.url !== "string" || typeof row.title !== "string") return [];
          return [{ title: row.title.slice(0, 200), url: row.url.slice(0, 1000) }];
        })
        .slice(0, 8),
      truncated: result.truncated === true,
    };
  }
  if (result.kind === "file_change" && typeof result.path === "string") {
    return {
      kind: "file_change",
      path: result.path.slice(0, 300),
      ...(typeof result.size_bytes === "number" ? { size_bytes: result.size_bytes } : {}),
      ...(typeof result.folder === "boolean" ? { folder: result.folder } : {}),
    };
  }
  if (result.kind === "image_generation" && typeof result.prompt === "string") {
    return {
      kind: "image_generation",
      prompt: result.prompt.slice(0, 500),
      ...(typeof result.image_url === "string"
        ? { image_url: result.image_url.slice(0, 1000) }
        : {}),
    };
  }
  if (result.kind === "memory") {
    const chips = Array.isArray(result.chips) ? result.chips : [];
    return {
      kind: "memory",
      chips: chips
        .flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const row = item as Record<string, unknown>;
          if (
            typeof row.id !== "string" ||
            typeof row.text !== "string" ||
            !["added", "updated", "existing"].includes(String(row.change))
          )
            return [];
          return [
            {
              id: row.id.slice(0, 120),
              text: row.text.slice(0, 300),
              change: row.change as "added" | "updated" | "existing",
            },
          ];
        })
        .slice(0, 20),
    };
  }
  return undefined;
}

interface VoiceAssistantContextValue {
  overlayOpen: boolean;
  minimized: boolean;
  voiceModeActive: boolean;
  micEnabled: boolean;
  orbState: VoiceOrbState;
  inputBands: VoiceOrbBands;
  outputBands: VoiceOrbBands;
  voiceProviders: ProviderConfig[];
  loadingProviders: boolean;
  loadingModels: boolean;
  selectedProviderId: string;
  activeProvider: ProviderConfig | null;
  availableModels: ProviderModel[];
  voiceModelsByProvider: Record<string, ProviderModel[]>;
  loadingProviderModelIds: string[];
  allProviders?: ProviderConfig[];
  allModelsByProvider?: Record<string, ProviderModel[]>;
  loadingAllProviderModelIds?: string[];
  selectedModel: string;
  selectedVoice: string;
  voiceOptions: ProviderVoiceOption[];
  loadingVoiceOptions: boolean;
  voiceOptionsError: string | null;
  pipelineVoiceOptions?: ProviderVoiceOption[];
  loadingPipelineVoiceOptions?: boolean;
  voiceMode?: AevoraVoiceMode;
  setVoiceMode?: (mode: AevoraVoiceMode) => void;
  pipelineConfig?: AevoraPipelineConfig;
  updatePipelineConfig?: (patch: Partial<AevoraPipelineConfig>) => void;
  orbSettings: VoiceOrbSettings;
  liveTranscript: string;
  transcriptLog: AevoraTranscriptEntry[];
  activeTool: { name: string; phase: string } | null;
  activeThinking: string;
  workspaceRefreshNonce: number;
  voiceError: string | null;
  setSelectedProviderId: (id: string) => void;
  setSelectedModel: (model: string) => void;
  setVoicePersona: (voiceId: string) => void;
  setOrbState: (state: VoiceOrbState) => void;
  refreshProviders: () => Promise<void>;
  sendLiveText: (text: string) => void;
  clearTranscriptLog: () => void;
  loadTranscriptLog: (entries: AevoraTranscriptEntry[]) => void;
  setActiveSessionId?: (sessionId: string | null) => void;
  setEntryFeedback: (id: string, feedback: "up" | "down" | null) => void;
  toggleEntryFlag: (id: string) => void;
  registerTranscriptHandler: (handler: ((text: string) => void | Promise<void>) | null) => void;
  openOverlay: () => void;
  minimizeOverlay: () => void;
  closeAssistant: () => void;
  toggleMic: () => Promise<void>;
  speakText: (text: string) => Promise<void>;
  stopSpeaking: () => void;
  voiceDiagnosticsLogs: AevoraDiagnosticEvent[];
  latestTurnMetrics: AevoraLatestTurnMetrics | null;
  clearDiagnosticsLogs: () => void;
  wakeWordEnabled: boolean;
  wakeWordSupported: boolean;
  setWakeWordEnabled: (enabled: boolean) => void;
}

const VoiceAssistantContext = createContext<VoiceAssistantContextValue | null>(null);

export function VoiceAssistantProvider({ children }: { children: ReactNode }) {
  const [overlayOpen, setOverlayOpen] = useState(false);
  const [minimized, setMinimized] = useState(false);
  const [voiceModeActive, setVoiceModeActive] = useState(false);
  const [micEnabled, setMicEnabled] = useState(false);
  const [wakeWordEnabled, setWakeWordEnabledState] = useState<boolean>(() => loadWakeWordEnabled());
  const wakeWordSupported = useMemo(() => isWakeWordSupported(), []);
  const setWakeWordEnabled = useCallback((enabled: boolean) => {
    setWakeWordEnabledState(enabled);
    saveWakeWordEnabled(enabled);
  }, []);
  const [orbState, setOrbState] = useState<VoiceOrbState>("idle");
  const [inputBands, setInputBands] = useState<VoiceOrbBands>([0, 0, 0]);
  const [outputBands, setOutputBands] = useState<VoiceOrbBands>([0, 0, 0]);
  const [voiceProviders, setVoiceProviders] = useState<ProviderConfig[]>([]);
  const [allProviders, setAllProviders] = useState<ProviderConfig[]>([]);
  const [builtinLocalSttModels, setBuiltinLocalSttModels] = useState<ProviderModel[]>([]);
  const [builtinLocalTtsModels, setBuiltinLocalTtsModels] = useState<
    Array<ProviderModel & { voices?: ProviderVoiceOption[] }>
  >([]);
  const [allModelsByProvider, setAllModelsByProvider] = useState<Record<string, ProviderModel[]>>(
    {},
  );
  const [loadingAllProviderModelIds, setLoadingAllProviderModelIds] = useState<string[]>([]);
  const [pipelineVoiceOptions, setPipelineVoiceOptions] = useState<ProviderVoiceOption[]>([]);
  const [loadingPipelineVoiceOptions, setLoadingPipelineVoiceOptions] = useState(false);
  const [loadingProviders, setLoadingProviders] = useState(false);
  const [loadingActiveModels, setLoadingActiveModels] = useState(false);
  const [selectedProviderId, setSelectedProviderId] = useState("");
  const [activeProviderModels, setActiveProviderModels] = useState<ProviderModel[]>([]);
  const [activeProviderModelsId, setActiveProviderModelsId] = useState("");
  const [voiceModelsByProvider, setVoiceModelsByProvider] = useState<
    Record<string, ProviderModel[]>
  >({});
  const [loadingProviderModelIds, setLoadingProviderModelIds] = useState<string[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [voiceOptions, setVoiceOptions] = useState<ProviderVoiceOption[]>([]);
  const [loadingVoiceOptions, setLoadingVoiceOptions] = useState(false);
  const [voiceOptionsError, setVoiceOptionsError] = useState<string | null>(null);
  const [orbSettings, setOrbSettings] = useState<VoiceOrbSettings>(DEFAULT_VOICE_ORB_SETTINGS);
  const [liveTranscript, setLiveTranscript] = useState("");
  const [transcriptLog, setTranscriptLog] = useState<AevoraTranscriptEntry[]>([]);
  const [activeTool, setActiveTool] = useState<{ name: string; phase: string } | null>(null);
  const [activeThinking, setActiveThinking] = useState("");
  const pendingThinkingRef = useRef("");
  const [workspaceRefreshNonce, setWorkspaceRefreshNonce] = useState(0);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceDiagnosticsLogs, setVoiceDiagnosticsLogs] = useState<AevoraDiagnosticEvent[]>([]);
  const [latestTurnMetrics, setLatestTurnMetrics] = useState<AevoraLatestTurnMetrics | null>(null);
  const appendDiagnosticLog = useCallback(
    (entry: Omit<AevoraDiagnosticEvent, "id" | "ts">) => {
      const item: AevoraDiagnosticEvent = {
        ...entry,
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        ts: new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        }),
      };
      setVoiceDiagnosticsLogs((prev) => [...prev.slice(-249), item]);
    },
    [],
  );
  const clearDiagnosticsLogs = useCallback(() => {
    setVoiceDiagnosticsLogs([]);
    setLatestTurnMetrics(null);
  }, []);
  const providerRequestVersionRef = useRef(0);
  const selectedProviderIdRef = useRef("");
  const [modelRefreshVersion, setModelRefreshVersion] = useState(0);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const sttAudioCtxRef = useRef<AudioContext | null>(null);
  const sttWorkletRef = useRef<AudioWorkletNode | null>(null);
  const sttSocketRef = useRef<WebSocket | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const micRafRef = useRef<number | null>(null);
  const playbackAudioRef = useRef<HTMLAudioElement | null>(null);
  const playbackObjectUrlRef = useRef<string | null>(null);
  const playbackRafRef = useRef<number | null>(null);
  const liveOutputCtxRef = useRef<AudioContext | null>(null);
  const liveOutputAnalyserRef = useRef<AnalyserNode | null>(null);
  const liveSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const liveNextTimeRef = useRef<number>(0);
  const liveModeRef = useRef<boolean>(false);
  const pipelineModeRef = useRef(false);
  const pipelineOutputActiveRef = useRef(false);
  const pipelineMicResumeAfterRef = useRef(0);
  const lastSpokenTextRef = useRef<string>("");
  const transcriptHandlerRef = useRef<((text: string) => void | Promise<void>) | null>(null);
  const turnStartRef = useRef<number>(0);
  const firstAudioAtRef = useRef<number | null>(null);
  const audioChunkCountRef = useRef<number>(0);
  const pendingToolsRef = useRef<string[]>([]);
  const pendingToolEventsRef = useRef<AevoraToolEvent[]>([]);
  const currentAssistantEntryIdRef = useRef<string | null>(null);
  const activeSessionIdRef = useRef<string | null>(null);

  const setActiveSessionId = useCallback((sessionId: string | null) => {
    activeSessionIdRef.current = sessionId;
  }, []);

  useEffect(() => {
    queueMicrotask(() => setOrbSettings(loadVoiceOrbSettings()));
    const syncSettings = () => setOrbSettings(loadVoiceOrbSettings());
    window.addEventListener(VOICE_ORB_SETTINGS_EVENT, syncSettings);
    window.addEventListener("storage", syncSettings);
    return () => {
      window.removeEventListener(VOICE_ORB_SETTINGS_EVENT, syncSettings);
      window.removeEventListener("storage", syncSettings);
    };
  }, []);

  const refreshProviders = useCallback(async () => {
    const requestVersion = ++providerRequestVersionRef.current;
    setLoadingProviders(true);
    try {
      const [items, localSttData, localData] = await Promise.all([
        listProviders(),
        fetchWithAuth("/voice/aevora/local-stt")
          .then(async (res) =>
            res.ok
              ? ((await res.json()) as {
                  provider_id?: string;
                  provider_type?: string;
                  display_name?: string;
                  models?: Array<{ model_name: string; display_name: string }>;
                })
              : null,
          )
          .catch(() => null),
        fetchWithAuth("/voice/aevora/local-tts")
          .then(async (res) => (res.ok ? ((await res.json()) as {
            provider_id?: string;
            provider_type?: string;
            display_name?: string;
            models?: Array<{
              model_name: string;
              display_name: string;
              voices?: ProviderVoiceOption[];
            }>;
          }) : null))
          .catch(() => null),
      ]);
      if (requestVersion !== providerRequestVersionRef.current) return;
      const enabledAll = items.filter((provider) => provider.enabled);
      let nextAllProviders = enabledAll;
      const nowIso = new Date().toISOString();
      const rawLocalModels = Array.isArray(localData?.models) ? localData.models : [];
      if (rawLocalModels.length > 0) {
        const localProviderId = localData?.provider_id || "builtin-local-tts";
        const normalizedLocalModels: Array<ProviderModel & { voices?: ProviderVoiceOption[] }> =
          rawLocalModels.map((item) => ({
            id: `${localProviderId}:${item.model_name}`,
            provider_config_id: localProviderId,
            model_name: item.model_name,
            display_name: item.display_name,
            model_kind: "tts",
            context_window: null,
            max_output_tokens: null,
            capabilities_json: { tts: true, local_cpu: true },
            source: "builtin",
            enabled: true,
            is_available: true,
            last_seen_at: nowIso,
            ...(item.voices ? { voices: item.voices } : {}),
          }));
        setBuiltinLocalTtsModels(normalizedLocalModels);
        const virtualProvider: ProviderConfig = {
          id: localProviderId,
          tenant_id: enabledAll[0]?.tenant_id ?? "",
          workspace_id: null,
          provider_type: localData?.provider_type || "local_tts",
          display_name: localData?.display_name || "Built-in CPU TTS (Local ONNX)",
          api_base_url: null,
          auth_mode: "none",
          enabled: true,
          is_local: true,
          supports_chat: false,
          supports_embeddings: false,
          supports_voice: true,
          supports_model_listing: true,
          supports_model_install: false,
          default_chat_model: null,
          default_embedding_model: null,
          timeout_seconds: 30,
          priority: 50,
          metadata_json: { supports_voice: true, builtin_local_tts: true },
          created_at: nowIso,
          updated_at: nowIso,
          secrets: [],
          latest_health: null,
        };
        nextAllProviders = [virtualProvider, ...nextAllProviders];
      }
      const rawLocalSttModels = Array.isArray(localSttData?.models) ? localSttData.models : [];
      if (rawLocalSttModels.length > 0) {
        const localSttProviderId = localSttData?.provider_id || "builtin-local-stt";
        const normalizedSttModels: ProviderModel[] = rawLocalSttModels.map((item) => ({
          id: `${localSttProviderId}:${item.model_name}`,
          provider_config_id: localSttProviderId,
          model_name: item.model_name,
          display_name: item.display_name,
          model_kind: "stt",
          context_window: null,
          max_output_tokens: null,
          capabilities_json: { stt: true, streaming: true, local_cpu: true },
          source: "builtin",
          enabled: true,
          is_available: true,
          last_seen_at: nowIso,
        }));
        setBuiltinLocalSttModels(normalizedSttModels);
        const virtualSttProvider: ProviderConfig = {
          id: localSttProviderId,
          tenant_id: enabledAll[0]?.tenant_id ?? "",
          workspace_id: null,
          provider_type: localSttData?.provider_type || "local_stt",
          display_name: localSttData?.display_name || "Built-in CPU STT (Streaming ONNX)",
          api_base_url: null,
          auth_mode: "none",
          enabled: true,
          is_local: true,
          supports_chat: false,
          supports_embeddings: false,
          supports_voice: true,
          supports_model_listing: true,
          supports_model_install: false,
          default_chat_model: null,
          default_embedding_model: null,
          timeout_seconds: 30,
          priority: 50,
          metadata_json: { supports_voice: true, builtin_local_stt: true },
          created_at: nowIso,
          updated_at: nowIso,
          secrets: [],
          latest_health: null,
        };
        nextAllProviders = [virtualSttProvider, ...nextAllProviders];
      }
      setAllProviders(nextAllProviders);
      const enabledVoice = enabledAll.filter((provider) =>
        providerMatchesInventoryTab(provider, "voice"),
      );
      setVoiceProviders(enabledVoice);
      setSelectedProviderId((current) => {
        const savedProviderId = loadVoiceOrbSettings().nativeProviderId || "";
        if (current && enabledVoice.some((item) => item.id === current)) return current;
        if (savedProviderId && enabledVoice.some((item) => item.id === savedProviderId)) {
          return savedProviderId;
        }
        return enabledVoice[0]?.id ?? "";
      });
    } catch {
      // Preserve the last known list when a refresh temporarily fails.
    } finally {
      if (requestVersion === providerRequestVersionRef.current) setLoadingProviders(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const refreshVisibleProviders = () => {
      if (document.visibilityState === "visible") void refreshProviders();
    };
    const onModelsChanged = (event: Event) => {
      const providerId = (event as CustomEvent<{ providerId?: string }>).detail?.providerId;
      if (!providerId || providerId === selectedProviderIdRef.current) {
        setModelRefreshVersion((version) => version + 1);
      }
    };

    queueMicrotask(() => {
      if (!cancelled) void refreshProviders();
    });
    window.addEventListener(PROVIDERS_CHANGED_EVENT, refreshVisibleProviders);
    window.addEventListener(PROVIDER_MODELS_CHANGED_EVENT, onModelsChanged);
    window.addEventListener("focus", refreshVisibleProviders);
    document.addEventListener("visibilitychange", refreshVisibleProviders);
    return () => {
      cancelled = true;
      providerRequestVersionRef.current += 1;
      window.removeEventListener(PROVIDERS_CHANGED_EVENT, refreshVisibleProviders);
      window.removeEventListener(PROVIDER_MODELS_CHANGED_EVENT, onModelsChanged);
      window.removeEventListener("focus", refreshVisibleProviders);
      document.removeEventListener("visibilitychange", refreshVisibleProviders);
    };
  }, [refreshProviders]);

  const appendTranscriptChunk = useCallback(
    (role: "user" | "assistant", chunk: string, raw = false) => {
      const cleaned = chunk;
      if (raw ? cleaned.length === 0 : !cleaned.trim()) return;
      if (role === "user") currentAssistantEntryIdRef.current = null;
      setTranscriptLog((prev) => {
        const last = prev[prev.length - 1];
        if (last && last.role === role) {
          if (role === "assistant") currentAssistantEntryIdRef.current = last.id;
          const prevBlocks = last.blocks ?? (last.text ? [{ kind: "markdown" as const, text: last.text }] : []);
          const lastBlock = prevBlocks[prevBlocks.length - 1];
          const nextDelta = raw
            ? cleaned
            : `${!last.text.endsWith(" ") && !cleaned.startsWith(" ") && !/^[.,!?;:'")]/.test(cleaned) ? " " : ""}${cleaned}`;
          const nextBlocks: AevoraTranscriptBlock[] =
            role === "assistant"
              ? lastBlock?.kind === "markdown"
                ? [
                    ...prevBlocks.slice(0, -1),
                    { kind: "markdown", text: `${lastBlock.text}${nextDelta}` },
                  ]
                : [...prevBlocks, { kind: "markdown", text: nextDelta }]
              : prevBlocks;
          if (raw) {
            return [
              ...prev.slice(0, -1),
              { ...last, text: `${last.text}${cleaned}`, blocks: nextBlocks },
            ];
          }
          const merged = `${last.text}${nextDelta}`;
          return [...prev.slice(0, -1), { ...last, text: merged, blocks: nextBlocks }];
        }
        const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        if (role === "assistant") currentAssistantEntryIdRef.current = id;
        const initialText = raw ? cleaned : cleaned.trimStart();
        return [
          ...prev,
          {
            id,
            role,
            text: initialText,
            ...(role === "assistant"
              ? { blocks: [{ kind: "markdown", text: initialText }] }
              : {}),
            timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          },
        ];
      });
    },
    [],
  );

  const appendNarrationChunk = useCallback((chunk: string) => {
    if (!chunk) return;
    setTranscriptLog((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "assistant") {
        currentAssistantEntryIdRef.current = last.id;
        const prevBlocks =
          last.blocks ??
          ([
            ...(last.narration ? [{ kind: "narration" as const, text: last.narration }] : []),
            ...(last.text ? [{ kind: "markdown" as const, text: last.text }] : []),
          ] as AevoraTranscriptBlock[]);
        const lastBlock = prevBlocks[prevBlocks.length - 1];
        const nextBlocks: AevoraTranscriptBlock[] =
          lastBlock?.kind === "narration"
            ? [...prevBlocks.slice(0, -1), { kind: "narration", text: `${lastBlock.text}${chunk}` }]
            : [...prevBlocks, { kind: "narration", text: chunk.trimStart() }];
        return [
          ...prev.slice(0, -1),
          { ...last, narration: `${last.narration ?? ""}${chunk}`, blocks: nextBlocks },
        ];
      }
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      currentAssistantEntryIdRef.current = id;
      const trimmed = chunk.trimStart();
      return [
        ...prev,
        {
          id,
          role: "assistant",
          text: "",
          narration: trimmed,
          blocks: [{ kind: "narration", text: trimmed }],
          timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
      ];
    });
  }, []);

  const clearTranscriptLog = useCallback(() => {
    setTranscriptLog([]);
    setLiveTranscript("");
    currentAssistantEntryIdRef.current = null;
    pendingToolsRef.current = [];
    pendingToolEventsRef.current = [];
  }, []);

  const loadTranscriptLog = useCallback((entries: AevoraTranscriptEntry[]) => {
    setTranscriptLog(entries);
    setLiveTranscript("");
    currentAssistantEntryIdRef.current = null;
    pendingToolsRef.current = [];
    pendingToolEventsRef.current = [];
  }, []);

  const setEntryFeedback = useCallback((id: string, feedback: "up" | "down" | null) => {
    setTranscriptLog((prev) =>
      prev.map((entry) =>
        entry.id === id
          ? { ...entry, feedback: entry.feedback === feedback ? null : feedback }
          : entry,
      ),
    );
  }, []);

  const toggleEntryFlag = useCallback((id: string) => {
    setTranscriptLog((prev) =>
      prev.map((entry) => (entry.id === id ? { ...entry, flagged: !entry.flagged } : entry)),
    );
  }, []);

  const sendLiveText = useCallback(
    (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      turnStartRef.current = performance.now();
      firstAudioAtRef.current = null;
      audioChunkCountRef.current = 0;
      if (liveOutputCtxRef.current?.state === "suspended") {
        void liveOutputCtxRef.current.resume().catch(() => {});
      }
      appendTranscriptChunk("user", trimmed);
      setLiveTranscript(trimmed);
      if (sttSocketRef.current && sttSocketRef.current.readyState === WebSocket.OPEN) {
        sttSocketRef.current.send(JSON.stringify({ type: "text", text: trimmed }));
        setOrbState("thinking");
      } else {
        setVoiceError("Start live voice first to chat directly in this session.");
      }
    },
    [appendTranscriptChunk],
  );

  const activeProvider = useMemo(
    () =>
      voiceProviders.find((item) => item.id === selectedProviderId) ?? voiceProviders[0] ?? null,
    [selectedProviderId, voiceProviders],
  );
  const availableModels = useMemo(
    () => (activeProvider?.id === activeProviderModelsId ? activeProviderModels : []),
    [activeProvider?.id, activeProviderModels, activeProviderModelsId],
  );
  const loadingModels = Boolean(
    activeProvider && (loadingActiveModels || activeProviderModelsId !== activeProvider.id),
  );

  const voiceSelectionKey = activeProvider ? `${activeProvider.id}:${selectedModel}` : "";
  const selectedVoice = useMemo(() => {
    const saved = voiceSelectionKey ? orbSettings.voiceSelections[voiceSelectionKey] : undefined;
    if (saved && voiceOptions.some((voice) => voice.id === saved)) return saved;
    const configuredDefault =
      typeof activeProvider?.metadata_json?.default_voice_id === "string"
        ? activeProvider.metadata_json.default_voice_id
        : "";
    if (configuredDefault && voiceOptions.some((voice) => voice.id === configuredDefault)) {
      return configuredDefault;
    }
    const preferred =
      activeProvider?.provider_type === "openai_live"
        ? selectedModel.toLowerCase().includes("realtime")
          ? "marin"
          : "alloy"
        : "Aoede";
    return voiceOptions.find((voice) => voice.id === preferred)?.id ?? voiceOptions[0]?.id ?? "";
  }, [activeProvider, orbSettings.voiceSelections, selectedModel, voiceOptions, voiceSelectionKey]);

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (cancelled) return;
      if (!activeProvider) {
        setVoiceOptions([]);
        setVoiceOptionsError(null);
        setLoadingVoiceOptions(false);
        return;
      }
      setLoadingVoiceOptions(true);
      setVoiceOptionsError(null);
      void listProviderVoiceOptions(activeProvider.id, selectedModel)
        .then((items) => {
          if (!cancelled) setVoiceOptions(items);
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          setVoiceOptions([]);
          setVoiceOptionsError(
            error instanceof Error ? error.message : "Could not load this provider's voices.",
          );
        })
        .finally(() => {
          if (!cancelled) setLoadingVoiceOptions(false);
        });
    });
    return () => {
      cancelled = true;
    };
  }, [activeProvider, selectedModel]);

  useEffect(() => {
    selectedProviderIdRef.current = activeProvider?.id ?? "";
  }, [activeProvider?.id]);

  useEffect(() => {
    if (!activeProvider) {
      queueMicrotask(() => {
        setActiveProviderModels([]);
        setActiveProviderModelsId("");
        setSelectedModel("");
        setLoadingActiveModels(false);
      });
      return;
    }
    const defaultModel =
      typeof activeProvider.metadata_json?.default_voice_model === "string"
        ? activeProvider.metadata_json.default_voice_model.trim()
        : "";
    queueMicrotask(() => {
      setLoadingActiveModels(true);
      setActiveProviderModels([]);
      setActiveProviderModelsId("");
    });
    let cancelled = false;
    void listProviderModels(activeProvider.id)
      .then((items) => {
        if (cancelled) return;
        setActiveProviderModels(items);
        setActiveProviderModelsId(activeProvider.id);
        setSelectedModel((current) => {
          const savedModel = loadVoiceOrbSettings().nativeModel || "";
          if (current && items.some((item) => item.model_name === current)) return current;
          if (savedModel && items.some((item) => item.model_name === savedModel)) return savedModel;
          if (defaultModel && items.some((item) => item.model_name === defaultModel)) {
            return defaultModel;
          }
          return items[0]?.model_name ?? "";
        });
      })
      .catch(() => {
        if (!cancelled) {
          setActiveProviderModels([]);
          setActiveProviderModelsId(activeProvider.id);
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingActiveModels(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeProvider, modelRefreshVersion]);

  useEffect(() => {
    let cancelled = false;
    const otherProviders = voiceProviders.filter((provider) => provider.id !== activeProvider?.id);
    const providerIds = otherProviders.map((provider) => provider.id);
    queueMicrotask(() => {
      if (!cancelled) setLoadingProviderModelIds(providerIds);
    });

    void Promise.all(
      otherProviders.map(async (provider) => {
        try {
          return [provider.id, await listProviderModels(provider.id)] as const;
        } catch {
          return [provider.id, []] as const;
        }
      }),
    ).then((models) => {
      if (cancelled) return;
      setVoiceModelsByProvider(Object.fromEntries(models));
      setLoadingProviderModelIds([]);
    });

    return () => {
      cancelled = true;
    };
  }, [activeProvider?.id, modelRefreshVersion, voiceProviders]);

  const stopLivePlayback = useCallback((confirmedBargeIn = false) => {
    if (pipelineModeRef.current) {
      pipelineMicResumeAfterRef.current = getPipelineMicrophoneResumeDeadline(
        performance.now(),
        confirmedBargeIn,
      );
    }
    if (pipelineModeRef.current && pipelineOutputActiveRef.current) {
      const socket = sttSocketRef.current;
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "pipeline_playback", active: false }));
      }
      pipelineOutputActiveRef.current = false;
    }
    for (const node of liveSourcesRef.current) {
      try {
        node.stop();
        node.disconnect();
      } catch {
        // Ignore already-stopped AudioBufferSourceNode.
      }
    }
    liveSourcesRef.current.clear();
    if (liveOutputCtxRef.current) {
      liveNextTimeRef.current = liveOutputCtxRef.current.currentTime;
    } else {
      liveNextTimeRef.current = 0;
    }
    setOutputBands([0, 0, 0]);
  }, []);

  const stopSpeaking = useCallback(() => {
    stopLivePlayback();
    if (playbackRafRef.current !== null) {
      cancelAnimationFrame(playbackRafRef.current);
      playbackRafRef.current = null;
    }
    if (playbackAudioRef.current) {
      try {
        playbackAudioRef.current.pause();
        playbackAudioRef.current.currentTime = 0;
      } catch {
        // Ignore audio pause errors.
      }
      playbackAudioRef.current = null;
    }
    if (playbackObjectUrlRef.current) {
      URL.revokeObjectURL(playbackObjectUrlRef.current);
      playbackObjectUrlRef.current = null;
    }
    setOutputBands([0, 0, 0]);
  }, [stopLivePlayback]);

  const stopMic = useCallback(() => {
    if (micRafRef.current !== null) {
      cancelAnimationFrame(micRafRef.current);
      micRafRef.current = null;
    }
    const worklet = sttWorkletRef.current;
    sttWorkletRef.current = null;
    if (worklet) {
      worklet.port.onmessage = null;
      try {
        worklet.disconnect();
      } catch {
        // Ignore worklet disconnect errors.
      }
    }
    const sttCtx = sttAudioCtxRef.current;
    sttAudioCtxRef.current = null;
    if (sttCtx) {
      void sttCtx.close().catch(() => {});
    }
    const socket = sttSocketRef.current;
    sttSocketRef.current = null;
    if (socket) {
      if (socket.readyState === WebSocket.OPEN) {
        try {
          socket.send(JSON.stringify({ type: "stop" }));
        } catch {
          // Ignore stop send failure.
        }
      }
      try {
        socket.close(1000);
      } catch {
        // Ignore socket close failure.
      }
    }
    const stream = micStreamRef.current;
    micStreamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors.
        }
      }
    }
    liveModeRef.current = false;
    stopLivePlayback();
    pipelineModeRef.current = false;
    pipelineOutputActiveRef.current = false;
    pipelineMicResumeAfterRef.current = 0;
    const outCtx = liveOutputCtxRef.current;
    liveOutputCtxRef.current = null;
    liveOutputAnalyserRef.current = null;
    if (outCtx) {
      void outCtx.close().catch(() => {});
    }
    setMicEnabled(false);
    setActiveTool(null);
    setInputBands([0, 0, 0]);
  }, [stopLivePlayback]);

  const closeAssistant = useCallback(() => {
    stopSpeaking();
    stopMic();
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    setVoiceModeActive(false);
    setOverlayOpen(false);
    setMinimized(false);
    setOrbState("idle");
  }, [stopMic, stopSpeaking]);

  const voiceMode: AevoraVoiceMode = orbSettings.voiceMode === "pipeline" ? "pipeline" : "native";
  const pipelineConfig: AevoraPipelineConfig = useMemo(
    () =>
      orbSettings.pipelineConfig ??
      DEFAULT_VOICE_ORB_SETTINGS.pipelineConfig ?? {
        sttProviderId: "",
        sttModel: "",
        llmProviderId: "",
        llmModel: "",
        ttsProviderId: "",
        ttsModel: "",
        ttsVoice: "",
      },
    [orbSettings.pipelineConfig],
  );

  const setVoiceMode = useCallback(
    (mode: AevoraVoiceMode) => {
      const next: VoiceOrbSettings = { ...orbSettings, voiceMode: mode };
      saveVoiceOrbSettings(next);
      setOrbSettings(next);
      if (micEnabled) {
        stopMic();
        setOrbState("idle");
        setVoiceError("Voice mode changed. Start live voice again to apply it.");
      }
    },
    [micEnabled, orbSettings, stopMic],
  );

  const updatePipelineConfig = useCallback(
    (patch: Partial<AevoraPipelineConfig>) => {
      const nextPipeline: AevoraPipelineConfig = { ...pipelineConfig, ...patch };
      const next: VoiceOrbSettings = { ...orbSettings, pipelineConfig: nextPipeline };
      saveVoiceOrbSettings(next);
      setOrbSettings(next);
    },
    [orbSettings, pipelineConfig],
  );

  useEffect(() => {
    let cancelled = false;
    const targetIds = allProviders.map((provider) => provider.id);
    if (targetIds.length === 0) {
      queueMicrotask(() => {
        if (!cancelled) {
          setAllModelsByProvider({});
          setLoadingAllProviderModelIds([]);
        }
      });
      return () => {
        cancelled = true;
      };
    }
    queueMicrotask(() => {
      if (!cancelled) setLoadingAllProviderModelIds(targetIds);
    });
    void Promise.all(
      allProviders.map(async (provider) => {
        if (provider.provider_type === "local_stt") {
          return [provider.id, builtinLocalSttModels] as const;
        }
        if (provider.provider_type === "local_tts") {
          return [provider.id, builtinLocalTtsModels] as const;
        }
        try {
          return [provider.id, await listProviderModels(provider.id)] as const;
        } catch {
          return [provider.id, []] as const;
        }
      }),
    ).then((entries) => {
      if (cancelled) return;
      setAllModelsByProvider(Object.fromEntries(entries));
      setLoadingAllProviderModelIds([]);
    });
    return () => {
      cancelled = true;
    };
  }, [allProviders, builtinLocalSttModels, builtinLocalTtsModels, modelRefreshVersion]);

  useEffect(() => {
    let cancelled = false;
    const ttsProviderId = pipelineConfig.ttsProviderId;
    if (!ttsProviderId) {
      queueMicrotask(() => {
        if (!cancelled) {
          setPipelineVoiceOptions([]);
          setLoadingPipelineVoiceOptions(false);
        }
      });
      return () => {
        cancelled = true;
      };
    }
    if (ttsProviderId === "builtin-local-tts") {
      const matched =
        builtinLocalTtsModels.find((m) => m.model_name === pipelineConfig.ttsModel) ??
        builtinLocalTtsModels[0];
      queueMicrotask(() => {
        if (!cancelled) {
          setPipelineVoiceOptions(matched?.voices ?? []);
          setLoadingPipelineVoiceOptions(false);
        }
      });
      return () => {
        cancelled = true;
      };
    }
    queueMicrotask(() => {
      if (cancelled) return;
      setLoadingPipelineVoiceOptions(true);
      void listProviderVoiceOptions(ttsProviderId, pipelineConfig.ttsModel)
        .then((items) => {
          if (!cancelled) setPipelineVoiceOptions(items);
        })
        .catch(() => {
          if (!cancelled) setPipelineVoiceOptions([]);
        })
        .finally(() => {
          if (!cancelled) setLoadingPipelineVoiceOptions(false);
        });
    });
    return () => {
      cancelled = true;
    };
  }, [builtinLocalTtsModels, pipelineConfig.ttsModel, pipelineConfig.ttsProviderId]);

  const setVoicePersona = useCallback(
    (voiceId: string) => {
      if (!voiceId || !activeProvider || !voiceSelectionKey) return;
      const next: VoiceOrbSettings = {
        ...orbSettings,
        voiceName: voiceId,
        voiceSelections: { ...orbSettings.voiceSelections, [voiceSelectionKey]: voiceId },
      };
      saveVoiceOrbSettings(next);
      setOrbSettings(next);
      if (micEnabled) {
        stopMic();
        setOrbState("idle");
        setVoiceError("Voice changed. Start live voice again to apply it.");
      }
    },
    [activeProvider, micEnabled, orbSettings, stopMic, voiceSelectionKey],
  );

  const chooseProvider = useCallback(
    (providerId: string) => {
      if (providerId !== selectedProviderId && micEnabled) {
        stopMic();
        stopSpeaking();
        setOrbState("idle");
        setVoiceError(null);
      }
      setSelectedProviderId(providerId);
      const nextSettings: VoiceOrbSettings = {
        ...loadVoiceOrbSettings(),
        nativeProviderId: providerId,
      };
      saveVoiceOrbSettings(nextSettings);
      setOrbSettings(nextSettings);
    },
    [micEnabled, selectedProviderId, stopMic, stopSpeaking],
  );

  const chooseModel = useCallback(
    (model: string) => {
      if (model !== selectedModel && micEnabled) {
        stopMic();
        stopSpeaking();
        setOrbState("idle");
        setVoiceError(null);
      }
      setSelectedModel(model);
      const nextSettings: VoiceOrbSettings = {
        ...loadVoiceOrbSettings(),
        nativeModel: model,
      };
      saveVoiceOrbSettings(nextSettings);
      setOrbSettings(nextSettings);
    },
    [micEnabled, selectedModel, stopMic, stopSpeaking],
  );

  useEffect(() => {
    return () => {
      stopSpeaking();
      stopMic();
      if (audioCtxRef.current) {
        void audioCtxRef.current.close().catch(() => {});
      }
    };
  }, [stopMic, stopSpeaking]);

  const ensureAudioContext = useCallback(async () => {
    if (!audioCtxRef.current) {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      audioCtxRef.current = new AudioCtx();
    }
    if (audioCtxRef.current.state === "suspended") {
      await audioCtxRef.current.resume();
    }
    return audioCtxRef.current;
  }, []);

  const registerTranscriptHandler = useCallback(
    (handler: ((text: string) => void | Promise<void>) | null) => {
      transcriptHandlerRef.current = handler;
    },
    [],
  );

  const toggleMic = useCallback(async () => {
    if (micEnabled) {
      stopMic();
      setOrbState("idle");
      return;
    }
    const isPipeline = voiceMode === "pipeline";
    if (isPipeline) {
      if (
        !pipelineConfig.sttProviderId ||
        !pipelineConfig.llmProviderId ||
        !pipelineConfig.ttsProviderId
      ) {
        setVoiceError("Select Ears (STT), Brain (LLM), and Voice (TTS) to start pipeline voice.");
        return;
      }
    } else if (!activeProvider) {
      return;
    }
    pipelineModeRef.current = isPipeline;
    pipelineOutputActiveRef.current = false;
    pipelineMicResumeAfterRef.current = 0;
    setVoiceModeActive(true);
    setVoiceError(null);
    setLiveTranscript("");
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setMicEnabled(true);
      setOrbState("listening");
      return;
    }
    try {
      setOrbState("connecting");
      const isDirectDuplex =
        isPipeline ||
        activeProvider?.provider_type === "gemini_live" ||
        activeProvider?.provider_type === "openai_live" ||
        activeProvider?.provider_type === "groq";
      liveModeRef.current = isDirectDuplex;

      // 1. Obtain short-lived WebSocket ticket (live duplex for Gemini/OpenAI/Pipeline, or STT for legacy)
      const ticketPath = isDirectDuplex ? "/voice/aevora/ticket" : "/deepspace/stt/ticket";
      const ticketRes = await fetchWithAuth(ticketPath, { method: "POST" });
      if (!ticketRes.ok) {
        throw new Error(
          isDirectDuplex
            ? "Could not authorize Aevora live voice session."
            : "Could not authorize Aevora speech recognition.",
        );
      }
      const ticketData = (await ticketRes.json()) as { ticket?: unknown };
      if (typeof ticketData.ticket !== "string" || !ticketData.ticket) {
        throw new Error("Invalid voice session ticket response.");
      }
      const wsPath = isDirectDuplex ? "/voice/aevora/live" : "/deepspace/stt/stream";
      const wsUrlObj = new URL(
        `${getApiBaseUrl().replace(/\/+$/, "")}${wsPath}`,
        window.location.origin,
      );
      wsUrlObj.protocol = wsUrlObj.protocol === "https:" ? "wss:" : "ws:";
      wsUrlObj.searchParams.set("ticket", ticketData.ticket);
      if (isPipeline) {
        wsUrlObj.searchParams.set("mode", "pipeline");
        wsUrlObj.searchParams.set("stt_provider_id", pipelineConfig.sttProviderId);
        if (pipelineConfig.sttModel) {
          wsUrlObj.searchParams.set("stt_model", pipelineConfig.sttModel);
        }
        wsUrlObj.searchParams.set("llm_provider_id", pipelineConfig.llmProviderId);
        if (pipelineConfig.llmModel) {
          wsUrlObj.searchParams.set("llm_model", pipelineConfig.llmModel);
        }
        wsUrlObj.searchParams.set("tts_provider_id", pipelineConfig.ttsProviderId);
        if (pipelineConfig.ttsModel) {
          wsUrlObj.searchParams.set("tts_model", pipelineConfig.ttsModel);
        }
        if (pipelineConfig.backupSttProviderId) {
          wsUrlObj.searchParams.set("backup_stt_provider_id", pipelineConfig.backupSttProviderId);
          if (pipelineConfig.backupSttModel) {
            wsUrlObj.searchParams.set("backup_stt_model", pipelineConfig.backupSttModel);
          }
        }
        if (pipelineConfig.backupLlmProviderId) {
          wsUrlObj.searchParams.set("backup_llm_provider_id", pipelineConfig.backupLlmProviderId);
          if (pipelineConfig.backupLlmModel) {
            wsUrlObj.searchParams.set("backup_llm_model", pipelineConfig.backupLlmModel);
          }
        }
        if (pipelineConfig.backupTtsProviderId) {
          wsUrlObj.searchParams.set("backup_tts_provider_id", pipelineConfig.backupTtsProviderId);
          if (pipelineConfig.backupTtsModel) {
            wsUrlObj.searchParams.set("backup_tts_model", pipelineConfig.backupTtsModel);
          }
        }
        wsUrlObj.searchParams.set(
          "turn_pause_ms",
          String(orbSettings.turnPauseMs ?? 650),
        );
        wsUrlObj.searchParams.set(
          "barge_in_sensitivity",
          orbSettings.bargeInSensitivity ?? "balanced",
        );
        const activePipeVoice = pipelineConfig.ttsVoice || orbSettings.voiceName || "Aoede";
        const activePipeVoiceOpt = pipelineVoiceOptions.find((v) => v.id === activePipeVoice);
        const effectiveAssistantName = resolveEffectiveAssistantName({
          useCustomAssistantName: orbSettings.useCustomAssistantName,
          customAssistantName: orbSettings.customAssistantName,
          voiceName: activePipeVoice,
          voiceLabel: activePipeVoiceOpt?.label,
        });
        wsUrlObj.searchParams.set("voice_name", activePipeVoice);
        wsUrlObj.searchParams.set("assistant_name", effectiveAssistantName);
        if (activeSessionIdRef.current) {
          wsUrlObj.searchParams.set("session_id", activeSessionIdRef.current);
        }
      } else if (isDirectDuplex && activeProvider) {
        const activeNativeVoice = selectedVoice || orbSettings.voiceName || "Aoede";
        const activeNativeVoiceOpt = voiceOptions.find((v) => v.id === activeNativeVoice);
        const effectiveAssistantName = resolveEffectiveAssistantName({
          useCustomAssistantName: orbSettings.useCustomAssistantName,
          customAssistantName: orbSettings.customAssistantName,
          voiceName: activeNativeVoice,
          voiceLabel: activeNativeVoiceOpt?.label,
        });
        wsUrlObj.searchParams.set("provider_id", activeProvider.id);
        wsUrlObj.searchParams.set("voice_name", activeNativeVoice);
        wsUrlObj.searchParams.set("assistant_name", effectiveAssistantName);
        if (selectedModel) {
          wsUrlObj.searchParams.set("model", selectedModel);
        }
        if (activeSessionIdRef.current) {
          wsUrlObj.searchParams.set("session_id", activeSessionIdRef.current);
        }
      }

      // 2. Open microphone with echoCancellation so Aevora can listen in full duplex
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      micStreamRef.current = stream;
      const microphoneTrack = stream.getAudioTracks()[0];
      const microphoneAudioSettings = microphoneTrack?.getSettings();
      const pipelineEchoCancellationEnabled = microphoneAudioSettings?.echoCancellation === true;
      if (isPipeline) {
        appendDiagnosticLog({
          stage: "audio",
          event: "capture_config",
          detail: `echoCancellation=${String(microphoneAudioSettings?.echoCancellation ?? "unknown")}; noiseSuppression=${String(microphoneAudioSettings?.noiseSuppression ?? "unknown")}; bargeIn=${String(orbSettings.interruptOnVoice && pipelineEchoCancellationEnabled)}`,
          level:
            orbSettings.interruptOnVoice && !pipelineEchoCancellationEnabled ? "warn" : "info",
        });
        if (orbSettings.interruptOnVoice && !pipelineEchoCancellationEnabled) {
          appendDiagnosticLog({
            stage: "audio",
            event: "barge_in_disabled",
            detail:
              "This microphone/browser does not report echo cancellation as active. Mic upload is paused during Aevora playback to prevent self-listening.",
            level: "warn",
          });
        }
      }

      // 3. Connect AudioContext + AnalyserNode (for orb FFT) + 16kHz AudioWorklet
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      let sttCtx: AudioContext;
      try {
        sttCtx = new AudioCtx({ sampleRate: 16000 });
      } catch {
        sttCtx = new AudioCtx();
      }
      sttAudioCtxRef.current = sttCtx;
      if (sttCtx.state === "suspended") {
        await sttCtx.resume();
      }
      if (!sttCtx.audioWorklet) {
        throw new Error("AudioWorklet is not supported in this browser.");
      }
      await sttCtx.audioWorklet.addModule("/worklets/stt-pcm-processor.js");

      // Prepare streaming 24 kHz PCM16 playback AudioContext for live duplex mode.
      let outAnalyser: AnalyserNode | null = null;
      if (isDirectDuplex) {
        let outCtx: AudioContext;
        try {
          outCtx = new AudioCtx({ sampleRate: 24000 });
        } catch {
          outCtx = new AudioCtx();
        }
        if (outCtx.state === "suspended") {
          await outCtx.resume();
        }
        liveOutputCtxRef.current = outCtx;
        liveNextTimeRef.current = outCtx.currentTime;
        outAnalyser = outCtx.createAnalyser();
        outAnalyser.fftSize = 256;
        outAnalyser.connect(outCtx.destination);
        liveOutputAnalyserRef.current = outAnalyser;
      }

      const playLivePcmChunk = (b64: string, sampleRate: number) => {
        const outCtx = liveOutputCtxRef.current;
        const analyser = liveOutputAnalyserRef.current;
        if (!outCtx || !analyser) return;
        if (outCtx.state === "suspended") {
          void outCtx.resume().catch(() => {});
        }
        const binary = window.atob(b64);
        const sampleCount = Math.floor(binary.length / 2);
        if (sampleCount <= 0) return;
        const float32 = new Float32Array(sampleCount);
        for (let i = 0; i < sampleCount; i++) {
          const lo = binary.charCodeAt(i * 2);
          const hi = binary.charCodeAt(i * 2 + 1);
          let val = (hi << 8) | lo;
          if (val >= 0x8000) val -= 0x10000;
          float32[i] = val / 32768;
        }
        const buffer = outCtx.createBuffer(1, sampleCount, sampleRate);
        buffer.copyToChannel(float32, 0);
        const src = outCtx.createBufferSource();
        src.buffer = buffer;
        src.connect(analyser);
        if (isPipeline && liveSourcesRef.current.size === 0) {
          pipelineOutputActiveRef.current = true;
          const socket = sttSocketRef.current;
          if (socket?.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "pipeline_playback", active: true }));
          }
        }
        const startAt = Math.max(outCtx.currentTime + 0.015, liveNextTimeRef.current);
        liveNextTimeRef.current = startAt + buffer.duration;
        liveSourcesRef.current.add(src);
        src.onended = () => {
          liveSourcesRef.current.delete(src);
          if (liveSourcesRef.current.size === 0) {
            if (pipelineModeRef.current && pipelineOutputActiveRef.current) {
              const socket = sttSocketRef.current;
              if (socket?.readyState === WebSocket.OPEN) {
                socket.send(JSON.stringify({ type: "pipeline_playback", active: false }));
              }
              pipelineOutputActiveRef.current = false;
              pipelineMicResumeAfterRef.current = getPipelineMicrophoneResumeDeadline(
                performance.now(),
              );
            }
            if (micStreamRef.current) setOrbState("duplex");
          }
        };
        setOrbState("speaking");
        src.start(startAt);
      };

      // 4. Connect WebSocket
      const socket = new WebSocket(wsUrlObj.toString());
      socket.binaryType = "arraybuffer";
      sttSocketRef.current = socket;

      await new Promise<void>((resolve, reject) => {
        let settled = false;
        let lastServerError: string | null = null;
        const timeout = window.setTimeout(() => {
          if (!settled) {
            settled = true;
            reject(new Error("Timed out connecting to Aevora live voice stream."));
          }
        }, 15_000);

        socket.onmessage = (event) => {
          try {
            const msg = JSON.parse(String(event.data)) as {
              type?: string;
              text?: string;
              raw?: boolean;
              webrtcAvailable?: boolean;
              data?: string;
              sampleRate?: number;
              name?: string;
              phase?: string;
              status?: string;
              duration_ms?: number;
              message?: string;
              tool_call_id?: string;
              request?: string;
              display_result?: unknown;
              error?: string;
              metrics?: AevoraLatestTurnMetrics;
              turnId?: number;
              stage?: string;
              event?: string;
              provider?: string;
              model?: string;
              durationMs?: number;
              detail?: string;
              voice?: string;
              providers?: Record<string, { provider?: string; model?: string; backup?: string | null }>;
            };
            if (msg.type === "ready") {
              appendDiagnosticLog({
                stage: "session",
                event: "ready",
                provider: msg.provider,
                model: msg.model,
                detail: msg.providers
                  ? Object.entries(msg.providers)
                      .map(
                        ([role, info]) =>
                          `${role}=${info.provider || "?"}:${info.model || "default"}${info.backup ? ` (backup: ${info.backup})` : ""}`,
                      )
                      .join(" · ")
                  : `voice=${msg.voice || "default"}`,
                level: "info",
              });
              if (!settled) {
                settled = true;
                window.clearTimeout(timeout);
                resolve();
              }
              return;
            }
            if (msg.type === "trajectory") {
              const evtName = msg.event || "step";
              appendDiagnosticLog({
                turnId: msg.turnId,
                stage: msg.stage || "pipeline",
                event: evtName,
                provider: msg.provider,
                model: msg.model,
                durationMs: msg.durationMs,
                detail: msg.detail,
                level: resolveAevoraDiagnosticLevel(evtName),
              });
              return;
            }
            if (msg.type === "interaction_status") {
              if (msg.status === "IN_PROGRESS") setOrbState("thinking");
              return;
            }
            if (msg.type === "thinking" && typeof msg.text === "string" && msg.text) {
              pendingThinkingRef.current += msg.text;
              setActiveThinking(pendingThinkingRef.current);
              setOrbState("thinking");
              return;
            }
            if (msg.type === "tool_call" && typeof msg.name === "string") {
              const phase =
                msg.phase === "searching" || msg.phase === "coding" ? msg.phase : "executing";
              const callId =
                msg.tool_call_id || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
              if (!pendingToolsRef.current.includes(msg.name)) {
                pendingToolsRef.current.push(msg.name);
              }
              const event: AevoraToolEvent = {
                id: callId,
                name: msg.name,
                phase,
                status: "running",
                startedAt: Date.now(),
                ...(typeof msg.request === "string" && msg.request
                  ? { request: msg.request.slice(0, 1000) }
                  : {}),
              };
              pendingToolEventsRef.current.push(event);
              setTranscriptLog((prev) => {
                const currentId = currentAssistantEntryIdRef.current;
                const index = currentId ? prev.findIndex((entry) => entry.id === currentId) : -1;
                if (index >= 0) {
                  const current = prev[index];
                  if (current.role === "assistant") {
                    return prev.map((entry, entryIndex) =>
                      entryIndex === index
                        ? { ...entry, toolTimeline: [...(entry.toolTimeline ?? []), event] }
                        : entry,
                    );
                  }
                }
                const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
                currentAssistantEntryIdRef.current = id;
                return [
                  ...prev,
                  {
                    id,
                    role: "assistant",
                    text: "",
                    timestamp: new Date().toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    }),
                    toolTimeline: [event],
                  },
                ];
              });
              setActiveTool({ name: msg.name, phase });
              setOrbState(phase);
              return;
            }
            if (msg.type === "tool_result" && typeof msg.name === "string") {
              const status = msg.status === "error" ? "error" : "done";
              const durationMs = typeof msg.duration_ms === "number" ? msg.duration_ms : undefined;
              const target = [...pendingToolEventsRef.current]
                .reverse()
                .find(
                  (item) =>
                    item.status === "running" &&
                    (msg.tool_call_id ? item.id === msg.tool_call_id : item.name === msg.name),
                );
              const displayResult = parseAevoraToolDisplayResult(msg.display_result);
              const error = typeof msg.error === "string" ? msg.error.slice(0, 500) : undefined;
              if (target) {
                const updated = {
                  ...target,
                  status,
                  ...(durationMs !== undefined ? { durationMs } : {}),
                  ...(displayResult ? { displayResult } : {}),
                  ...(error ? { error } : {}),
                } satisfies AevoraToolEvent;
                pendingToolEventsRef.current = pendingToolEventsRef.current.map((item) =>
                  item.id === target.id ? updated : item,
                );
                setTranscriptLog((prev) =>
                  prev.map((entry) =>
                    entry.toolTimeline?.some((evt) => evt.id === target.id)
                      ? {
                          ...entry,
                          toolTimeline: entry.toolTimeline?.map((evt) =>
                            evt.id === target.id ? updated : evt,
                          ),
                        }
                      : entry,
                  ),
                );
              }
              const stillRunning = pendingToolEventsRef.current.some(
                (item) => item.status === "running",
              );
              if (!stillRunning) {
                setActiveTool(null);
              }
              return;
            }
            if (msg.type === "workspace_file_updated") {
              setWorkspaceRefreshNonce((n) => n + 1);
              return;
            }
            if (msg.type === "audio" && typeof msg.data === "string") {
              setActiveTool(null);
              if (firstAudioAtRef.current === null && turnStartRef.current > 0) {
                firstAudioAtRef.current = performance.now();
              }
              audioChunkCountRef.current += 1;
              playLivePcmChunk(
                msg.data,
                typeof msg.sampleRate === "number" ? msg.sampleRate : 24000,
              );
              return;
            }
            if (msg.type === "interrupted") {
              appendDiagnosticLog({
                stage: "vad",
                event: "interrupted",
                detail: "Playback stopped by voice barge-in",
                level: "warn",
              });
              setActiveTool(null);
              const interruptedIds = new Set<string>();
              pendingToolEventsRef.current = pendingToolEventsRef.current.map((item) => {
                if (item.status !== "running") return item;
                interruptedIds.add(item.id);
                return {
                  ...item,
                  status: "error",
                  error: "The tool was interrupted before it returned.",
                };
              });
              if (interruptedIds.size > 0) {
                setTranscriptLog((prev) =>
                  prev.map((entry) =>
                    entry.toolTimeline?.some((evt) => interruptedIds.has(evt.id))
                      ? {
                          ...entry,
                          toolTimeline: entry.toolTimeline?.map((evt) =>
                            interruptedIds.has(evt.id)
                              ? {
                                  ...evt,
                                  status: "error",
                                  error: "The tool was interrupted before it returned.",
                                }
                              : evt,
                          ),
                        }
                      : entry,
                  ),
                );
              }
              pendingToolsRef.current = [];
              pendingToolEventsRef.current = [];
              currentAssistantEntryIdRef.current = null;
              // Speech is confirmed; resume now instead of applying the normal echo tail.
              stopLivePlayback(true);
              setOrbState("interrupting");
              window.setTimeout(() => {
                if (micStreamRef.current) setOrbState(isDirectDuplex ? "duplex" : "listening");
              }, 350);
              return;
            }
            if (msg.type === "turn_complete") {
              setActiveTool(null);
              const ttfaMs =
                firstAudioAtRef.current !== null && turnStartRef.current > 0
                  ? Math.round(firstAudioAtRef.current - turnStartRef.current)
                  : undefined;
              const audioChunks = audioChunkCountRef.current || undefined;
              const usedTools = pendingToolsRef.current.length
                ? [...pendingToolsRef.current]
                : undefined;
              const collectedThinking = pendingThinkingRef.current.trim() || undefined;
              const toolTimeline = pendingToolEventsRef.current.length
                ? pendingToolEventsRef.current.map((item) => ({
                    ...item,
                    ...(item.status === "running"
                      ? {
                          status: "error" as const,
                          error: "The tool did not report a result before the turn ended.",
                        }
                      : {}),
                  }))
                : undefined;
              turnStartRef.current = performance.now();
              firstAudioAtRef.current = null;
              audioChunkCountRef.current = 0;
              currentAssistantEntryIdRef.current = null;
              pendingToolsRef.current = [];
              pendingToolEventsRef.current = [];
              pendingThinkingRef.current = "";
              setActiveThinking("");
              setTranscriptLog((prev) => {
                const last = prev[prev.length - 1];
                if (!last || last.role !== "assistant") return prev;
                const estTokens = Math.max(1, Math.round(last.text.length / 4));
                return [
                  ...prev.slice(0, -1),
                  {
                    ...last,
                    thinking: collectedThinking ?? last.thinking,
                    tools: usedTools ?? last.tools,
                    toolTimeline: toolTimeline ?? last.toolTimeline,
                    metrics: {
                      ttfaMs,
                      audioChunks,
                      estTokens,
                      ...(typeof msg.metrics?.sttMs === "number" ? { sttMs: msg.metrics.sttMs } : {}),
                      ...(typeof msg.metrics?.llmFirstMs === "number"
                        ? { llmFirstMs: msg.metrics.llmFirstMs }
                        : {}),
                      ...(typeof msg.metrics?.ttsFirstMs === "number"
                        ? { ttsFirstMs: msg.metrics.ttsFirstMs }
                        : {}),
                      ...(typeof msg.metrics?.totalMs === "number"
                        ? { totalMs: msg.metrics.totalMs }
                        : {}),
                    },
                  },
                ];
              });
              if (msg.metrics) {
                setLatestTurnMetrics({
                  ...msg.metrics,
                  ...(ttfaMs !== undefined && msg.metrics.ttsFirstMs === undefined
                    ? { ttsFirstMs: ttfaMs }
                    : {}),
                });
              }
              if (liveSourcesRef.current.size === 0 && micStreamRef.current) {
                setOrbState(isDirectDuplex ? "duplex" : "listening");
              }
              return;
            }
            if (msg.type === "live_interim" && typeof msg.text === "string") {
              setLiveTranscript(msg.text);
              return;
            }
            if (msg.type === "input_transcript" && typeof msg.text === "string") {
              turnStartRef.current = performance.now();
              firstAudioAtRef.current = null;
              audioChunkCountRef.current = 0;
              setLiveTranscript(msg.text);
              appendTranscriptChunk("user", msg.text);
              return;
            }
            if (msg.type === "spoken_transcript" && typeof msg.text === "string") {
              setLiveTranscript(msg.text);
              appendNarrationChunk(msg.text);
              return;
            }
            if (msg.type === "output_transcript" && typeof msg.text === "string") {
              setLiveTranscript(msg.text);
              appendTranscriptChunk("assistant", msg.text, Boolean(msg.raw));
              return;
            }
            if (msg.type === "interim" && typeof msg.text === "string") {
              setLiveTranscript(msg.text);
              return;
            }
            if (msg.type === "final" && typeof msg.text === "string") {
              const finalText = msg.text.trim();
              if (finalText) {
                setLiveTranscript(finalText);
                const handler = transcriptHandlerRef.current;
                if (handler) {
                  setOrbState("thinking");
                  void Promise.resolve(handler(finalText)).catch(() => {
                    if (micStreamRef.current) setOrbState("listening");
                  });
                }
              }
              return;
            }
            if (msg.type === "error") {
              const errMsg = msg.message || "Voice stream error.";
              lastServerError = errMsg;
              appendDiagnosticLog({
                turnId: msg.turnId,
                stage: msg.stage || "connection",
                event: "failed",
                provider: msg.provider,
                model: msg.model,
                detail: errMsg,
                level: "error",
              });
              if (!settled) {
                settled = true;
                window.clearTimeout(timeout);
                reject(new Error(errMsg));
              } else {
                setVoiceError(errMsg);
              }
            }
          } catch {
            // Ignore malformed JSON frames.
          }
        };

        socket.onerror = () => {
          if (!settled) {
            settled = true;
            window.clearTimeout(timeout);
            reject(new Error("Failed to connect to Aevora voice WebSocket."));
          }
        };

        socket.onclose = (closeEvent) => {
          if (!settled) {
            settled = true;
            window.clearTimeout(timeout);
            reject(new Error(lastServerError || "Voice stream closed before ready."));
          } else if (sttSocketRef.current === socket) {
            if (closeEvent.code !== 1000) {
              setVoiceError(
                resolveAevoraDisconnectMessage(closeEvent.code, closeEvent.reason, lastServerError),
              );
            }
            stopMic();
            setOrbState("disconnected");
          }
        };
      });

      const source = sttCtx.createMediaStreamSource(stream);
      const analyser = sttCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);

      const workletNode = new AudioWorkletNode(sttCtx, "stt-pcm-processor", {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        channelCount: 1,
      });
      const silentGain = sttCtx.createGain();
      silentGain.gain.value = 0;
      sttWorkletRef.current = workletNode;

      workletNode.port.onmessage = (event) => {
        const payload = event.data as { pcmBuffer?: ArrayBuffer } | undefined;
        if (!payload?.pcmBuffer || !sttSocketRef.current) return;
        if (
          !shouldSendPipelineMicrophoneFrame({
            pipelineMode: isPipeline,
            outputPlaying: liveSourcesRef.current.size > 0,
            resumeAfterMs: pipelineMicResumeAfterRef.current,
            nowMs: performance.now(),
            interruptOnVoice: orbSettings.interruptOnVoice,
            echoCancellationEnabled: pipelineEchoCancellationEnabled,
          })
        ) {
          return;
        }
        // In local STT mode, mute mic upload during REST TTS playback to prevent self-echo.
        if (!isDirectDuplex && playbackAudioRef.current && !playbackAudioRef.current.paused) return;
        if (sttSocketRef.current.readyState === WebSocket.OPEN) {
          sttSocketRef.current.send(payload.pcmBuffer);
        }
      };

      source.connect(workletNode);
      workletNode.connect(silentGain);
      silentGain.connect(sttCtx.destination);

      const bins = new Uint8Array(analyser.frequencyBinCount);
      const outBins = outAnalyser ? new Uint8Array(outAnalyser.frequencyBinCount) : null;
      const sampleBands = () => {
        if (!micStreamRef.current) return;
        analyser.getByteFrequencyData(bins);
        const low = bins.slice(0, 8).reduce((acc, v) => acc + v, 0) / (8 * 255);
        const mid = bins.slice(8, 28).reduce((acc, v) => acc + v, 0) / (20 * 255);
        const high = bins.slice(28, 64).reduce((acc, v) => acc + v, 0) / (36 * 255);
        const bands: VoiceOrbBands = [
          Math.min(1, low * 1.6),
          Math.min(1, mid * 1.8),
          Math.min(1, high * 2.0),
        ];
        setInputBands(bands);

        if (outAnalyser && outBins && liveSourcesRef.current.size > 0) {
          outAnalyser.getByteFrequencyData(outBins);
          const oLow = outBins.slice(0, 8).reduce((acc, v) => acc + v, 0) / (8 * 255);
          const oMid = outBins.slice(8, 28).reduce((acc, v) => acc + v, 0) / (20 * 255);
          const oHigh = outBins.slice(28, 64).reduce((acc, v) => acc + v, 0) / (36 * 255);
          setOutputBands([
            Math.min(1, oLow * 1.6),
            Math.min(1, oMid * 1.8),
            Math.min(1, oHigh * 2.0),
          ]);
        }

        if (
          !isDirectDuplex &&
          orbSettings.interruptOnVoice &&
          playbackAudioRef.current &&
          !playbackAudioRef.current.paused &&
          (bands[0] > 0.36 || bands[1] > 0.36)
        ) {
          stopSpeaking();
          setOrbState("interrupting");
          window.setTimeout(() => {
            if (micStreamRef.current) setOrbState("listening");
          }, 450);
        }
        micRafRef.current = requestAnimationFrame(sampleBands);
      };

      setMicEnabled(true);
      setOrbState(isDirectDuplex ? "duplex" : "listening");
      micRafRef.current = requestAnimationFrame(sampleBands);
    } catch (err) {
      setVoiceError(err instanceof Error ? err.message : "Could not start Aevora microphone.");
      stopMic();
      setOrbState("idle");
    }
  }, [
    activeProvider,
    appendDiagnosticLog,
    appendNarrationChunk,
    appendTranscriptChunk,
    micEnabled,
    orbSettings.bargeInSensitivity,
    orbSettings.customAssistantName,
    orbSettings.interruptOnVoice,
    orbSettings.turnPauseMs,
    orbSettings.useCustomAssistantName,
    orbSettings.voiceName,
    pipelineVoiceOptions,
    selectedVoice,
    selectedModel,
    stopLivePlayback,
    stopMic,
    stopSpeaking,
    voiceMode,
    voiceOptions,
    pipelineConfig,
  ]);

  const speakText = useCallback(
    async (text: string) => {
      const cleaned = text.trim();
      const ttsProviderId =
        voiceMode === "pipeline" ? pipelineConfig.ttsProviderId : activeProvider?.id;
      const ttsModel = voiceMode === "pipeline" ? pipelineConfig.ttsModel : selectedModel;
      const ttsVoice =
        voiceMode === "pipeline"
          ? pipelineConfig.ttsVoice || orbSettings.voiceName || "Aoede"
          : selectedVoice || orbSettings.voiceName || "Aoede";
      if (!cleaned || !voiceModeActive || !ttsProviderId) return;
      if (lastSpokenTextRef.current === cleaned) return;
      lastSpokenTextRef.current = cleaned;

      stopSpeaking();
      setOrbState("speaking");

      try {
        const res = await fetchWithAuth("/voice/aevora/synthesize", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            provider_id: ttsProviderId,
            text: cleaned.slice(0, 4000),
            model: ttsModel || null,
            voice_name: ttsVoice,
          }),
        });
        if (!res.ok) {
          setOrbState(micEnabled ? "listening" : "idle");
          return;
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        playbackObjectUrlRef.current = url;
        const audio = new Audio(url);
        playbackAudioRef.current = audio;

        try {
          const ctx = await ensureAudioContext();
          const source = ctx.createMediaElementSource(audio);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 256;
          source.connect(analyser);
          analyser.connect(ctx.destination);
          const bins = new Uint8Array(analyser.frequencyBinCount);
          const pump = () => {
            if (!playbackAudioRef.current || playbackAudioRef.current.paused) return;
            analyser.getByteFrequencyData(bins);
            const low = bins.slice(0, 8).reduce((acc, v) => acc + v, 0) / (8 * 255);
            const mid = bins.slice(8, 28).reduce((acc, v) => acc + v, 0) / (20 * 255);
            const high = bins.slice(28, 64).reduce((acc, v) => acc + v, 0) / (36 * 255);
            setOutputBands([
              Math.min(1, low * 1.6),
              Math.min(1, mid * 1.8),
              Math.min(1, high * 2.0),
            ]);
            playbackRafRef.current = requestAnimationFrame(pump);
          };
          playbackRafRef.current = requestAnimationFrame(pump);
        } catch {
          // Fallback if AudioContext cannot bind media element.
        }

        audio.onended = () => {
          stopSpeaking();
          setOrbState(micEnabled ? "listening" : "idle");
        };
        await audio.play();
      } catch {
        stopSpeaking();
        setOrbState(micEnabled ? "listening" : "idle");
      }
    },
    [
      activeProvider,
      ensureAudioContext,
      micEnabled,
      orbSettings.voiceName,
      pipelineConfig.ttsModel,
      pipelineConfig.ttsProviderId,
      pipelineConfig.ttsVoice,
      selectedVoice,
      selectedModel,
      stopSpeaking,
      voiceMode,
      voiceModeActive,
    ],
  );

  const openOverlay = useCallback(() => {
    setVoiceModeActive(true);
    setMinimized(false);
    setOverlayOpen(true);
  }, []);

  const minimizeOverlay = useCallback(() => {
    setVoiceModeActive(true);
    setOverlayOpen(false);
    setMinimized(true);
  }, []);

  useEffect(() => {
    if (!wakeWordEnabled || !wakeWordSupported || micEnabled || orbState !== "idle") {
      return;
    }
    const listener = new AevoraWakeWordListener(() => {
      void toggleMic();
    });
    listener.start();
    return () => {
      listener.stop();
    };
  }, [wakeWordEnabled, wakeWordSupported, micEnabled, orbState, toggleMic]);

  const value = useMemo<VoiceAssistantContextValue>(
    () => ({
      overlayOpen,
      minimized,
      voiceModeActive,
      micEnabled,
      orbState,
      inputBands,
      outputBands,
      voiceProviders,
      loadingProviders,
      loadingModels,
      selectedProviderId,
      activeProvider,
      availableModels,
      voiceModelsByProvider,
      loadingProviderModelIds,
      allProviders,
      allModelsByProvider,
      loadingAllProviderModelIds,
      selectedModel,
      selectedVoice,
      voiceOptions,
      loadingVoiceOptions,
      voiceOptionsError,
      pipelineVoiceOptions,
      loadingPipelineVoiceOptions,
      voiceMode,
      setVoiceMode,
      pipelineConfig,
      updatePipelineConfig,
      orbSettings,
      liveTranscript,
      transcriptLog,
      activeTool,
      activeThinking,
      workspaceRefreshNonce,
      voiceError,
      setSelectedProviderId: chooseProvider,
      setSelectedModel: chooseModel,
      setVoicePersona,
      setOrbState,
      refreshProviders,
      sendLiveText,
      clearTranscriptLog,
      loadTranscriptLog,
      setActiveSessionId,
      setEntryFeedback,
      toggleEntryFlag,
      registerTranscriptHandler,
      openOverlay,
      minimizeOverlay,
      closeAssistant,
      toggleMic,
      speakText,
      stopSpeaking,
      voiceDiagnosticsLogs,
      latestTurnMetrics,
      clearDiagnosticsLogs,
      wakeWordEnabled,
      wakeWordSupported,
      setWakeWordEnabled,
    }),
    [
      activeProvider,
      activeTool,
      activeThinking,
      availableModels,
      chooseModel,
      chooseProvider,
      clearTranscriptLog,
      closeAssistant,
      inputBands,
      liveTranscript,
      loadTranscriptLog,
      setActiveSessionId,
      loadingProviderModelIds,
      loadingModels,
      loadingProviders,
      micEnabled,
      minimized,
      openOverlay,
      orbSettings,
      orbState,
      outputBands,
      overlayOpen,
      refreshProviders,
      registerTranscriptHandler,
      selectedModel,
      selectedVoice,
      selectedProviderId,
      sendLiveText,
      setEntryFeedback,
      speakText,
      stopSpeaking,
      toggleEntryFlag,
      toggleMic,
      setVoicePersona,
      voiceOptions,
      loadingVoiceOptions,
      voiceOptionsError,
      transcriptLog,
      voiceError,
      voiceModelsByProvider,
      allProviders,
      allModelsByProvider,
      loadingAllProviderModelIds,
      pipelineVoiceOptions,
      loadingPipelineVoiceOptions,
      voiceMode,
      setVoiceMode,
      pipelineConfig,
      updatePipelineConfig,
      voiceModeActive,
      voiceProviders,
      workspaceRefreshNonce,
      minimizeOverlay,
      voiceDiagnosticsLogs,
      latestTurnMetrics,
      clearDiagnosticsLogs,
      wakeWordEnabled,
      wakeWordSupported,
      setWakeWordEnabled,
    ],
  );

  return <VoiceAssistantContext.Provider value={value}>{children}</VoiceAssistantContext.Provider>;
}

export function useVoiceAssistant() {
  return useContext(VoiceAssistantContext);
}
