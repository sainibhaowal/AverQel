"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import { ArrowUpRight, AudioLines, Cpu, Mic, Play, Radio, ShieldCheck, Square } from "lucide-react";
import { useEffect, useState } from "react";
import VoiceOrbView, {
  type VoiceOrbState,
} from "@/app/dashboard/aevora/_components/OrbView";
import {
  VOICE_ORB_STATE_LEGEND,
  VOICE_ORB_THEMES,
  type VoiceOrbThemeId,
} from "@/app/dashboard/aevora/_lib/settings";
import ProviderLogo from "../providers/ProviderLogo";
import { useLandingSectionMotion } from "./landingMotion";
import styles from "./LandingVisuals.module.css";

const LANDING_ORB_STATES: VoiceOrbState[] = [
  "listening",
  "thinking",
  "speaking",
  "duplex",
  "searching",
  "coding",
  "executing",
  "interrupting",
  "connecting",
  "idle",
  "disconnected",
];

const PIPELINE_STEPS = [
  {
    step: "01",
    title: "Dynamic Multi-Step Voice Timeline",
    subtitle: "Spoken Narration ↔ Live Tools ↔ Rich Markdown",
    description:
      "Aevora adapts to every query: short questions get instant replies, while deep research interleaves live spoken progress cues, parallel web/workspace tools, grayed voice narration, and lossless Markdown tables, charts, and code.",
    icon: Mic,
    accent: "text-emerald-300 border-emerald-400/30 bg-emerald-500/10",
  },
  {
    step: "02",
    title: "Native Frame Isolation & WebRTC",
    subtitle: "VadProcessor → SttProcessor → LlmToolProcessor → TtsProcessor",
    description:
      "Built natively inside FastAPI with strict SystemFrame interruption cancellation, Whisper hallucination & self-echo guards, and native WebRTC audio + automatic WebSocket PCM fallback.",
    icon: Radio,
    accent: "text-cyan-300 border-cyan-400/30 bg-cyan-500/10",
  },
  {
    step: "03",
    title: "Proactive Workspace & App Sync",
    subtitle: "Auto-Save Reports · Persistent Floating Pill",
    description:
      "Aevora can proactively save large research guides to your Workspace, search follow-up books and links, and stay live across DeepSpace, MCP, Query, and Settings.",
    icon: Cpu,
    accent: "text-violet-300 border-violet-400/30 bg-violet-500/10",
  },
];

