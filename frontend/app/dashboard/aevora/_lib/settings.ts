import type { Bands, State } from "../_components/voice-orb/engine";

export type VoiceOrbThemeId = "ice" | "monochrome" | "emerald" | "violet" | "custom";
export type AevoraVoiceMode = "native" | "pipeline";

export type AevoraBargeInSensitivity = "high" | "balanced" | "low";

export interface AevoraPipelineConfig {
  sttProviderId: string;
  sttModel: string;
  llmProviderId: string;
  llmModel: string;
  ttsProviderId: string;
  ttsModel: string;
  ttsVoice: string;
  backupSttProviderId?: string;
  backupSttModel?: string;
  backupLlmProviderId?: string;
  backupLlmModel?: string;
  backupTtsProviderId?: string;
  backupTtsModel?: string;
}

export function shouldSendPipelineMicrophoneFrame({
  pipelineMode,
  outputPlaying,
  resumeAfterMs,
  nowMs,
  interruptOnVoice = false,
  echoCancellationEnabled = false,
}: {
  pipelineMode: boolean;
  outputPlaying: boolean;
  resumeAfterMs: number;
  nowMs: number;
  interruptOnVoice?: boolean;
  echoCancellationEnabled?: boolean;
}): boolean {
  if (!pipelineMode) return true;
  if (outputPlaying) return interruptOnVoice && echoCancellationEnabled;
  return !outputPlaying && nowMs >= resumeAfterMs;
}

export function getPipelineMicrophoneResumeDeadline(
  nowMs: number,
  confirmedBargeIn = false,
): number {
  return nowMs + (confirmedBargeIn ? 0 : 650);
}

export function resolveAevoraTransportMode({
  serverWebRtcAvailable,
  browserWebRtcSupported,
}: {
  serverWebRtcAvailable?: boolean;
  browserWebRtcSupported: boolean;
}): "webrtc" | "websocket_pcm" {
  return serverWebRtcAvailable === true && browserWebRtcSupported ? "webrtc" : "websocket_pcm";
}

export function resolveEffectiveAssistantName({
  useCustomAssistantName,
  customAssistantName,
  voiceName,
  voiceLabel,
}: {
  useCustomAssistantName?: boolean;
  customAssistantName?: string;
  voiceName?: string;
  voiceLabel?: string;
}): string {
  const custom = (customAssistantName || "").trim();
  if (useCustomAssistantName && custom) {
    return custom.slice(0, 48);
  }
  const rawLabel = (voiceLabel || "").replace(/\s*\([^)]*\)\s*/g, "").trim();
  if (rawLabel && rawLabel.toLowerCase() !== "default") {
    return rawLabel.slice(0, 48);
  }
  const rawId = (voiceName || "").trim();
  const looksLikeOpaqueId =
    /^\d+$/.test(rawId) ||
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(rawId);
  if (rawId && rawId.toLowerCase() !== "default" && !looksLikeOpaqueId) {
    const cleanId = rawId.replace(/^(af_|am_|bf_|bm_)/i, "").replace(/[-_]+/g, " ").trim();
    if (cleanId) {
      return cleanId.charAt(0).toUpperCase() + cleanId.slice(1);
    }
  }
  return "Aevora";
}

export interface VoiceOrbSettings {
  themeId: VoiceOrbThemeId;
  customColor: string;
  intensity: number;
  particles: number;
  adaptiveQuality: boolean;
  reducedMotion: boolean;
  interruptOnVoice: boolean;
  pipelineEchoSafetyVersion?: 1;
  turnPauseMs?: number;
  bargeInSensitivity?: AevoraBargeInSensitivity;
  useCustomAssistantName?: boolean;
  customAssistantName?: string;
  nativeProviderId?: string;
  nativeModel?: string;
  voiceName: string;
  voiceSelections: Record<string, string>;
  voiceMode?: AevoraVoiceMode;
  pipelineConfig?: AevoraPipelineConfig;
}

export const AEVORA_VOICE_OPTIONS: Array<{ id: string; label: string; gender: string }> = [
  { id: "Aoede", label: "Aoede (Warm Female · Default)", gender: "Female" },
  { id: "Kore", label: "Kore (Clear Female)", gender: "Female" },
  { id: "Leda", label: "Leda (Soft Female)", gender: "Female" },
  { id: "Zephyr", label: "Zephyr (Bright Female)", gender: "Female" },
  { id: "shimmer", label: "Shimmer (OpenAI Female)", gender: "Female" },
  { id: "marin", label: "Marin (OpenAI Female)", gender: "Female" },
  { id: "Puck", label: "Puck (Conversational Male)", gender: "Male" },
  { id: "Charon", label: "Charon (Deep Male)", gender: "Male" },
];

