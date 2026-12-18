"use client";

import { AlertTriangle, RefreshCcw } from "lucide-react";
import type { ComponentType, ReactNode } from "react";

export const CARD_ENTER = {
  initial: { opacity: 0, y: 16 },
  animate: { opacity: 1, y: 0 },
};

export function ResourceError({
  message,
  onRetry,
  retryLabel,
  compact = false,
}: {
  message: string;
  onRetry: () => void;
  retryLabel: string;
  compact?: boolean;
}) {
  return (
    <div
      role="alert"
      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-300/70 bg-rose-50 text-rose-900 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200 ${
        compact ? "px-3 py-2 text-[11px]" : "px-4 py-3 text-xs"
      }`}
    >
      <span className="flex min-w-0 items-start gap-2">
        <AlertTriangle size={compact ? 13 : 15} className="mt-0.5 shrink-0" />
        <span className="min-w-0 leading-relaxed">{message}</span>
      </span>
      <button
        type="button"
        onClick={onRetry}
        aria-label={retryLabel}
        className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-2.5 py-1 text-[11px] font-bold text-rose-800 transition hover:bg-rose-100 dark:border-rose-400/30 dark:bg-rose-950/30 dark:text-rose-200 dark:hover:bg-rose-950/60"
      >
        <RefreshCcw size={11} />
        Retry
      </button>
    </div>
  );
}

export function SectionHeader({
  eyebrow,
  title,
  chip,
  accent = false,
}: {
  eyebrow: string;
  title: string;
  chip: ReactNode;
  accent?: boolean;
}) {
  return (
    <div className="border-glass-border flex items-center justify-between gap-3 border-b pb-3">
      <div className="min-w-0">
        <p className="text-foreground/54 text-[11px] font-semibold tracking-[0.18em] uppercase">
          {eyebrow}
        </p>
        <h2 className="text-foreground mt-1.5 text-lg font-semibold sm:text-xl">{title}</h2>
      </div>
      <div
        className={`${accent ? "theme-accent-pill" : "theme-chip"} shrink-0 rounded-md px-2.5 py-1 text-[11px] font-medium`}
      >
        {chip}
      </div>
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  body,
}: {
  icon: ComponentType<{ size?: number; className?: string }>;
  title: string;
  body: string;
}) {
  return (
    <div className="theme-card rounded-[1rem] border-dashed px-4 py-7 text-center">
      <div className="theme-accent-pill mx-auto flex h-11 w-11 items-center justify-center rounded-[0.95rem]">
        <Icon size={17} />
      </div>
      <p className="text-foreground mt-3 text-sm font-semibold">{title}</p>
      <p className="text-foreground/56 mt-2 text-xs leading-6">{body}</p>
    </div>
  );
}

export function formatBytes(bytes: number) {
  if (!bytes) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB", "GB", "TB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
}

export function formatRelativeDate(value: string | null | undefined) {
  if (!value) return "Unknown time";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown time";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatStatusLabel(status: string) {
  if (!status) return "Unknown";
  return status.replace(/_/g, " ");
}

export function toneClass(tone: "healthy" | "working" | "risk" | "neutral") {
  const map = {
    healthy:
      "!border-emerald-500/40 !bg-emerald-500/20 !text-emerald-700 dark:!border-emerald-500/25 dark:!bg-emerald-500/15 dark:!text-emerald-400",
    working:
      "!border-primary/40 !bg-primary/20 !text-primary dark:!border-primary/25 dark:!bg-primary/15 dark:!text-primary",
    risk: "!border-rose-500/40 !bg-rose-500/20 !text-rose-700 dark:!border-rose-500/25 dark:!bg-rose-500/15 dark:!text-rose-400",
    neutral:
      "!border-slate-500/40 !bg-slate-500/20 !text-slate-700 dark:!border-white/20 dark:!bg-white/10 dark:!text-slate-300",
  } as const;

  return { chip: map[tone] };
}
