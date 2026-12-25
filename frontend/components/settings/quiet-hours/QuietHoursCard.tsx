"use client";

import { Moon, ShieldAlert, Sun } from "lucide-react";
import { useMemo } from "react";
import RoundedSelect from "@/components/ui/RoundedSelect";
import { QuietHoursTimeline } from "./QuietHoursTimeline";
import { QuietHoursToggleRow } from "./QuietHoursToggleRow";
import {
  COMMON_TIMEZONES,
  formatHour,
  getLocalHourFraction,
  HOUR_OPTIONS,
  isLocalHourQuiet,
} from "./time-utils";
import type { QuietHoursStatus, QuietHoursValue } from "./types";

type QuietHoursCardProps = {
  value: QuietHoursValue;
  status?: QuietHoursStatus | null;
  onChange: (next: Partial<QuietHoursValue>) => void;
};

export default function QuietHoursCard({ value, status, onChange }: QuietHoursCardProps) {
  const localClock = useMemo(() => getLocalHourFraction(value.timezone), [value.timezone]);
  const isQuietNow = value.enabled ? isLocalHourQuiet(value, localClock.hour) : false;

  const statusLabel = !value.enabled
    ? "Off"
    : isQuietNow
      ? `Quiet now · until ${formatHour(value.end_hour)}`
      : `Scheduled · next ${formatHour(value.start_hour)}`;

  const handleStartChange = (raw: string) => {
    const nextStart = Number(raw);
    if (nextStart !== value.end_hour) onChange({ start_hour: nextStart });
  };

  const handleEndChange = (raw: string) => {
    const nextEnd = Number(raw);
    if (nextEnd !== value.start_hour) onChange({ end_hour: nextEnd });
  };

  return (
    <section aria-label="Quiet hours" className="theme-panel w-full space-y-5 rounded-2xl p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3.5">
          <div
            className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition-colors ${
              value.enabled
                ? "border-primary/25 bg-primary/10 text-primary"
                : "border-border bg-background/50 text-muted-foreground"
            }`}
          >
            {value.enabled ? <Moon size={18} /> : <Sun size={18} />}
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-foreground text-sm font-bold tracking-tight">Quiet hours</h2>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tabular-nums ${
                  !value.enabled
                    ? "border-border bg-background/50 text-muted-foreground"
                    : isQuietNow
                      ? "border-primary/30 bg-primary/12 text-primary"
                      : "border-success/25 bg-success/10 text-success"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    !value.enabled
                      ? "bg-muted-foreground/50"
                      : isQuietNow
                        ? "bg-primary animate-pulse"
                        : "bg-success"
                  }`}
                />
                {statusLabel}
              </span>
            </div>
            <p className="text-muted-foreground mt-1 max-w-2xl text-xs leading-relaxed">
              Automatically holds routine proactive alerts during your local quiet window. Only
              urgent items break through when enabled below.
            </p>
          </div>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={value.enabled}
          aria-label="Enable quiet hours"
          onClick={() => onChange({ enabled: !value.enabled })}
          className={`focus-visible:ring-primary/40 relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus-visible:ring-2 focus-visible:outline-none ${
            value.enabled ? "border-primary bg-primary" : "border-border bg-background/80"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 rounded-full bg-white shadow-sm transition-transform ${
              value.enabled ? "translate-x-6" : "translate-x-1"
            }`}
          />
        </button>
      </div>

      <QuietHoursTimeline
        value={value}
        localHour={localClock.hour}
        localMinute={localClock.minute}
        status={status}
      />

      <div
        className={`grid gap-4 transition-opacity duration-200 sm:grid-cols-3 ${
          value.enabled ? "opacity-100" : "opacity-60"
        }`}
      >
        <div className="grid gap-1.5">
          <span className="text-foreground text-xs font-semibold">Start time</span>
          <RoundedSelect
            label="Quiet hours start"
            value={String(value.start_hour)}
            disabled={!value.enabled}
            onChange={handleStartChange}
            options={HOUR_OPTIONS.map((option) => ({
              ...option,
              disabled: Number(option.value) === value.end_hour,
            }))}
            triggerClassName="px-3 py-2"
          />
        </div>

        <div className="grid gap-1.5">
          <span className="text-foreground text-xs font-semibold">End time</span>
          <RoundedSelect
            label="Quiet hours end"
            value={String(value.end_hour)}
            disabled={!value.enabled}
            onChange={handleEndChange}
            options={HOUR_OPTIONS.map((option) => ({
              ...option,
              disabled: Number(option.value) === value.start_hour,
            }))}
            triggerClassName="px-3 py-2"
          />
        </div>

        <label className="text-foreground grid gap-1.5 text-xs font-semibold">
          Time zone
          <input
            aria-label="Quiet hours time zone"
            value={value.timezone}
            disabled={!value.enabled}
            onChange={(event) => onChange({ timezone: event.target.value })}
            list="quiet-hours-timezones"
            className="border-border bg-background focus-visible:ring-primary/40 h-10 rounded-lg border px-3 py-2 text-xs font-normal focus-visible:ring-2 focus-visible:outline-none disabled:opacity-50"
          />
          <datalist id="quiet-hours-timezones">
            {COMMON_TIMEZONES.map((zone) => (
              <option key={zone} value={zone} />
            ))}
          </datalist>
        </label>
      </div>

      <QuietHoursToggleRow
        icon={
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-amber-500/25 bg-amber-500/10 text-amber-600 dark:text-amber-300">
            <ShieldAlert size={15} />
          </div>
        }
        title="Allow urgent alerts to break through"
        description="Lets urgent-priority tasks, meetings starting within 10 minutes, and failed automations notify you even during quiet hours."
        ariaLabel="Allow urgent alerts to break through"
        checked={value.urgent_breakthrough}
        disabled={!value.enabled}
        onToggle={() => onChange({ urgent_breakthrough: !value.urgent_breakthrough })}
      />
    </section>
  );
}
