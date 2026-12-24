"use client";

import { ArrowDown, ArrowRight, ArrowUp } from "lucide-react";

import { cn } from "@/lib/utils";

export type StatRowTrend = "up" | "down" | "neutral";

export type StatRowProps = {
  title: string;
  value: string | number;
  unit?: string;
  trend?: StatRowTrend;
  trendLabel?: string;
  className?: string;
};

const TREND_STYLES: Record<StatRowTrend, { color: string }> = {
  up: { color: "text-emerald-600 dark:text-emerald-400" },
  down: { color: "text-rose-600 dark:text-rose-400" },
  neutral: { color: "text-slate-500 dark:text-zinc-400" },
};

function TrendIcon({
  trend,
  className,
}: {
  trend: StatRowTrend;
  className?: string;
}) {
  if (trend === "up") return <ArrowUp className={className} />;
  if (trend === "down") return <ArrowDown className={className} />;
  return <ArrowRight className={className} />;
}

export function StatRow(props: StatRowProps) {
  const trendStyle = props.trend ? TREND_STYLES[props.trend] : null;
  return (
    <div
      className={cn(
        "flex h-full w-fit min-w-[180px] flex-col justify-between gap-2 rounded-2xl border border-slate-900/10 bg-surface-1/75 p-4 text-slate-900 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-zinc-900/80 dark:text-zinc-100",
        props.className,
      )}
      data-stat-row="true"
    >
      <p className="truncate text-xs font-medium text-slate-500 dark:text-zinc-400">
        {props.title}
      </p>
      <div className="flex items-end gap-1">
        <span className="text-3xl leading-none font-bold tracking-tight text-slate-900 dark:text-white">
          {props.value}
        </span>
        {props.unit && (
          <span className="mb-0.5 text-sm font-medium text-slate-500 dark:text-zinc-400">
            {props.unit}
          </span>
        )}
      </div>
      <div className="flex h-4 items-center">
        {trendStyle && props.trendLabel && props.trend ? (
          <div className={cn("flex items-center gap-1", trendStyle.color)}>
            <TrendIcon
              trend={props.trend}
              className={cn("h-3.5 w-3.5", trendStyle.color)}
            />
            <span className="text-xs font-semibold">{props.trendLabel}</span>
          </div>
        ) : null}
      </div>
    </div>
  );
}