export const VOICE_ORB_SETTINGS_KEY = "averqel_voice_orb_settings_v1";
export const VOICE_ORB_SETTINGS_EVENT = "averqel:voice-orb-settings";

export const VOICE_ORB_THEMES: Record<
  Exclude<VoiceOrbThemeId, "custom">,
  { label: string; rgb: Bands; hex: string }
> = {
  ice: { label: "Ice blue", rgb: [0.43, 0.67, 1], hex: "#6eabff" },
  monochrome: { label: "Monochrome", rgb: [0.95, 0.95, 0.95], hex: "#f2f2f2" },
  emerald: { label: "Emerald", rgb: [0.2, 0.9, 0.6], hex: "#33e699" },
  violet: { label: "Violet", rgb: [0.7, 0.4, 1], hex: "#b366ff" },
};

export const DEFAULT_VOICE_ORB_SETTINGS: VoiceOrbSettings = {
  themeId: "emerald",
  customColor: "#33e699",
  intensity: 1.2,
  particles: 6000,
  adaptiveQuality: true,
  reducedMotion: false,
  interruptOnVoice: false,
  turnPauseMs: 650,
  bargeInSensitivity: "balanced",
  useCustomAssistantName: false,
  customAssistantName: "",
  voiceName: "Aoede",
  voiceSelections: {},
  voiceMode: "native",
  pipelineConfig: {
    sttProviderId: "",
    sttModel: "",
    llmProviderId: "",
    llmModel: "",
    ttsProviderId: "",
    ttsModel: "",
    ttsVoice: "",
  },
};

export const VOICE_ORB_STATE_LEGEND: Array<{
  state: State;
  label: string;
  description: string;
  dotClass: string;
}> = [
  {
    state: "idle",
    label: "Idle",
    description: "Waiting ready for voice input.",
    dotClass: "bg-slate-400 dark:bg-slate-300",
  },
  {
    state: "connecting",
    label: "Connecting",
    description: "Spiral convergence while opening the live voice socket.",
    dotClass: "bg-sky-500 dark:bg-sky-400",
  },
  {
    state: "listening",
    label: "Listening",
    description: "Microphone active; reacts to live Bass, Midrange, and Treble bands.",
    dotClass: "bg-emerald-500 dark:bg-emerald-400",
  },
  {
    state: "thinking",
    label: "Thinking",
    description: "Orbital torus trails while the model reasons.",
    dotClass: "bg-cyan-500 dark:bg-cyan-400",
  },
  {
    state: "speaking",
    label: "Speaking",
    description: "Harmonic wave deformation synced to assistant audio output.",
    dotClass: "bg-blue-500 dark:bg-blue-400",
  },
  {
    state: "duplex",
    label: "Duplex",
    description: "Simultaneous listening and speaking full-duplex mode.",
    dotClass: "bg-teal-500 dark:bg-teal-300",
  },
  {
    state: "searching",
    label: "Searching",
    description: "High-energy ring sweep during web or knowledge lookup.",
    dotClass: "bg-indigo-500 dark:bg-indigo-400",
  },
  {
    state: "coding",
    label: "Coding",
    description: "Structured lattice motion while generating code.",
    dotClass: "bg-violet-500 dark:bg-violet-400",
  },
  {
    state: "executing",
    label: "Executing",
    description: "Focused pulse while running tools or commands.",
    dotClass: "bg-fuchsia-500 dark:bg-fuchsia-400",
  },
  {
    state: "interrupting",
    label: "Interrupting",
    description: "450 ms collapse cancelling current playback on voice barge-in.",
    dotClass: "bg-amber-500 dark:bg-amber-400",
  },
  {
    state: "disconnected",
    label: "Disconnected",
    description: "Session offline or paused.",
    dotClass: "bg-rose-500 dark:bg-rose-400",
  },
];

export function hexToOrbBands(hex: string): Bands {
  const clean = /^#[0-9a-fA-F]{6}$/.test(hex) ? hex : "#33e699";
  return [
    parseInt(clean.slice(1, 3), 16) / 255,
    parseInt(clean.slice(3, 5), 16) / 255,
    parseInt(clean.slice(5, 7), 16) / 255,
  ];
}

