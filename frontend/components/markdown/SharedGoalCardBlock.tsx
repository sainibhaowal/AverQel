"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, Target } from "lucide-react";

import {
  GoalCard,
  type GoalCardProps,
  type GoalMilestone,
  type GoalStatus,
} from "@/components/ui/goal-card";

export interface ParsedGoalPayload {
  title?: string;
  goals: GoalCardProps[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function asStatus(value: unknown): GoalStatus | undefined {
  return value === "on_track" ||
    value === "at_risk" ||
    value === "completed" ||
    value === "paused"
    ? value
    : undefined;
}

function normalizeGoal(raw: unknown): GoalCardProps | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;
  const title = asString(item.title) ?? asString(item.name);
  if (!title) return null;

  const rawMilestones = Array.isArray(item.milestones) ? item.milestones : [];
  const milestones: GoalMilestone[] = rawMilestones
    .map((m, idx): GoalMilestone | null => {
      if (!m || typeof m !== "object" || Array.isArray(m)) return null;
      const rec = m as Record<string, unknown>;
      const mTitle = asString(rec.title) ?? asString(rec.label);
      if (!mTitle) return null;
      return {
        id: asString(rec.id) ?? `milestone-${idx}`,
        title: mTitle,
        completed: Boolean(rec.completed ?? rec.done),
      };
    })
    .filter((m): m is GoalMilestone => m !== null);

  return {
    title,
    description: asString(item.description),
    current: asNumber(item.current),
    target: asNumber(item.target),
    unit: asString(item.unit),
    progress: asNumber(item.progress),
    status: asStatus(item.status),
    targetDate: asString(item.targetDate ?? item.target_date ?? item.dueDate),
    milestones,
  };
}

export function parseGoalPayload(source: string): ParsedGoalPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const goals = parsed
      .map((item) => normalizeGoal(item))
      .filter((item): item is GoalCardProps => item !== null);
    return goals.length > 0 ? { goals } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    if (Array.isArray(record.goals)) {
      const goals = record.goals
        .map((item) => normalizeGoal(item))
        .filter((item): item is GoalCardProps => item !== null);
      if (goals.length === 0) return null;
      return {
        title: asString(record.title),
        goals,
      };
    }

    const single = normalizeGoal(record);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        goals: [single],
      };
    }
  }

  return null;
}

export interface SharedGoalCardBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedGoalCardBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedGoalCardBlockProps) {
  const payload = useMemo(() => parseGoalPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering goal progress...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-goal-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Target className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Goals & OKRs"}</span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-border/80 bg-surface-1/75 p-0.5 dark:border-white/12 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Code2 className="h-3 w-3" />
              <span>Code</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-border/80 bg-surface-1/75 px-2 py-0 text-[11px] leading-none font-medium text-slate-700 transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy goal JSON"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {viewMode === "preview" ? (
        <div className="flex flex-col gap-3 p-3.5">
          {payload.goals.map((goal, idx) => (
            <GoalCard key={`${goal.title}-${idx}`} {...goal} />
          ))}
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
