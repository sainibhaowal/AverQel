"use client";

import { FileCode2, FileImage, FileSpreadsheet, FileText } from "lucide-react";
import { resolvePreviewKind } from "./constants";

export function AevoraSwitch({
  checked,
  onChange,
  ariaLabel,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  ariaLabel: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60 ${
        checked
          ? "border-emerald-600 bg-emerald-600 shadow-[0_0_12px_rgba(16,185,129,0.3)] dark:border-emerald-500 dark:bg-emerald-500"
          : "border-emerald-950/20 bg-emerald-950/15 dark:border-white/15 dark:bg-white/10"
      }`}
    >
      <span
        className={`pointer-events-none inline-block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform duration-200 ${
          checked ? "translate-x-4" : "translate-x-0.5"
        }`}
      />
    </button>
  );
}

export function AevoraRangeSlider({
  min,
  max,
  step,
  value,
  onChange,
  ariaLabel,
}: {
  min: number;
  max: number;
  step: number;
  value: number;
  onChange: (next: number) => void;
  ariaLabel?: string;
}) {
  const pct = max > min ? Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100)) : 0;
  return (
    <input
      type="range"
      aria-label={ariaLabel}
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      style={{
        background: `linear-gradient(to right, #10b981 0%, #06b6d4 ${pct}%, rgba(16, 83, 55, 0.16) ${pct}%, rgba(16, 83, 55, 0.16) 100%)`,
      }}
      className="h-1.5 w-full cursor-pointer appearance-none rounded-full accent-emerald-500 [&::-moz-range-thumb]:h-3.5 [&::-moz-range-thumb]:w-3.5 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-emerald-500 [&::-moz-range-thumb]:bg-white [&::-moz-range-thumb]:shadow-sm [&::-webkit-slider-thumb]:h-3.5 [&::-webkit-slider-thumb]:w-3.5 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-emerald-500 [&::-webkit-slider-thumb]:bg-white [&::-webkit-slider-thumb]:shadow-sm"
    />
  );
}


export function renderFileIcon(extension: string) {
  const kind = resolvePreviewKind(extension);
  if (kind === "image") return <FileImage size={13} className="shrink-0 text-amber-400" />;
  if (kind === "csv") return <FileSpreadsheet size={13} className="shrink-0 text-emerald-500" />;
  if (kind === "code" || kind === "html")
    return <FileCode2 size={13} className="shrink-0 text-violet-400" />;
  if (kind === "pdf" || kind === "office")
    return <FileText size={13} className="shrink-0 text-rose-400" />;
  return <FileText size={13} className="shrink-0 text-cyan-500" />;
}
