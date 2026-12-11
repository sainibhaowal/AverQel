"use client";

import { AnimatePresence, motion } from "framer-motion";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AudioLines,
  Info,
  Maximize2,
  Mic,
  MicOff,
  Minimize2,
  Settings2,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ProviderLogo from "@/components/providers/ProviderLogo";
import { providerMatchesInventoryTab } from "@/components/providers/provider-visibility";
import { AEVORA_IDENTITY_NAME, useVoiceAssistant } from "@/app/context/VoiceAssistantContext";
import { listProviders, type ProviderConfig } from "@/lib/providers-api";
import {
  DEFAULT_VOICE_ORB_SETTINGS,
  loadVoiceOrbSettings,
  resolveOrbThemeBands,
  VOICE_ORB_SETTINGS_EVENT,
  VOICE_ORB_STATE_LEGEND,
  VOICE_ORB_THEMES,
  type VoiceOrbSettings,
} from "../_lib/settings";
import styles from "./Overlay.module.css";
import VoiceOrbView, { type VoiceOrbBands, type VoiceOrbState } from "./OrbView";

interface DeepSpaceVoiceAssistantOverlayProps {
  open?: boolean;
  onClose?: () => void;
  onMinimize?: () => void;
}

const STATE_LABELS: Record<VoiceOrbState, string> = {
  idle: "Aevora is ready",
  connecting: "Aevora is connecting…",
  listening: "Aevora is listening…",
  thinking: "Aevora is thinking…",
  speaking: "Aevora is speaking…",
  searching: "Aevora is searching…",
  interrupting: "Interrupted",
  disconnected: "Disconnected",
  duplex: "Full duplex active",
  coding: "Aevora is coding…",
  executing: "Aevora is executing…",
};

export function AevoraGlobalFloatingPill({ isAevoraRoute }: { isAevoraRoute: boolean }) {
  const ctx = useVoiceAssistant();
  const router = useRouter();
  if (!ctx || !ctx.voiceModeActive || isAevoraRoute) return null;

  return (
    <motion.div
      initial={{ opacity: 0, y: 16, scale: 0.94 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 16, scale: 0.94 }}
      data-testid="aevora-global-pill"
      className={styles.floatingPill}
    >
      <span
        className={`h-2.5 w-2.5 rounded-full ${
          ctx.orbState === "speaking"
            ? "animate-pulse bg-teal-500"
            : ctx.orbState === "listening" || ctx.orbState === "duplex"
              ? "animate-pulse bg-emerald-500"
              : ctx.orbState === "thinking"
                ? "animate-pulse bg-sky-500"
                : "bg-emerald-500"
        }`}
      />
      <button
        type="button"
        onClick={() => router.push("/dashboard/aevora")}
        className={styles.pillExpandBtn}
      >
        <span>{AEVORA_IDENTITY_NAME}</span>
        <span className={styles.pillState}>
          ·{" "}
          {ctx.micEnabled && ctx.micMuted
            ? "mic muted"
            : ctx.liveTranscript
              ? ctx.liveTranscript.slice(0, 36)
              : ctx.orbState}
        </span>
        <Maximize2 size={12} className={styles.identityIcon} />
      </button>
      <button
        type="button"
        onClick={() => {
          if (ctx.micEnabled && ctx.toggleMicMute) {
            ctx.toggleMicMute();
          } else {
            void ctx.toggleMic();
          }
        }}
        aria-label={
          ctx.micEnabled
            ? ctx.micMuted
              ? "Unmute Aevora microphone"
              : "Mute Aevora microphone"
            : "Start Aevora live voice"
        }
        title={
          ctx.micEnabled
            ? ctx.micMuted
              ? "Unmute your microphone"
              : "Mute your microphone (Aevora keeps speaking)"
            : "Start live voice"
        }
        className={`${styles.pillActionBtn} ${ctx.micEnabled && !ctx.micMuted ? styles.circleBtnActive : ""}`}
      >
        {ctx.micEnabled && !ctx.micMuted ? <Mic size={13} /> : <MicOff size={13} />}
      </button>
      <button
        type="button"
        onClick={ctx.closeAssistant}
        aria-label="Stop Aevora"
        className={`${styles.pillActionBtn} ${styles.circleBtnDanger}`}
      >
        <X size={13} />
      </button>
    </motion.div>
  );
}

