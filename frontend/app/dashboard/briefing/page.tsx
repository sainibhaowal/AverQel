"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { motion } from "framer-motion";
import {
  CheckCircle2,
  Loader2,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Sun,
  Timer,
  Trash2,
} from "lucide-react";
import DashboardSectionHeader from "@/components/ui/DashboardSectionHeader";
import {
  workspaceApi,
  type BriefingScheduleOut,
} from "@/lib/api/workspace-api";
import {
  BriefingOpenUIRenderer,
  ensureBriefingLoadedFromDb,
  getBriefingStoreState,
  startBriefingOpenUIRefresh,
  subscribeBriefingStore,
  type BriefingEmailActionPayload,
} from "@/features/openui";

function BriefingSkeleton() {
  return (
    <div
      className="space-y-4"
      role="status"
      aria-label="Composing OpenUI Daily Briefing"
    >
      <div className="border-border bg-surface-0/85 animate-pulse rounded-2xl border p-5">
        <div className="bg-surface-2/80 h-4 w-44 rounded-md" />
        <div className="bg-surface-2/60 mt-3 h-3 w-3/4 rounded-md" />
        <div className="bg-surface-2/50 mt-2 h-3 w-1/2 rounded-md" />
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {Array.from({ length: 6 }).map((_, idx) => (
          <div
            key={idx}
            className="border-border bg-surface-0/85 animate-pulse rounded-xl border p-3.5"
          >
            <div className="bg-surface-2/70 h-2.5 w-16 rounded" />
            <div className="bg-surface-2/85 mt-3 h-6 w-10 rounded" />
          </div>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="border-border bg-surface-0/85 animate-pulse space-y-3 rounded-xl border p-4">
          <div className="bg-surface-2/80 h-3.5 w-40 rounded" />
          <div className="bg-surface-2/55 h-12 rounded-lg" />
          <div className="bg-surface-2/55 h-12 rounded-lg" />
        </div>
        <div className="border-border bg-surface-0/85 animate-pulse space-y-3 rounded-xl border p-4">
          <div className="bg-surface-2/80 h-3.5 w-36 rounded" />
          <div className="bg-surface-2/55 h-28 rounded-lg" />
        </div>
      </div>
    </div>
  );
}

export default function DailyBriefingPage() {
  const briefing = useSyncExternalStore(
    subscribeBriefingStore,
    getBriefingStoreState,
    getBriefingStoreState,
  );
  const [schedule, setSchedule] = useState<BriefingScheduleOut | null>(null);
  const [scheduleLoading, setScheduleLoading] = useState(true);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const scheduleRequestVersion = useRef(0);

  const loadSchedule = useCallback(async () => {
    const requestVersion = ++scheduleRequestVersion.current;
    try {
      setScheduleLoading(true);
      const current = await workspaceApi.getBriefingSchedule();
      if (requestVersion === scheduleRequestVersion.current) setSchedule(current);
    } catch {
      if (requestVersion === scheduleRequestVersion.current) setSchedule(null);
    } finally {
      if (requestVersion === scheduleRequestVersion.current) setScheduleLoading(false);
    }
  }, []);

  const handleCreateSchedule = async () => {
    scheduleRequestVersion.current += 1;
    setScheduleLoading(true);
    setScheduleError(null);
    try {
      const created = await workspaceApi.createBriefingSchedule({
        name: "Daily Briefing",
        interval_minutes: 1440,
        enabled: true,
      });
      setSchedule(created);
    } catch (err) {
      setScheduleError(
        err instanceof Error
          ? err.message
          : "Unable to create briefing schedule",
      );
    } finally {
      setScheduleLoading(false);
    }
  };

  const handleToggleSchedule = async (paused: boolean) => {
    scheduleRequestVersion.current += 1;
    setScheduleError(null);
    setScheduleLoading(true);
    try {
      const updated = await workspaceApi.updateBriefingSchedule({
        status: paused ? "paused" : "active",
      });
      setSchedule(updated);
    } catch (err) {
      setScheduleError(
        err instanceof Error
          ? err.message
          : `Unable to ${paused ? "pause" : "resume"} schedule`,
      );
    } finally {
      setScheduleLoading(false);
    }
  };

  const handleDeleteSchedule = async () => {
    scheduleRequestVersion.current += 1;
    setScheduleError(null);
    setScheduleLoading(true);
    try {
      await workspaceApi.deleteBriefingSchedule();
      setSchedule(null);
    } catch (err) {
      setScheduleError(
        err instanceof Error
          ? err.message
          : "Unable to delete briefing schedule",
      );
    } finally {
      setScheduleLoading(false);
    }
  };

  const handleEmailToTodo = useCallback(
    async (email: BriefingEmailActionPayload) => {
      await workspaceApi.emailToTodo({
        subject: email.subject,
        sender: email.from,
        snippet: email.snippet,
        message_id: email.id,
      });
    },
    [],
  );

  // Hydrate instantly from Postgres; never abort in-flight background refreshes on navigation.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadSchedule();
      void ensureBriefingLoadedFromDb();
    }, 0);
    return () => {
      window.clearTimeout(timer);
    };
  }, [loadSchedule]);

  const { code: llmCode, generatedAt, streaming, loadingFromDb, lanes, meta, error } =
    briefing;
  const visibleError = scheduleError || error;
  const hasSchedule = schedule !== null;
  const isPaused = schedule?.status === "paused";
  const snapshotSummary =
    typeof meta?.snapshot?.summary === "string" ? meta.snapshot.summary : null;
  const activeLaneBadges = lanes.filter((l) => l.status !== "skipped");

  return (
    <div className="w-full space-y-5">
      <DashboardSectionHeader
        title="Proactive Daily Briefing"
        subtitle="OpenUI Lang · Saved in PostgreSQL Across All Devices"
        icon={Sun}
        accentClassName="bg-emerald-500 text-emerald-500"
        accentGlowClassName="shadow-[0_0_20px_rgba(16,185,129,0.35)]"
        backHref="/dashboard"
        backLabel="Back To Dashboard"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {meta?.model ? (
              <span className="border-border bg-surface-1/80 text-muted-foreground rounded-full border px-2.5 py-1 text-[10px] font-medium">
                {meta.model}
              </span>
            ) : null}
            {streaming ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#0f766e]/25 bg-[#0f766e]/10 px-2.5 py-1 text-[10px] font-medium text-[#0f766e] dark:text-teal-300">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#0f766e]" />
                Running parallel lanes…
              </span>
            ) : generatedAt ? (
              <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                Saved in DB ·{" "}
                {new Date(generatedAt).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </span>
            ) : null}
            <motion.button
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              onClick={() => {
                void loadSchedule();
                startBriefingOpenUIRefresh();
              }}
              disabled={streaming}
              className="border-border bg-surface-0/90 text-foreground inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-medium transition hover:border-[#0f766e]/40 disabled:pointer-events-none disabled:opacity-50"
            >
              <RefreshCw size={14} className={streaming ? "animate-spin" : ""} />
              {streaming ? "Refreshing…" : "Refresh Briefing"}
            </motion.button>
          </div>
        }
      />

      {/* Live lane status chips while refreshing */}
      {streaming && activeLaneBadges.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {activeLaneBadges.map((lane) => (
            <span
              key={lane.id}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                lane.status === "ready"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700"
                  : lane.status === "error"
                    ? "border-rose-500/30 bg-rose-500/10 text-rose-700"
                    : "border-border bg-surface-1/80 text-muted-foreground"
              }`}
            >
              {lane.status === "ready" ? (
                <CheckCircle2 size={10} />
              ) : lane.status === "running" ? (
                <Loader2 size={10} className="animate-spin" />
              ) : null}
              {lane.label}
            </span>
          ))}
        </div>
      ) : null}

      {/* Compact schedule control bar */}
      <div className="border-border bg-surface-0/85 rounded-xl border p-3.5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Timer size={15} className="text-[#0f766e]" />
            <div className="text-xs">
              <span className="text-foreground font-semibold">
                Daily Briefing Schedule
              </span>
              <span className="text-muted-foreground ml-2">
                Proactive morning triage + reply drafts (drafts only — never sends)
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {hasSchedule && (
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                  isPaused
                    ? "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300"
                    : "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                }`}
              >
                {isPaused ? "Paused" : "Active"}
              </span>
            )}
            {schedule?.next_run_at && (
              <span className="text-muted-foreground text-[11px]">
                Next run:{" "}
                {new Date(schedule.next_run_at).toLocaleString([], {
                  weekday: "short",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </span>
            )}

            {scheduleLoading && !hasSchedule ? (
              <span
                role="status"
                aria-live="polite"
                className="text-muted-foreground inline-flex items-center gap-2 text-xs"
              >
                <Loader2 size={13} className="animate-spin" />
                Loading schedule…
              </span>
            ) : !hasSchedule ? (
              <button
                type="button"
                onClick={() => void handleCreateSchedule()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#0f766e] px-3 py-1.5 text-xs font-medium text-white transition hover:bg-[#0d625c]"
              >
                <Plus size={13} />
                Enable Schedule
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => void handleToggleSchedule(!isPaused)}
                  disabled={scheduleLoading}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                    isPaused
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 hover:bg-emerald-500/20"
                      : "border-rose-500/40 bg-rose-500/10 text-rose-700 hover:bg-rose-500/20"
                  }`}
                >
                  {isPaused ? (
                    <>
                      <Play size={13} />
                      Resume
                    </>
                  ) : (
                    <>
                      <Pause size={13} />
                      Pause
                    </>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => void handleDeleteSchedule()}
                  disabled={scheduleLoading}
                  className="border-border bg-surface-1/75 text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition"
                >
                  <Trash2 size={13} />
                  Remove
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      {visibleError && (
        <div
          role="alert"
          className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3.5 text-xs text-amber-900 dark:text-amber-200"
        >
          <div className="font-semibold">{visibleError}</div>
          {snapshotSummary && !llmCode ? (
            <p className="mt-1 opacity-85">{snapshotSummary}</p>
          ) : null}
        </div>
      )}

      {/* Real-time parallel multi-lane OpenUI Lang surface */}
      {llmCode ? (
        <BriefingOpenUIRenderer
          response={llmCode}
          isStreaming={streaming}
          onEmailToTodo={handleEmailToTodo}
        />
      ) : loadingFromDb || streaming ? (
        <BriefingSkeleton />
      ) : null}
    </div>
  );
}
