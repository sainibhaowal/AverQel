"use client";

import { motion } from "framer-motion";
import { Maximize2, Mic, MicOff, X } from "lucide-react";
import { useRouter } from "next/navigation";

import { AEVORA_IDENTITY_NAME, useVoiceAssistant } from "@/app/context/VoiceAssistantContext";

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
      className="fixed right-5 bottom-5 z-50 flex items-center gap-2 rounded-full border border-teal-700/25 bg-white/95 px-3 py-2 text-slate-900 shadow-[0_16px_40px_rgba(15,23,42,0.16)] backdrop-blur-xl dark:border-sky-400/35 dark:bg-slate-950/95 dark:text-slate-50 dark:shadow-[0_16px_48px_rgba(0,0,0,0.55)]"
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
        className="flex items-center gap-1.5 text-xs font-semibold text-slate-900 hover:text-teal-700 dark:text-slate-50 dark:hover:text-sky-300"
      >
        <span>{AEVORA_IDENTITY_NAME}</span>
        <span className="text-[0.64rem] font-medium text-slate-500 dark:text-slate-400">
          ·{" "}
          {ctx.micEnabled && ctx.micMuted
            ? "mic muted"
            : ctx.liveTranscript
              ? ctx.liveTranscript.slice(0, 36)
              : ctx.orbState}
        </span>
        <Maximize2 size={12} className="text-teal-700 dark:text-sky-400" />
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
        className={`flex h-7 w-7 items-center justify-center rounded-full border border-slate-900/10 bg-slate-50 text-slate-700 transition-all hover:border-teal-700/45 hover:text-teal-700 dark:border-slate-400/20 dark:bg-slate-800/75 dark:text-slate-300 dark:hover:border-sky-400/50 dark:hover:text-slate-50 ${ctx.micEnabled && !ctx.micMuted ? "border-teal-600/55 bg-teal-600/15 text-teal-700 dark:border-sky-400/60 dark:bg-sky-500/20 dark:text-sky-300" : ""}`}
      >
        {ctx.micEnabled && !ctx.micMuted ? <Mic size={13} /> : <MicOff size={13} />}
      </button>
      <button
        type="button"
        onClick={ctx.closeAssistant}
        aria-label="Stop Aevora"
        className="flex h-7 w-7 items-center justify-center rounded-full border border-slate-900/10 bg-slate-50 text-slate-700 transition-all hover:border-red-600/40 hover:bg-red-50 hover:text-red-600 dark:border-slate-400/20 dark:bg-slate-800/75 dark:text-slate-300 dark:hover:border-red-400/50 dark:hover:bg-red-950/35 dark:hover:text-red-300"
      >
        <X size={13} />
      </button>
    </motion.div>
  );
}
