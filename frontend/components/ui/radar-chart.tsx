"use client";

import { useState } from "react";

import { cn } from "@/lib/utils";

const CHART_COLORS = ["#00bbff", "#34d399", "#60a5fa", "#f472b6", "#fb923c"];

function toKeys(v: string | string[]): string[] {
  return Array.isArray(v) ? v : [v];
}

export type RadarChartProps = {
  data: Array<Record<string, string | number>>;
  angleKey: string;
  valueKeys: string | string[];
  title?: string;
  description?: string;
  footer?: string;
  colors?: string[];
  className?: string;
  ariaLabel?: string;
};

export function RadarChart({
  data,
  angleKey,
  valueKeys,
  title,
  description,
  footer,
  colors = CHART_COLORS,
  className,
  ariaLabel,
}: RadarChartProps) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const keys = toKeys(valueKeys);
  const showLegend = keys.length > 1;

  if (!data || data.length === 0 || keys.length === 0) {
    return null;
  }

  const maxVal = Math.max(
    1,
    ...data.flatMap((row) =>
      keys.map((key) => {
        const val = Number(row[key]);
        return Number.isFinite(val) ? val : 0;
      }),
    ),
  );

  const cx = 180;
  const cy = 145;
  const radius = 92;
  const levels = 4;
  const count = data.length;

  const getPoint = (index: number, valueRatio: number) => {
    const angle = (Math.PI * 2 * index) / count - Math.PI / 2;
    return {
      x: cx + Math.cos(angle) * radius * valueRatio,
      y: cy + Math.sin(angle) * radius * valueRatio,
      angle,
    };
  };

  return (
    <div
      className={cn(
        "w-full max-w-3xl rounded-2xl border border-slate-900/10 bg-white/80 p-4 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-zinc-900/80",
        className,
      )}
      data-radar-chart="true"
    >
      {(title || description) && (
        <div className="mb-2">
          {title && (
            <p className="text-sm font-semibold text-slate-900 dark:text-zinc-100">
              {title}
            </p>
          )}
          {description && (
            <p className="text-xs text-slate-500 dark:text-zinc-400">
              {description}
            </p>
          )}
        </div>
      )}

      <div className="relative flex flex-col items-center">
        <svg
          viewBox="0 0 360 290"
          className="h-64 w-full max-w-[380px] overflow-visible"
          role="img"
          aria-label={ariaLabel ?? title ?? "Radar chart"}
        >
          {/* Concentric polar grid */}
          {Array.from({ length: levels }, (_, lvlIdx) => {
            const ratio = (lvlIdx + 1) / levels;
            const points = data
              .map((_, i) => {
                const pt = getPoint(i, ratio);
                return `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`;
              })
              .join(" ");
            return (
              <polygon
                key={lvlIdx}
                points={points}
                fill="none"
                className="stroke-slate-300 dark:stroke-zinc-700"
                strokeWidth={1}
              />
            );
          })}

          {/* Radial axis lines */}
          {data.map((_, i) => {
            const outer = getPoint(i, 1);
            return (
              <line
                key={i}
                x1={cx}
                y1={cy}
                x2={outer.x}
                y2={outer.y}
                className="stroke-slate-300/80 dark:stroke-zinc-700/80"
                strokeWidth={1}
              />
            );
          })}

          {/* Series polygons */}
          {keys.map((key, seriesIdx) => {
            const color = colors[seriesIdx % colors.length];
            const points = data
              .map((row, i) => {
                const raw = Number(row[key]);
                const ratio = Number.isFinite(raw) ? Math.max(0, raw) / maxVal : 0;
                const pt = getPoint(i, ratio);
                return `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`;
              })
              .join(" ");

            return (
              <g key={key}>
                <polygon
                  points={points}
                  fill={color}
                  fillOpacity={0.2}
                  stroke={color}
                  strokeWidth={2}
                />
                {data.map((row, i) => {
                  const raw = Number(row[key]);
                  const ratio = Number.isFinite(raw) ? Math.max(0, raw) / maxVal : 0;
                  const pt = getPoint(i, ratio);
                  return (
                    <circle
                      key={`${key}-${i}`}
                      cx={pt.x}
                      cy={pt.y}
                      r={hoveredIndex === i ? 4.5 : 3}
                      fill={color}
                      className="cursor-pointer transition-all"
                      onMouseEnter={() => setHoveredIndex(i)}
                      onMouseLeave={() => setHoveredIndex(null)}
                    />
                  );
                })}
              </g>
            );
          })}

          {/* Axis value + dimension labels */}
          {data.map((row, i) => {
            const labelPt = getPoint(i, 1.24);
            const vals = keys.map((k) => row[k]).join(" / ");
            const cos = Math.cos(labelPt.angle);
            const textAnchor =
              Math.abs(cos) < 0.2 ? "middle" : cos > 0 ? "start" : "end";
            return (
              <text
                key={`label-${i}`}
                x={labelPt.x}
                y={labelPt.y}
                textAnchor={textAnchor}
                fontSize={11}
                className="cursor-pointer select-none"
                onMouseEnter={() => setHoveredIndex(i)}
                onMouseLeave={() => setHoveredIndex(null)}
              >
                <tspan className="fill-slate-900 font-semibold dark:fill-zinc-100">
                  {vals}
                </tspan>
                <tspan
                  x={labelPt.x}
                  dy="1.15em"
                  fontSize={10}
                  className="fill-slate-500 dark:fill-zinc-400"
                >
                  {String(row[angleKey] ?? "")}
                </tspan>
              </text>
            );
          })}
        </svg>

        {hoveredIndex !== null && data[hoveredIndex] && (
          <div className="mt-1 rounded-xl border border-slate-900/10 bg-slate-900/5 px-3 py-1.5 text-xs text-slate-700 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-200">
            <span className="font-semibold">
              {String(data[hoveredIndex][angleKey] ?? "")}:{" "}
            </span>
            {keys
              .map((k) => `${k}: ${String(data[hoveredIndex][k] ?? "-")}`)
              .join(" · ")}
          </div>
        )}

        {showLegend && (
          <div className="mt-2 flex flex-wrap items-center justify-center gap-4">
            {keys.map((key, i) => (
              <div key={key} className="flex items-center gap-1.5 text-xs">
                <span
                  className="h-2.5 w-2.5 rounded-sm"
                  style={{ backgroundColor: colors[i % colors.length] }}
                />
                <span className="font-medium text-slate-700 dark:text-zinc-300">
                  {key}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {footer && (
        <p className="mt-2 text-xs text-slate-500 dark:text-zinc-400">
          {footer}
        </p>
      )}
    </div>
  );
}