export default function AevoraVoiceShowcase() {
  const { ref, style } = useLandingSectionMotion();
  const [orbState, setOrbState] = useState<VoiceOrbState>("thinking");
  const [themeId, setThemeId] = useState<Exclude<VoiceOrbThemeId, "custom">>("emerald");
  const [autoCycle, setAutoCycle] = useState(true);

  useEffect(() => {
    if (!autoCycle) return;
    const timer = window.setInterval(() => {
      setOrbState((current) => {
        const idx = LANDING_ORB_STATES.indexOf(current);
        return LANDING_ORB_STATES[(idx + 1) % LANDING_ORB_STATES.length];
      });
    }, 3200);
    return () => window.clearInterval(timer);
  }, [autoCycle]);

  const activeMeta = VOICE_ORB_STATE_LEGEND.find((item) => item.state === orbState);

  return (
    <motion.section
      id="aevora-voice"
      ref={ref}
      style={style}
      aria-labelledby="aevora-voice-heading"
      className={`${styles.domainSection} relative`}
    >
      <div className={`${styles.domainInner} space-y-12`}>
        {/* Section Heading */}
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-end">
          <div className="max-w-[56rem] space-y-4">
            <div className={styles.domainEyebrow}>
              <AudioLines size={13} />
              <span>Aevora · DeepSpace Voice System</span>
            </div>
            <h2 id="aevora-voice-heading" className={styles.domainTitle}>
              Meet Aevora. Adaptive multi-step voice intelligence.
            </h2>
            <p className={styles.domainDescription}>
              Speak in full duplex over native WebRTC or local{" "}
              <code className="text-emerald-300">sherpa-onnx</code> WebSockets. Aevora interleaves
              concise spoken narration with live web/workspace tools and full rich Markdown—never
              parroting tables or code aloud.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Link
              href="/documentation/voice"
              className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/[0.04] px-4 py-2.5 text-xs font-semibold text-white transition hover:border-cyan-400/45 hover:bg-cyan-500/10"
            >
              Voice &amp; Orb Blueprint
              <ArrowUpRight size={14} />
            </Link>
            <Link
              href="/dashboard/settings/providers?tab=voice"
              className="inline-flex items-center gap-2 rounded-xl border border-emerald-400/40 bg-emerald-500/15 px-4 py-2.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
            >
              Configure Voice APIs
              <ArrowUpRight size={14} />
            </Link>
          </div>
        </div>

        {/* Main Interactive Grid */}
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Left: Live Aevora Orb V3.2 Preview */}
          <div className="relative flex flex-col justify-between overflow-hidden rounded-3xl border border-white/12 bg-[#070b12]/90 p-6 shadow-[0_24px_80px_rgba(0,0,0,0.6)] backdrop-blur-xl lg:col-span-6">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1">
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
                <span className="text-xs font-semibold text-white">Aevora</span>
                <span className="text-[10px] text-white/45">WebGL2 Orb V3.2</span>
              </div>
              <div className="flex items-center gap-1.5">
                {(Object.keys(VOICE_ORB_THEMES) as Array<Exclude<VoiceOrbThemeId, "custom">>).map(
                  (id) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setThemeId(id)}
                      aria-label={`Preview ${VOICE_ORB_THEMES[id].label} orb theme`}
                      className={`h-5 w-5 rounded-full border transition ${
                        themeId === id ? "scale-110 border-white" : "border-white/20 opacity-65 hover:opacity-100"
                      }`}
                      style={{ backgroundColor: VOICE_ORB_THEMES[id].hex }}
                    />
                  ),
                )}
                <button
                  type="button"
                  onClick={() => setAutoCycle((prev) => !prev)}
                  className="ml-1 inline-flex items-center gap-1 rounded-full border border-white/15 bg-white/[0.05] px-2.5 py-1 text-[10px] font-semibold text-white/80 hover:border-cyan-400/40"
                >
                  {autoCycle ? <Square size={10} /> : <Play size={10} />}
                  {autoCycle ? "Pause" : "Cycle"}
                </button>
              </div>
            </div>

            <div className="my-2 w-full">
              <VoiceOrbView
                state={orbState}
                theme={VOICE_ORB_THEMES[themeId].rgb}
                intensity={1.2}
                particles={6000}
                adaptiveQuality
                height={270}
              />
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-mono font-semibold text-cyan-300 uppercase">
                  {activeMeta?.label ?? orbState}
                </span>
                <span className="truncate text-[11px] text-white/55">
                  {activeMeta?.description}
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {VOICE_ORB_STATE_LEGEND.map((item) => (
                  <button
                    key={item.state}
                    type="button"
                    onClick={() => {
                      setAutoCycle(false);
                      setOrbState(item.state);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                      orbState === item.state
                        ? "border-cyan-400/55 bg-cyan-500/15 text-cyan-100"
                        : "border-white/10 bg-white/[0.03] text-white/65 hover:border-white/25 hover:text-white"
                    }`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${item.dotClass}`} />
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Right: End-to-End Architecture & Voice API Cards */}
          <div className="flex flex-col justify-between gap-4 lg:col-span-6">
            {PIPELINE_STEPS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.step}
                  className="rounded-2xl border border-white/10 bg-white/[0.03] p-5 backdrop-blur-md transition hover:border-white/20"
                >
                  <div className="flex items-start gap-4">
                    <div
                      className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${item.accent}`}
                    >
                      <Icon size={18} />
                    </div>
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10px] font-bold text-white/40">
                          {item.step}
                        </span>
                        <h3 className="text-sm font-bold text-white">{item.title}</h3>
                      </div>
                      <p className="font-mono text-[11px] text-cyan-300/85">{item.subtitle}</p>
                      <p className="text-xs leading-relaxed text-white/60">{item.description}</p>
                    </div>
                  </div>
                </div>
              );
            })}

            {/* Supported Voice API Providers Strip */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-white/[0.025] px-5 py-3.5">
              <div className="flex items-center gap-2 text-xs font-semibold text-white/75">
                <ShieldCheck size={14} className="text-emerald-400" />
                <span>Supported Voice APIs</span>
              </div>
              <div className="flex flex-wrap items-center gap-4">
                {[
                  { type: "gemini_live", name: "Google Gemini Live" },
                  { type: "openai_live", name: "OpenAI Live" },
                  { type: "cartesia", name: "Cartesia Voice" },
                ].map((provider) => (
                  <div key={provider.type} className="flex items-center gap-1.5">
                    <ProviderLogo providerType={provider.type} size={16} />
                    <span className="text-[11px] font-medium text-white/75">{provider.name}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </motion.section>
  );
}
