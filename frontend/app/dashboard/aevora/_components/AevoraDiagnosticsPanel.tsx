"use client";

import { Activity, AlertTriangle, CheckCircle2, Trash2 } from "lucide-react";
import { useVoiceAssistant } from "@/app/context/VoiceAssistantContext";

export default function AevoraDiagnosticsPanel() {
  const ctx = useVoiceAssistant();
  const logs = ctx?.voiceDiagnosticsLogs ?? [];
  const metrics = ctx?.latestTurnMetrics ?? null;
  const isPipeline = ctx?.voiceMode === "pipeline";

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 py-3 text-xs">
      {/* Latest Turn Latency & Provider Summary */}
      <div className="border-glass-border bg-surface-1/85 dark:bg-surface-2/60 rounded-xl border p-3 shadow-xs">
        <div className="flex items-center justify-between">
          <span className="text-foreground flex items-center gap-1.5 font-semibold">
            <Activity size={13} className="text-emerald-600 dark:text-emerald-400" />
            End-to-End Turn Telemetry
          </span>
          <span className="rounded-md border border-emerald-500/25 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-emerald-700 dark:text-emerald-300">
            {isPipeline ? "Pipeline" : "Native Live"}
          </span>
        </div>

        <div className="mt-2.5 grid grid-cols-4 gap-1.5 text-center">
          {[
            { label: "STT", val: metrics?.sttMs, accent: "border-t-sky-500/70" },
            { label: "LLM 1st", val: metrics?.llmFirstMs, accent: "border-t-emerald-500/70" },
            { label: "TTS 1st", val: metrics?.ttsFirstMs, accent: "border-t-cyan-500/70" },
            { label: "Total", val: metrics?.totalMs, accent: "border-t-violet-500/70" },
          ].map((item) => (
            <div
              key={item.label}
              className={`border-glass-border bg-background/80 dark:bg-background/70 rounded-lg border border-t-2 ${item.accent} px-1.5 py-1.5`}
            >
              <div className="text-muted-foreground text-[10px] font-medium">{item.label}</div>
              <div className="text-foreground mt-0.5 font-mono text-[11px] font-semibold tabular-nums">
                {typeof item.val === "number" ? `${item.val}ms` : "—"}
              </div>
            </div>
          ))}
        </div>

        {metrics?.providersUsed ? (
          <div className="text-muted-foreground mt-2.5 space-y-1 font-mono text-[10px]">
            <div>STT: {metrics.providersUsed.stt || "—"}</div>
            <div>LLM: {metrics.providersUsed.llm || "—"}</div>
            <div>TTS: {metrics.providersUsed.tts || "—"}</div>
            <div className="flex items-center gap-3 pt-0.5">
              <span>Retries: {metrics.retries ?? 0}</span>
              <span>Failovers: {metrics.failovers ?? 0}</span>
            </div>
          </div>
        ) : null}
      </div>

      {/* Trajectory & Event Log Stream */}
      <div className="flex items-center justify-between px-0.5">
        <span className="text-muted-foreground font-mono text-[10px] font-semibold tracking-wider uppercase">
          Turn Trajectory &amp; Logs ({logs.length})
        </span>
        <button
          type="button"
          onClick={() => ctx?.clearDiagnosticsLogs()}
          disabled={logs.length === 0}
          className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] transition disabled:opacity-40"
        >
          <Trash2 size={11} />
          Clear
        </button>
      </div>

      {logs.length === 0 ? (
        <div className="border-glass-border bg-surface-1/60 text-muted-foreground flex flex-col items-center gap-1.5 rounded-xl border border-dashed px-4 py-7 text-center text-[11px]">
          <Activity size={16} className="text-emerald-600/70 dark:text-emerald-400/70" />
          <p className="text-foreground/80 font-medium">No voice turn events yet</p>
          <p className="max-w-[18rem] leading-relaxed">
            Start a voice turn to inspect live VAD, STT, LLM, tool, TTS, failover, and interruption
            events here.
          </p>
        </div>
      ) : (
        <div className="space-y-1.5">
          {[...logs].reverse().map((entry) => {
            const Icon =
              entry.level === "error" || entry.level === "warn" ? AlertTriangle : CheckCircle2;
            const badgeClass =
              entry.level === "error"
                ? "text-rose-400 border-rose-500/30 bg-rose-500/10"
                : entry.level === "warn"
                  ? "text-amber-400 border-amber-500/30 bg-amber-500/10"
                  : "text-emerald-400 border-emerald-500/25 bg-emerald-500/10";
            return (
              <div
                key={entry.id}
                className="border-glass-border bg-background/60 rounded-lg border px-2.5 py-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${badgeClass}`}
                    >
                      <Icon size={10} />
                      {entry.stage}:{entry.event}
                    </span>
                    {typeof entry.turnId === "number" && entry.turnId > 0 ? (
                      <span className="text-muted-foreground font-mono text-[10px]">
                        T{entry.turnId}
                      </span>
                    ) : null}
                  </div>
                  <div className="text-muted-foreground shrink-0 font-mono text-[10px]">
                    {typeof entry.durationMs === "number" ? `${entry.durationMs}ms · ` : ""}
                    {entry.ts}
                  </div>
                </div>
                {entry.provider || entry.model ? (
                  <div className="text-foreground/80 mt-1 truncate font-mono text-[10px]">
                    {[entry.provider, entry.model].filter(Boolean).join(" / ")}
                  </div>
                ) : null}
                {entry.detail ? (
                  <div className="text-muted-foreground mt-0.5 break-words text-[11px]">
                    {entry.detail}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
