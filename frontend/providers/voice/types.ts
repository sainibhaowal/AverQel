import type { ProviderConfig, ProviderModel, ProviderVoiceOption } from "@/lib/api/providers-api";
import type {
  AevoraPipelineConfig,
  AevoraVoiceMode,
  VoiceOrbSettings,
} from "@/app/dashboard/aevora/_lib/settings";
import type { VoiceOrbBands, VoiceOrbState } from "@/app/dashboard/aevora/_components/OrbView";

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
    }
  | {
      kind: "browser";
      action: string;
      status: string;
      site: string;
      url: string;
      title: string;
      text: string;
      elements: Array<{
        ref: string;
        tag?: string;
        role?: string;
        label?: string;
        input_type?: string;
        href?: string;
        checked?: boolean;
        required?: boolean;
        options?: Array<{ value: string; label: string }>;
      }>;
      remaining_actions: number;
      blocked_site?: string;
      dialog?: string;
    };

export interface AevoraBrowserPendingApproval {
  status: "pending_approval";
  approval_id: string;
  approval_kind: string;
  kind?: string;
  site: string;
  action: string;
  message: string;
  expires_at?: string | null;
  tool_input: Record<string, unknown>;
}

export interface AevoraToolEvent {
  id: string;
  name: string;
  phase: "searching" | "coding" | "executing";
  status: "running" | "done" | "error" | "pending_approval";
  startedAt: number;
  durationMs?: number;
  request?: string;
  displayResult?: AevoraToolDisplayResult;
  pendingApproval?: AevoraBrowserPendingApproval;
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
  /** Legacy persisted key; normalized into toolTimeline on load. */
  toolEvents?: AevoraToolEvent[];
  metrics?: AevoraMessageMetrics;
  feedback?: "up" | "down" | null;
  flagged?: boolean;
  /**
   * Session-persisted transcript metadata.
   */
  metadata_json?: Record<string, unknown>;
}


export interface VoiceAssistantContextValue {
  overlayOpen: boolean;
  minimized: boolean;
  voiceModeActive: boolean;
  micEnabled: boolean;
  micMuted?: boolean;
  setMicMuted?: (muted: boolean) => void;
  toggleMicMute?: () => void;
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
  activeSessionId?: string | null;
  setActiveSessionId?: (sessionId: string | null) => void;
  setEntryFeedback: (id: string, feedback: "up" | "down" | null) => void;
  toggleEntryFlag: (id: string) => void;
  updateTranscriptEntryMetadata: (id: string, patch: Record<string, unknown>) => void;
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
  wakeGateOpen?: boolean;
  setWakeWordEnabled: (enabled: boolean) => Promise<void>;
}