export function resolveOrbThemeBands(settings: VoiceOrbSettings): Bands {
  if (settings.themeId === "custom") {
    return hexToOrbBands(settings.customColor);
  }
  return VOICE_ORB_THEMES[settings.themeId]?.rgb ?? VOICE_ORB_THEMES.emerald.rgb;
}

export function loadVoiceOrbSettings(): VoiceOrbSettings {
  if (typeof window === "undefined") return DEFAULT_VOICE_ORB_SETTINGS;
  try {
    const raw = window.localStorage.getItem(VOICE_ORB_SETTINGS_KEY);
    if (!raw) return DEFAULT_VOICE_ORB_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<VoiceOrbSettings>;
    const themeId: VoiceOrbThemeId =
      parsed.themeId &&
      (["ice", "monochrome", "emerald", "violet", "custom"] as const).includes(parsed.themeId)
        ? parsed.themeId
        : DEFAULT_VOICE_ORB_SETTINGS.themeId;
    return {
      themeId,
      customColor:
        typeof parsed.customColor === "string" && /^#[0-9a-fA-F]{6}$/.test(parsed.customColor)
          ? parsed.customColor
          : DEFAULT_VOICE_ORB_SETTINGS.customColor,
      intensity:
        typeof parsed.intensity === "number" && Number.isFinite(parsed.intensity)
          ? Math.min(2, Math.max(0.2, parsed.intensity))
          : DEFAULT_VOICE_ORB_SETTINGS.intensity,
      particles:
        typeof parsed.particles === "number" && Number.isFinite(parsed.particles)
          ? Math.min(20000, Math.max(2000, Math.round(parsed.particles)))
          : DEFAULT_VOICE_ORB_SETTINGS.particles,
      adaptiveQuality:
        typeof parsed.adaptiveQuality === "boolean"
          ? parsed.adaptiveQuality
          : DEFAULT_VOICE_ORB_SETTINGS.adaptiveQuality,
      reducedMotion:
        typeof parsed.reducedMotion === "boolean"
          ? parsed.reducedMotion
          : DEFAULT_VOICE_ORB_SETTINGS.reducedMotion,
      interruptOnVoice:
        parsed.pipelineEchoSafetyVersion === 1 && typeof parsed.interruptOnVoice === "boolean"
          ? parsed.interruptOnVoice
          : false,
      voiceName:
        typeof parsed.voiceName === "string" && parsed.voiceName.trim()
          ? parsed.voiceName.trim()
          : DEFAULT_VOICE_ORB_SETTINGS.voiceName,
      voiceSelections:
        parsed.voiceSelections &&
        typeof parsed.voiceSelections === "object" &&
        !Array.isArray(parsed.voiceSelections)
          ? Object.fromEntries(
              Object.entries(parsed.voiceSelections).filter(
                ([key, value]) =>
                  key.length <= 300 && typeof value === "string" && value.length <= 300,
              ),
            )
          : DEFAULT_VOICE_ORB_SETTINGS.voiceSelections,
      turnPauseMs:
        typeof parsed.turnPauseMs === "number" && Number.isFinite(parsed.turnPauseMs)
          ? Math.min(1800, Math.max(250, Math.round(parsed.turnPauseMs)))
          : DEFAULT_VOICE_ORB_SETTINGS.turnPauseMs,
      bargeInSensitivity:
        parsed.bargeInSensitivity &&
        (["high", "balanced", "low"] as const).includes(parsed.bargeInSensitivity)
          ? parsed.bargeInSensitivity
          : DEFAULT_VOICE_ORB_SETTINGS.bargeInSensitivity,
      useCustomAssistantName:
        typeof parsed.useCustomAssistantName === "boolean"
          ? parsed.useCustomAssistantName
          : DEFAULT_VOICE_ORB_SETTINGS.useCustomAssistantName,
      customAssistantName:
        typeof parsed.customAssistantName === "string"
          ? parsed.customAssistantName.slice(0, 48)
          : DEFAULT_VOICE_ORB_SETTINGS.customAssistantName,
      nativeProviderId:
        typeof parsed.nativeProviderId === "string" ? parsed.nativeProviderId : "",
      nativeModel: typeof parsed.nativeModel === "string" ? parsed.nativeModel : "",
      voiceMode: parsed.voiceMode === "pipeline" ? "pipeline" : "native",
      pipelineConfig:
        parsed.pipelineConfig &&
        typeof parsed.pipelineConfig === "object" &&
        !Array.isArray(parsed.pipelineConfig)
          ? {
              sttProviderId:
                typeof parsed.pipelineConfig.sttProviderId === "string"
                  ? parsed.pipelineConfig.sttProviderId
                  : "",
              sttModel:
                typeof parsed.pipelineConfig.sttModel === "string"
                  ? parsed.pipelineConfig.sttModel
                  : "",
              llmProviderId:
                typeof parsed.pipelineConfig.llmProviderId === "string"
                  ? parsed.pipelineConfig.llmProviderId
                  : "",
              llmModel:
                typeof parsed.pipelineConfig.llmModel === "string"
                  ? parsed.pipelineConfig.llmModel
                  : "",
              ttsProviderId:
                typeof parsed.pipelineConfig.ttsProviderId === "string"
                  ? parsed.pipelineConfig.ttsProviderId
                  : "",
              ttsModel:
                typeof parsed.pipelineConfig.ttsModel === "string"
                  ? parsed.pipelineConfig.ttsModel
                  : "",
              ttsVoice:
                typeof parsed.pipelineConfig.ttsVoice === "string"
                  ? parsed.pipelineConfig.ttsVoice
                  : "",
              backupSttProviderId:
                typeof parsed.pipelineConfig.backupSttProviderId === "string"
                  ? parsed.pipelineConfig.backupSttProviderId
                  : "",
              backupSttModel:
                typeof parsed.pipelineConfig.backupSttModel === "string"
                  ? parsed.pipelineConfig.backupSttModel
                  : "",
              backupLlmProviderId:
                typeof parsed.pipelineConfig.backupLlmProviderId === "string"
                  ? parsed.pipelineConfig.backupLlmProviderId
                  : "",
              backupLlmModel:
                typeof parsed.pipelineConfig.backupLlmModel === "string"
                  ? parsed.pipelineConfig.backupLlmModel
                  : "",
              backupTtsProviderId:
                typeof parsed.pipelineConfig.backupTtsProviderId === "string"
                  ? parsed.pipelineConfig.backupTtsProviderId
                  : "",
              backupTtsModel:
                typeof parsed.pipelineConfig.backupTtsModel === "string"
                  ? parsed.pipelineConfig.backupTtsModel
                  : "",
            }
          : DEFAULT_VOICE_ORB_SETTINGS.pipelineConfig,
    };
  } catch {
    return DEFAULT_VOICE_ORB_SETTINGS;
  }
}

