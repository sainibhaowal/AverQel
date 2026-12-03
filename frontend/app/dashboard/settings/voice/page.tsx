"use client";

import Link from "next/link";
import { AudioLines, Cable, Check, Mic, MicOff, Play, RotateCcw, Square } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import DashboardSectionHeader from "@/components/ui/DashboardSectionHeader";
import { useVoiceAssistant } from "@/app/context/VoiceAssistantContext";
import VoiceOrbView, {
  type VoiceOrbBands,
  type VoiceOrbState,
} from "@/app/dashboard/aevora/_components/OrbView";
import {
  DEFAULT_VOICE_ORB_SETTINGS,
  loadVoiceOrbSettings,
  resolveOrbThemeBands,
  saveVoiceOrbSettings,
  VOICE_ORB_STATE_LEGEND,
  VOICE_ORB_THEMES,
  type VoiceOrbSettings,
  type VoiceOrbThemeId,
} from "@/app/dashboard/aevora/_lib/settings";

export default function VoiceAssistantSettingsPage() {
  const ctx = useVoiceAssistant();
  const [settings, setSettings] = useState<VoiceOrbSettings>(DEFAULT_VOICE_ORB_SETTINGS);
  const [orbState, setOrbState] = useState<VoiceOrbState>("thinking");
  const [autoCycle, setAutoCycle] = useState(false);
  const [micActive, setMicActive] = useState(false);
  const [inputBands, setInputBands] = useState<VoiceOrbBands>([0, 0, 0]);
  const [savedPulse, setSavedPulse] = useState(false);
  const settingsRef = useRef(DEFAULT_VOICE_ORB_SETTINGS);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const inputAnalyserRef = useRef<AnalyserNode | null>(null);
  const rafRef = useRef<number | null>(null);
  const savedTimerRef = useRef<number | null>(null);

  useEffect(() => {
    const saved = loadVoiceOrbSettings();
    queueMicrotask(() => {
      settingsRef.current = saved;
      setSettings(saved);
    });
  }, []);

  const updateSettings = useCallback((patch: Partial<VoiceOrbSettings>) => {
    const next = { ...settingsRef.current, ...patch };
    settingsRef.current = next;
    setSettings(next);
    saveVoiceOrbSettings(next);
    setSavedPulse(true);
    if (savedTimerRef.current !== null) window.clearTimeout(savedTimerRef.current);
    savedTimerRef.current = window.setTimeout(() => setSavedPulse(false), 1400);
  }, []);

  const stopMic = useCallback(() => {
    if (micStreamRef.current) {
      for (const track of micStreamRef.current.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors.
        }
      }
      micStreamRef.current = null;
    }
    inputAnalyserRef.current = null;
    setMicActive(false);
    setInputBands([0, 0, 0]);
  }, []);

  useEffect(() => {
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      if (savedTimerRef.current !== null) window.clearTimeout(savedTimerRef.current);
      stopMic();
      if (audioCtxRef.current) void audioCtxRef.current.close().catch(() => {});
    };
  }, [stopMic]);

  useEffect(() => {
    if (!autoCycle) return;
    const interval = window.setInterval(() => {
      setOrbState((current) => {
        const idx = VOICE_ORB_STATE_LEGEND.findIndex((item) => item.state === current);
        const next = VOICE_ORB_STATE_LEGEND[(idx + 1) % VOICE_ORB_STATE_LEGEND.length];
        return next.state;
      });
    }, 3200);
    return () => window.clearInterval(interval);
  }, [autoCycle]);

  // Sample real FFT bands only while mic is active (zero fake jitter when idle).
  useEffect(() => {
    if (!micActive) {
      queueMicrotask(() => {
        setInputBands([0, 0, 0]);
      });
      return;
    }

    let active = true;
    const sample = () => {
      if (!active) return;

      if (micActive && inputAnalyserRef.current) {
        const bins = new Uint8Array(inputAnalyserRef.current.frequencyBinCount);
        inputAnalyserRef.current.getByteFrequencyData(bins);
        const low = bins.slice(0, 8).reduce((a, b) => a + b, 0) / (8 * 255);
        const mid = bins.slice(8, 28).reduce((a, b) => a + b, 0) / (20 * 255);
        const high = bins.slice(28, 64).reduce((a, b) => a + b, 0) / (36 * 255);
        setInputBands([Math.min(1, low * 1.6), Math.min(1, mid * 1.8), Math.min(1, high * 2.0)]);
      }

      rafRef.current = requestAnimationFrame(sample);
    };

    rafRef.current = requestAnimationFrame(sample);
    return () => {
      active = false;
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, [micActive]);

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

  const toggleMic = useCallback(async () => {
    if (micActive) {
      stopMic();
      setOrbState("idle");
      return;
    }
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) return;
    const ctx = await ensureAudioContext();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    micStreamRef.current = stream;
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    source.connect(analyser);
    inputAnalyserRef.current = analyser;
    setMicActive(true);
    setOrbState("listening");
  }, [ensureAudioContext, micActive, stopMic]);

  const themeBands = useMemo(() => resolveOrbThemeBands(settings), [settings]);
  const meterBands = micActive ? inputBands : ([0, 0, 0] as VoiceOrbBands);
  const liveSignalLabel = micActive ? "Live microphone FFT" : "Idle — enable microphone to meter";

  return (
    <div className="w-full space-y-6 pb-10">
      <DashboardSectionHeader
        title="Voice Assistant"
        subtitle="Aevora · Voice Orb V3.2 & Audio Runtime Preferences"
        icon={AudioLines}
        accentClassName="bg-emerald-500 text-emerald-400"
        accentGlowClassName="shadow-[0_0_20px_rgba(16,185,129,0.4)]"
        backHref="/dashboard/settings"
        backLabel="Back to Settings"
        actions={
          <Link
            href="/dashboard/settings/providers?tab=voice"
            className="border-glass-border bg-surface-1 text-foreground inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold shadow-sm transition hover:border-cyan-500/45"
          >
            <Cable size={14} className="text-cyan-500 dark:text-cyan-300" />
            Voice API Providers
          </Link>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Live Voice Orb Preview & State Explorer */}
        <div className="theme-panel-strong border-glass-border rounded-2xl border p-6 shadow-sm lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-foreground text-sm font-bold tracking-wide uppercase">
                Live Aevora Orb
              </h2>
              <p className="text-muted-foreground text-xs">
                Preview all 11 engine states and live microphone FFT.
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/12 px-3 py-1 font-mono text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-500" />
              {orbState}
            </span>
          </div>

          <div className="my-4 overflow-hidden rounded-2xl border border-slate-800/40 bg-[#060a10] p-2 shadow-inner">
            <VoiceOrbView
              state={orbState}
              input={inputBands}
              output={[0, 0, 0]}
              theme={themeBands}
              intensity={settings.intensity}
              particles={settings.particles}
              adaptiveQuality={settings.adaptiveQuality}
              reducedMotion={settings.reducedMotion}
              height={260}
            />
          </div>

          {/* 11 States */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <p className="text-muted-foreground font-mono text-[10px] font-bold tracking-[0.2em] uppercase">
                Orb States
              </p>
              <span className="text-muted-foreground text-[11px]">
                {VOICE_ORB_STATE_LEGEND.find((s) => s.state === orbState)?.description}
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              {VOICE_ORB_STATE_LEGEND.map((item) => {
                const selected = orbState === item.state;
                return (
                  <button
                    key={item.state}
                    type="button"
                    onClick={() => {
                      setAutoCycle(false);
                      setOrbState(item.state);
                    }}
                    title={item.description}
                    className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition-all ${
                      selected
                        ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-800 shadow-[0_0_12px_rgba(6,182,212,0.18)] dark:border-cyan-400/55 dark:text-cyan-100"
                        : "border-border bg-background/70 text-foreground/80 hover:bg-surface-1 hover:text-foreground hover:border-cyan-500/40 dark:border-white/10 dark:bg-white/[0.04]"
                    }`}
                  >
                    <span className={`h-2 w-2 rounded-full ${item.dotClass}`} />
                    {item.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Mic, Auto Cycle & Output Audio Tester */}
          <div className="border-border/70 mt-5 flex flex-wrap items-center gap-2.5 border-t pt-4">
            <button
              type="button"
              onClick={() => void toggleMic()}
              className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
                micActive
                  ? "border-emerald-500/50 bg-emerald-500/18 text-emerald-700 dark:text-emerald-200"
                  : "border-border bg-background/70 text-foreground hover:border-cyan-500/40 dark:border-white/10 dark:bg-white/[0.04]"
              }`}
            >
              {micActive ? <Mic size={14} /> : <MicOff size={14} />}
              {micActive ? "Stop microphone" : "Enable microphone"}
            </button>
            <button
              type="button"
              onClick={() => setAutoCycle((prev) => !prev)}
              className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
                autoCycle
                  ? "border-cyan-500/50 bg-cyan-500/18 text-cyan-800 dark:text-cyan-200"
                  : "border-border bg-background/70 text-foreground hover:border-cyan-500/40 dark:border-white/10 dark:bg-white/[0.04]"
              }`}
            >
              {autoCycle ? <Square size={12} /> : <Play size={12} />}
              {autoCycle ? "Stop cycle" : "Auto cycle"}
            </button>
          </div>

          {/* Real FFT Bass / Midrange / Treble Meters */}
          <div className="border-border/70 mt-4 space-y-2 border-t pt-4">
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground font-mono text-[10px] font-bold tracking-[0.2em] uppercase">
                Audio Frequency Bands
              </span>
              <span className="text-muted-foreground text-[11px]">{liveSignalLabel}</span>
            </div>
            <div className="grid grid-cols-3 gap-4">
              {[
                { label: "Bass", value: meterBands[0] },
                { label: "Midrange", value: meterBands[1] },
                { label: "Treble", value: meterBands[2] },
              ].map((band) => (
                <div key={band.label} className="space-y-1.5">
                  <div className="flex justify-between text-xs font-semibold">
                    <span className="text-foreground">{band.label}</span>
                    <span className="text-muted-foreground font-mono tabular-nums">
                      {Math.round(band.value * 100)}%
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-cyan-400 transition-all duration-75"
                      style={{ width: `${Math.round(band.value * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Persisted Voice Runtime Settings */}
        <div className="theme-panel-strong border-glass-border flex flex-col justify-between rounded-2xl border p-6 shadow-sm lg:col-span-5">
          <div className="space-y-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-foreground text-sm font-bold tracking-wide uppercase">
                  Orb Runtime Settings
                </h2>
                <p className="text-muted-foreground text-xs">
                  Synced live with Aevora across DeepSpace and the app.
                </p>
              </div>
              <div className="flex items-center gap-2">
                {savedPulse && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-600 dark:text-emerald-300">
                    <Check size={10} />
                    Synced
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => {
                    settingsRef.current = DEFAULT_VOICE_ORB_SETTINGS;
                    saveVoiceOrbSettings(DEFAULT_VOICE_ORB_SETTINGS);
                    setSettings(DEFAULT_VOICE_ORB_SETTINGS);
                    setSavedPulse(true);
                  }}
                  className="border-border bg-background/70 text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition dark:border-white/10 dark:bg-white/[0.04]"
                >
                  <RotateCcw size={12} />
                  Reset
                </button>
              </div>
            </div>

            {/* Color Theme */}
            <div className="space-y-2">
              <label className="text-muted-foreground font-mono text-[10px] font-bold tracking-[0.2em] uppercase">
                Color Theme
              </label>
              <div className="flex flex-wrap items-center gap-2">
                {(Object.keys(VOICE_ORB_THEMES) as Array<Exclude<VoiceOrbThemeId, "custom">>).map(
                  (id) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => updateSettings({ themeId: id })}
                      className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                        settings.themeId === id
                          ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-800 dark:border-cyan-400/55 dark:text-cyan-100"
                          : "border-border bg-background/70 text-foreground/80 hover:border-cyan-500/40 dark:border-white/10 dark:bg-white/[0.04]"
                      }`}
                    >
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: VOICE_ORB_THEMES[id].hex }}
                      />
                      {VOICE_ORB_THEMES[id].label}
                    </button>
                  ),
                )}
                <label className="border-border bg-background/70 text-foreground inline-flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold dark:border-white/10 dark:bg-white/[0.04]">
                  <span>Custom</span>
                  <input
                    type="color"
                    aria-label="Custom theme color"
                    value={settings.customColor}
                    onChange={(e) =>
                      updateSettings({ themeId: "custom", customColor: e.target.value })
                    }
                    className="h-4 w-5 cursor-pointer rounded border-0 bg-transparent p-0"
                  />
                </label>
              </div>
            </div>

            {/* Intensity */}
            <div className="space-y-2">
              <div className="flex justify-between text-xs font-semibold">
                <label htmlFor="voice-orb-intensity" className="text-foreground">
                  Intensity
                </label>
                <span className="font-mono text-cyan-600 tabular-nums dark:text-cyan-300">
                  {settings.intensity.toFixed(1)}×
                </span>
              </div>
              <input
                id="voice-orb-intensity"
                type="range"
                min={0.2}
                max={2}
                step={0.1}
                value={settings.intensity}
                onChange={(e) => updateSettings({ intensity: Number(e.target.value) })}
                className="w-full cursor-pointer accent-emerald-500"
              />
            </div>

            {/* Particles */}
            <div className="space-y-2">
              <div className="flex justify-between text-xs font-semibold">
                <label htmlFor="voice-orb-particles" className="text-foreground">
                  Particles
                </label>
                <span className="font-mono text-cyan-600 tabular-nums dark:text-cyan-300">
                  {settings.particles.toLocaleString()}
                </span>
              </div>
              <input
                id="voice-orb-particles"
                type="range"
                min={2000}
                max={20000}
                step={500}
                value={settings.particles}
                onChange={(e) =>
                  updateSettings({
                    particles: Number(e.target.value),
                    adaptiveQuality: false,
                  })
                }
                className="w-full cursor-pointer accent-emerald-500"
              />
            </div>

            {/* Custom Pill Toggle Switches */}
            <div className="border-border/70 space-y-3 border-t pt-4">
              {[
                {
                  key: "adaptiveQuality" as const,
                  label: "Adaptive quality",
                  desc: "Automatically scale particle density (2k–20k) to keep 60 FPS.",
                },
                {
                  key: "reducedMotion" as const,
                  label: "Reduced motion",
                  desc: "Slow particle velocity and disable trailing motion echoes.",
                },
                {
                  key: "interruptOnVoice" as const,
                  label: "Interrupt playback on voice",
                  desc: "Trigger 450 ms barge-in collapse when you start speaking.",
                },
              ].map((item) => {
                const checked = settings[item.key];
                return (
                  <label
                    key={item.key}
                    className="border-border bg-background/60 flex cursor-pointer items-center justify-between gap-4 rounded-xl border p-3.5 transition hover:border-cyan-500/35 dark:border-white/10 dark:bg-white/[0.03]"
                  >
                    <div className="min-w-0">
                      <p className="text-foreground text-xs font-semibold">{item.label}</p>
                      <p className="text-muted-foreground mt-0.5 text-[11px]">{item.desc}</p>
                    </div>
                    <span className="relative inline-flex shrink-0 items-center">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => updateSettings({ [item.key]: e.target.checked })}
                        className="peer sr-only"
                      />
                      <span
                        aria-hidden="true"
                        className={`flex h-6 w-11 items-center rounded-full border p-0.5 transition-colors ${
                          checked
                            ? "justify-end border-emerald-500/60 bg-emerald-500/80"
                            : "justify-start border-slate-300 bg-slate-200 dark:border-white/15 dark:bg-white/10"
                        }`}
                      >
                        <span className="h-4 w-4 rounded-full bg-white shadow-sm transition-transform" />
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>

            {/* Aevora Voice Persona */}
            <div className="border-border/70 space-y-2 border-t pt-4">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="aevora-voice-select"
                  className="text-foreground text-xs font-semibold"
                >
                  Aevora Voice Persona
                </label>
                <span className="text-muted-foreground font-mono text-[10px]">
                  {ctx?.selectedVoice || settings.voiceName}
                </span>
              </div>
              <select
                id="aevora-voice-select"
                value={ctx?.selectedVoice ?? ""}
                disabled={!ctx?.voiceOptions.length || ctx.loadingVoiceOptions}
                onChange={(e) => ctx?.setVoicePersona(e.target.value)}
                className="border-border bg-background/80 text-foreground h-10 w-full rounded-xl border px-3 text-xs font-medium outline-none focus:border-cyan-500/50 dark:border-white/15 dark:bg-white/[0.04]"
              >
                {ctx?.loadingVoiceOptions ? <option value="">Loading voices…</option> : null}
                {ctx?.voiceOptions.map((voice) => (
                  <option key={voice.id} value={voice.id}>
                    {voice.label}
                  </option>
                ))}
              </select>
              {ctx?.voiceOptionsError ? (
                <p className="text-destructive text-[11px]">{ctx.voiceOptionsError}</p>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