export default function DeepSpaceVoiceAssistantOverlay({
  open: openProp,
  onClose: onCloseProp,
  onMinimize: onMinimizeProp,
}: DeepSpaceVoiceAssistantOverlayProps) {
  const ctx = useVoiceAssistant();
  const open = openProp ?? ctx?.overlayOpen ?? false;
  const onClose = onCloseProp ?? ctx?.closeAssistant ?? (() => {});
  const onMinimize = onMinimizeProp ?? ctx?.minimizeOverlay;

  // Local fallback state when rendered standalone in unit tests without VoiceAssistantProvider
  const [localProviders, setLocalProviders] = useState<ProviderConfig[]>([]);
  const [localLoading, setLocalLoading] = useState(false);
  const [localSelectedId, setLocalSelectedId] = useState("");
  const [localOrbState, setLocalOrbState] = useState<VoiceOrbState>("idle");
  const [localInputBands, setLocalInputBands] = useState<VoiceOrbBands>([0, 0, 0]);
  const [localMicEnabled, setLocalMicEnabled] = useState(false);
  const [localSettings, setLocalSettings] = useState<VoiceOrbSettings>(DEFAULT_VOICE_ORB_SETTINGS);
  const [legendOpen, setLegendOpen] = useState(false);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    if (ctx) return;
    queueMicrotask(() => setLocalSettings(loadVoiceOrbSettings()));
    const handleSettingsChange = () => setLocalSettings(loadVoiceOrbSettings());
    window.addEventListener(VOICE_ORB_SETTINGS_EVENT, handleSettingsChange);
    window.addEventListener("storage", handleSettingsChange);
    return () => {
      window.removeEventListener(VOICE_ORB_SETTINGS_EVENT, handleSettingsChange);
      window.removeEventListener("storage", handleSettingsChange);
    };
  }, [ctx]);

  const stopLocalMicPreview = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    const stream = mediaStreamRef.current;
    mediaStreamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop failure during cleanup.
        }
      }
    }
    const audioCtx = audioCtxRef.current;
    audioCtxRef.current = null;
    if (audioCtx) {
      void audioCtx.close().catch(() => {});
    }
    setLocalMicEnabled(false);
    setLocalInputBands([0, 0, 0]);
    setLocalOrbState("idle");
  }, []);

  useEffect(() => {
    if (ctx) return;
    if (!open) {
      queueMicrotask(() => {
        stopLocalMicPreview();
        setLegendOpen(false);
      });
      return;
    }

    let cancelled = false;
    queueMicrotask(() => setLocalLoading(true));
    void listProviders()
      .then((items) => {
        if (cancelled) return;
        const enabledVoice = items.filter(
          (provider) => provider.enabled && providerMatchesInventoryTab(provider, "voice"),
        );
        setLocalProviders(enabledVoice);
        setLocalSelectedId((current) => {
          if (current && enabledVoice.some((item) => item.id === current)) return current;
          return enabledVoice[0]?.id ?? "";
        });
      })
      .catch(() => {
        if (!cancelled) setLocalProviders([]);
      })
      .finally(() => {
        if (!cancelled) setLocalLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [ctx, open, stopLocalMicPreview]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose, open]);

  useEffect(() => {
    return () => {
      stopLocalMicPreview();
    };
  }, [stopLocalMicPreview]);

  const voiceProviders = ctx ? ctx.voiceProviders : localProviders;
  const loadingProviders = ctx ? ctx.loadingProviders : localLoading;
  const selectedProviderId = ctx ? ctx.selectedProviderId : localSelectedId;
  const setSelectedProviderId = ctx ? ctx.setSelectedProviderId : setLocalSelectedId;
  const orbState = ctx ? ctx.orbState : localOrbState;
  const setOrbState = ctx ? ctx.setOrbState : setLocalOrbState;
  const inputBands = ctx ? ctx.inputBands : localInputBands;
  const outputBands = ctx ? ctx.outputBands : ([0, 0, 0] as VoiceOrbBands);
  const micEnabled = ctx ? ctx.micEnabled : localMicEnabled;
  const orbSettings = ctx ? ctx.orbSettings : localSettings;

  const activeProvider = useMemo(
    () => voiceProviders.find((item) => item.id === selectedProviderId) ?? voiceProviders[0] ?? null,
    [selectedProviderId, voiceProviders],
  );

  const activeVoiceModel = useMemo(() => {
    const model = activeProvider?.metadata_json?.default_voice_model;
    return typeof model === "string" && model.trim() ? model.trim() : null;
  }, [activeProvider]);

  const themeBands = useMemo(() => resolveOrbThemeBands(orbSettings), [orbSettings]);
  const activeThemeLabel =
    orbSettings.themeId === "custom"
      ? `Custom (${orbSettings.customColor})`
      : VOICE_ORB_THEMES[orbSettings.themeId].label;

  const handleToggleMic = useCallback(async () => {
    if (ctx) {
      await ctx.toggleMic();
      return;
    }
    if (localMicEnabled) {
      stopLocalMicPreview();
      return;
    }
    if (!activeProvider) return;
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setLocalOrbState("listening");
      setLocalMicEnabled(true);
      return;
    }
    try {
      setLocalOrbState("connecting");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const audioCtx = new AudioCtx();
      audioCtxRef.current = audioCtx;
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const bins = new Uint8Array(analyser.frequencyBinCount);

      const sampleBands = () => {
        if (!mediaStreamRef.current) return;
        analyser.getByteFrequencyData(bins);
        const low = bins.slice(0, 8).reduce((acc, v) => acc + v, 0) / (8 * 255);
        const mid = bins.slice(8, 28).reduce((acc, v) => acc + v, 0) / (20 * 255);
        const high = bins.slice(28, 64).reduce((acc, v) => acc + v, 0) / (36 * 255);
        setLocalInputBands([
          Math.min(1, low * 1.6),
          Math.min(1, mid * 1.8),
          Math.min(1, high * 2.0),
        ]);
        rafRef.current = requestAnimationFrame(sampleBands);
      };

      setLocalMicEnabled(true);
      setLocalOrbState("listening");
      rafRef.current = requestAnimationFrame(sampleBands);
    } catch {
      stopLocalMicPreview();
    }
  }, [activeProvider, ctx, localMicEnabled, stopLocalMicPreview]);

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className={styles.backdrop}
          data-testid="deepspace-voice-assistant-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="Aevora Voice Assistant"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              if (onMinimize) onMinimize();
              else onClose();
            }
          }}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 12 }}
            transition={{ type: "spring", stiffness: 360, damping: 28 }}
            className={styles.panel}
          >
            {/* Header */}
            <div className={styles.header}>
              <div className={styles.identityPill}>
                <AudioLines size={13} className={styles.identityIcon} />
                <span className={styles.identityName}>{AEVORA_IDENTITY_NAME}</span>
                <span className={styles.identitySub}>DeepSpace Voice</span>
              </div>
              <div className={styles.headerActions}>
                <button
                  type="button"
                  onClick={() => setLegendOpen((current) => !current)}
                  aria-label="Toggle voice orb legend"
                  aria-expanded={legendOpen}
                  title="Supported states, audio bands & runtime info"
                  className={`${styles.circleBtn} ${legendOpen ? styles.circleBtnActive : ""}`}
                >
                  <Info size={15} />
                </button>
                {onMinimize ? (
                  <button
                    type="button"
                    onClick={onMinimize}
                    aria-label="Minimize voice assistant"
                    title="Minimize to composer"
                    className={styles.circleBtn}
                  >
                    <Minimize2 size={14} />
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="Close voice assistant"
                  title="End voice session"
                  className={`${styles.circleBtn} ${styles.circleBtnDanger}`}
                >
                  <X size={15} />
                </button>
              </div>
            </div>

            {/* Active Voice API Provider Selector */}
            <div className={styles.providerRow}>
              {loadingProviders ? (
                <span className={styles.loadingText}>Loading voice providers…</span>
              ) : voiceProviders.length > 0 && activeProvider ? (
                <div className={styles.providerSelector}>
                  <ProviderLogo providerType={activeProvider.provider_type} size={18} />
                  <select
                    aria-label="Select voice provider"
                    value={activeProvider.id}
                    onChange={(event) => setSelectedProviderId(event.target.value)}
                    className={styles.providerSelect}
                  >
                    {voiceProviders.map((provider) => (
                      <option
                        key={provider.id}
                        value={provider.id}
                        className={styles.providerOption}
                      >
                        {provider.display_name}
                      </option>
                    ))}
                  </select>
                  {activeVoiceModel && (
                    <span className={`${styles.modelChip} hidden sm:inline`}>
                      {activeVoiceModel}
                    </span>
                  )}
                </div>
              ) : (
                <div className={styles.warningBanner}>
                  <span>No Voice API connected yet.</span>
                  <Link
                    href="/dashboard/settings/providers?tab=voice"
                    onClick={() => (onMinimize ? onMinimize() : onClose())}
                    className={styles.warningLink}
                  >
                    <Settings2 size={12} />
                    Add Gemini Live, OpenAI Live, or Cartesia
                  </Link>
                </div>
              )}
            </div>

            {/* Voice Orb V3.2 */}
            <div className={styles.orbStage}>
              <VoiceOrbView
                state={orbState}
                input={inputBands}
                output={outputBands}
                theme={themeBands}
                intensity={orbSettings.intensity}
                particles={orbSettings.particles}
                adaptiveQuality={orbSettings.adaptiveQuality}
                reducedMotion={orbSettings.reducedMotion}
                height={legendOpen ? 184 : 236}
              />
            </div>

            <p className={styles.stateLabel}>{STATE_LABELS[orbState]}</p>
            {ctx?.voiceError ? (
              <p className={styles.errorText}>{ctx.voiceError}</p>
            ) : ctx?.liveTranscript ? (
              <p className={styles.transcriptText} title={ctx.liveTranscript}>
                &ldquo;{ctx.liveTranscript}&rdquo;
              </p>
            ) : null}

            {/* States & Audio Legend Panel */}
            <AnimatePresence>
              {legendOpen ? (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  transition={{ duration: 0.2 }}
                  data-testid="voice-orb-legend"
                  className={styles.legendPanel}
                >
                  <div className="custom-scrollbar max-h-56 space-y-3 overflow-y-auto p-3.5 text-[11px]">
                    <div>
                      <p className={styles.legendHeading}>
                        Supported Orb States (click to preview)
                      </p>
                      <div className="grid grid-cols-2 gap-1.5">
                        {VOICE_ORB_STATE_LEGEND.map((item) => (
                          <button
                            key={item.state}
                            type="button"
                            onClick={() => setOrbState(item.state)}
                            title={item.description}
                            className={`${styles.legendStateBtn} ${
                              orbState === item.state ? styles.legendStateBtnActive : ""
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 shrink-0 rounded-full ${item.dotClass}`}
                              aria-hidden="true"
                            />
                            <span className="truncate font-medium">{item.label}</span>
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className={styles.legendDivider}>
                      <p className={styles.legendHeading}>Audio Bands</p>
                      <div className="grid grid-cols-3 gap-2">
                        {[
                          { label: "Bass", value: inputBands[0] },
                          { label: "Midrange", value: inputBands[1] },
                          { label: "Treble", value: inputBands[2] },
                        ].map((band) => (
                          <div key={band.label} className="space-y-1">
                            <div className="flex justify-between text-[10px]">
                              <span>{band.label}</span>
                              <span className="tabular-nums">{Math.round(band.value * 100)}%</span>
                            </div>
                            <div className={styles.bandTrack}>
                              <div
                                className={styles.bandFill}
                                style={{ width: `${Math.round(band.value * 100)}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className={`${styles.legendDivider} ${styles.legendMeta}`}>
                      <div className="flex flex-wrap gap-x-3 gap-y-1">
                        <span>Identity: {AEVORA_IDENTITY_NAME}</span>
                        <span>Theme: {activeThemeLabel}</span>
                        <span>Intensity: {orbSettings.intensity.toFixed(1)}×</span>
                        <span>Particles: {orbSettings.particles.toLocaleString()}</span>
                        <span>Adaptive: {orbSettings.adaptiveQuality ? "On" : "Off"}</span>
                        <span>Reduced motion: {orbSettings.reducedMotion ? "On" : "Off"}</span>
                        <span>Barge-in: {orbSettings.interruptOnVoice ? "On" : "Off"}</span>
                      </div>
                      <Link
                        href="/dashboard/settings/voice"
                        onClick={() => (onMinimize ? onMinimize() : onClose())}
                        className={styles.legendLink}
                      >
                        <SlidersHorizontal size={11} />
                        Customize in Voice Assistant Settings
                      </Link>
                    </div>
                  </div>
                </motion.div>
              ) : null}
            </AnimatePresence>

            {/* Minimalistic Bottom Controls */}
            <div className={styles.controlsRow}>
              <button
                type="button"
                onClick={() => void handleToggleMic()}
                disabled={!activeProvider}
                aria-label={micEnabled ? "Mute voice assistant" : "Start voice assistant"}
                className={`${styles.micBtn} ${micEnabled ? styles.micBtnActive : ""}`}
              >
                {micEnabled ? <Mic size={18} /> : <MicOff size={18} />}
              </button>
              <Link
                href="/dashboard/settings/voice"
                onClick={() => (onMinimize ? onMinimize() : onClose())}
                aria-label="Voice assistant settings"
                title="Voice Assistant Settings"
                className={styles.toolBtn}
              >
                <SlidersHorizontal size={15} />
              </Link>
              <Link
                href="/dashboard/settings/providers?tab=voice"
                onClick={() => (onMinimize ? onMinimize() : onClose())}
                aria-label="Configure voice providers"
                title="Configure Voice API providers"
                className={styles.toolBtn}
              >
                <Settings2 size={15} />
              </Link>
            </div>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
