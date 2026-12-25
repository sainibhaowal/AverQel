"use client";

import type { ReactNode } from "react";

type QuietHoursToggleRowProps = {
  icon: ReactNode;
  title: string;
  description: string;
  ariaLabel: string;
  checked: boolean;
  disabled?: boolean;
  activeClassName?: string;
  onToggle: () => void;
};

export function QuietHoursToggleRow({
  icon,
  title,
  description,
  ariaLabel,
  checked,
  disabled = false,
  activeClassName = "border-amber-500 bg-amber-500",
  onToggle,
}: QuietHoursToggleRowProps) {
  return (
    <div className="border-border bg-background/30 flex flex-wrap items-center justify-between gap-4 rounded-xl border px-4 py-3.5">
      <div className="flex min-w-0 items-start gap-3">
        {icon}
        <div className="min-w-0">
          <p className="text-foreground text-xs font-semibold">{title}</p>
          <p className="text-muted-foreground mt-0.5 text-[11px] leading-relaxed">{description}</p>
        </div>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={ariaLabel}
        disabled={disabled}
        onClick={onToggle}
        className={`focus-visible:ring-primary/40 relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus-visible:ring-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-45 ${
          checked && !disabled ? activeClassName : "border-border bg-background/80"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 rounded-full bg-white shadow-sm transition-transform ${
            checked ? "translate-x-6" : "translate-x-1"
          }`}
        />
      </button>
    </div>
  );
}
