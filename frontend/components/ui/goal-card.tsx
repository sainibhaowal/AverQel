"use client";

import { useState, type FC } from "react";
import { Calendar, CheckCircle2, ChevronDown, Circle, Target } from "lucide-react";

import { cn } from "@/lib/utils";

export type GoalStatus = "on_track" | "at_risk" | "completed" | "paused";

export interface GoalMilestone {
  id: string;
  title: string;
  completed: boolean;
}

export interface GoalCardProps {
  title: string;
  description?: string;
  current?: number;
  target?: number;
  unit?: string;
  progress?: number;
  status?: GoalStatus;
  targetDate?: string;
  milestones?: GoalMilestone[];
  className?: string;
}

const STATUS_BADGE: Record<GoalStatus, { label: string; className: string; barClass: string }> = {
  on_track: {
    label: "On Track",
    className: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
    barClass: "bg-sky-500",
  },
  at_risk: {
    label: "At Risk",
    className: "bg-amber-500/20 text-amber-700 dark:text-amber-300",
    barClass: "bg-amber-500",
  },
  completed: {
    label: "Completed",
    className: "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300",
    barClass: "bg-emerald-500",
  },
  paused: {
    label: "Paused",
    className: "bg-slate-500/15 text-slate-600 dark:text-zinc-400",
    barClass: "bg-slate-400",
  },
};

export const GoalCard: FC<GoalCardProps> = ({
  title,
  description,
  current,
  target,
  unit = "",
  progress,
  status = "on_track",
  targetDate,
  milestones = [],
  className,
}) => {
  const [milestonesOpen, setMilestonesOpen] = useState(milestones.length > 0);
  const [completedOverrides, setCompletedOverrides] = useState<Record<string, boolean>>({});

  const computedProgress =
    typeof progress === "number"
      ? Math.max(0, Math.min(100, Math.round(progress)))
      : typeof current === "number" && typeof target === "number" && target > 0
        ? Math.max(0, Math.min(100, Math.round((current / target) * 100)))
        : 0;

  const effectiveStatus: GoalStatus =
    computedProgress >= 100 ? "completed" : status;
  const badge = STATUS_BADGE[effectiveStatus];

  return (
    <div
      className={cn(
        "rounded-2xl border border-slate-900/10 bg-surface-1/75 p-4 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-zinc-900/80",
        className,
      )}
      data-goal-card="true"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2.5">
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-sky-500/15 text-sky-600 dark:text-sky-400">
            <Target className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-zinc-100">
              {title}
            </h3>
            {description && (
              <p className="mt-0.5 text-xs text-slate-600 dark:text-zinc-400">
                {description}
              </p>
            )}
          </div>
        </div>

        <span
          className={cn(
            "shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-semibold",
            badge.className,
          )}
        >
          {badge.label}
        </span>
      </div>

      {/* Progress bar */}
      <div className="mt-3.5 space-y-1.5">
        <div className="flex items-center justify-between text-xs">
          <span className="font-medium text-slate-600 dark:text-zinc-400">
            {typeof current === "number" && typeof target === "number"
              ? `${current}${unit} / ${target}${unit}`
              : "Progress"}
          </span>
          <span className="font-bold text-slate-900 dark:text-zinc-100">
            {computedProgress}%
          </span>
        </div>
        <div
          className="h-2 w-full overflow-hidden rounded-full bg-slate-200/80 dark:bg-zinc-800"
          role="progressbar"
          aria-valuenow={computedProgress}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className={cn("h-full rounded-full transition-all duration-300", badge.barClass)}
            style={{ width: `${computedProgress}%` }}
          />
        </div>
      </div>

      {targetDate && (
        <div className="mt-3 flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-zinc-400">
          <Calendar className="h-3.5 w-3.5" />
          <span>Target: {targetDate}</span>
        </div>
      )}

      {milestones.length > 0 && (
        <div className="mt-3 border-t border-slate-900/8 pt-2.5 dark:border-white/8">
          <button
            type="button"
            onClick={() => setMilestonesOpen((prev) => !prev)}
            className="flex w-full items-center justify-between text-xs font-semibold text-slate-700 dark:text-zinc-300"
          >
            <span>Milestones ({milestones.length})</span>
            <ChevronDown
              className={cn(
                "h-3.5 w-3.5 transition-transform",
                milestonesOpen && "rotate-180",
              )}
            />
          </button>

          {milestonesOpen && (
            <div className="mt-2 space-y-1.5">
              {milestones.map((m) => {
                const done = completedOverrides[m.id] ?? m.completed;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() =>
                      setCompletedOverrides((prev) => ({ ...prev, [m.id]: !done }))
                    }
                    className="flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-xs transition-colors hover:bg-slate-900/5 dark:hover:bg-white/5"
                  >
                    {done ? (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
                    ) : (
                      <Circle className="h-3.5 w-3.5 shrink-0 text-slate-400 dark:text-zinc-500" />
                    )}
                    <span
                      className={cn(
                        done
                          ? "line-through text-slate-400 dark:text-zinc-500"
                          : "text-slate-700 dark:text-zinc-200",
                      )}
                    >
                      {m.title}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