export interface AevoraUiLayout {
  leftOpen: boolean;
  rightOpen: boolean;
  rightPaneWidth: number;
  rightTab: string;
}

const AEVORA_UI_LAYOUT_KEY = "averqel_aevora_ui_layout_v1";

export function loadAevoraUiLayout(): AevoraUiLayout | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(AEVORA_UI_LAYOUT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<AevoraUiLayout>;
    return {
      leftOpen: typeof parsed.leftOpen === "boolean" ? parsed.leftOpen : true,
      rightOpen: typeof parsed.rightOpen === "boolean" ? parsed.rightOpen : true,
      rightPaneWidth:
        typeof parsed.rightPaneWidth === "number" && Number.isFinite(parsed.rightPaneWidth)
          ? Math.max(280, Math.min(640, Math.round(parsed.rightPaneWidth)))
          : 384,
      rightTab: typeof parsed.rightTab === "string" && parsed.rightTab ? parsed.rightTab : "start",
    };
  } catch {
    return null;
  }
}

export function saveAevoraUiLayout(layout: AevoraUiLayout): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(AEVORA_UI_LAYOUT_KEY, JSON.stringify(layout));
  } catch {
    // Ignore storage quota or private-mode failures.
  }
}

export function saveVoiceOrbSettings(next: VoiceOrbSettings): void {
  if (typeof window === "undefined") return;
  try {
    const persisted: VoiceOrbSettings = { ...next, pipelineEchoSafetyVersion: 1 };
    window.localStorage.setItem(VOICE_ORB_SETTINGS_KEY, JSON.stringify(persisted));
    window.dispatchEvent(new CustomEvent(VOICE_ORB_SETTINGS_EVENT, { detail: persisted }));
  } catch {
    // Ignore storage quota or private-mode failures.
  }
}
