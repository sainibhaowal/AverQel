"use client";

import type { FC } from "react";

import { cn } from "@/lib/utils";

export interface GaugeChartProps {
  value: number;
  max?: number;
  unit?: string;
  label?: string;
  subtitle?: string;
  className?: string;
}

export const GaugeChart: FC<GaugeChartProps> = ({
  value,
  max = 100,
  unit = "",
  label,
  subtitle,
  className,
}) => {
  const safeMax = max > 0 ? max : 100;
  const clamped = Math.max(0, Math.min(safeMax, value));
  const ratio = clamped / safeMax;

  const radius = 72;
  const circumference = Math.PI * radius;
  const dashOffset = circumference * (1 - ratio);

  const strokeColor =
    ratio >= 0.7
      ? "#10b981"
      : ratio >= 0.4
        ? "#f59e0b"
        : "#ef4444";

  return (
    <div
      className={cn(
        "flex w-full max-w-xs flex-col items-center rounded-2xl border border-slate-900/10 bg-white/80 p-4 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-zinc-900/80",
        className,
      )}
      data-gauge-chart="true"
    >
      <div className="relative flex flex-col items-center">
        <svg
          viewBox="0 0 180 105"
          className="h-32 w-48 overflow-visible"
          role="img"
          aria-label={label ?? `Gauge ${clamped}${unit}`}
        >
          {/* Background arc */}
          <path
            d="M 18 90 A 72 72 0 0 1 162 90"
            fill="none"
            className="stroke-slate-200 dark:stroke-zinc-800"
            strokeWidth={14}
            strokeLinecap="round"
          />
          {/* Value arc */}
          <path
            d="M 18 90 A 72 72 0 0 1 162 90"
            fill="none"
            stroke={strokeColor}
            strokeWidth={14}
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            style={{ transition: "stroke-dashoffset 0.5s ease-out" }}
          />
        </svg>

        <div className="absolute bottom-2 flex flex-col items-center">
          <div className="flex items-baseline gap-0.5">
            <span className="text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
              {Math.round(clamped)}
            </span>
            {unit && (
              <span className="text-xs font-semibold text-slate-500 dark:text-zinc-400">
                {unit}
              </span>
            )}
          </div>
          <span className="text-[10px] font-medium text-slate-500 dark:text-zinc-400">
            of {safeMax}
            {unit}
          </span>
        </div>
      </div>

      {label && (
        <p className="mt-1 text-sm font-semibold text-slate-900 dark:text-zinc-100">
          {label}
        </p>
      )}
      {subtitle && (
        <p className="mt-0.5 text-center text-xs text-slate-500 dark:text-zinc-400">
          {subtitle}
        </p>
      )}
    </div>
  );
};
