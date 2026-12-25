"use client";

import { Clock } from "lucide-react";
import { useMemo } from "react";
import { buildQuietSegments, formatHour, TIMELINE_MARKS } from "./time-utils";
import type { QuietHoursStatus, QuietHoursValue } from "./types";

type QuietHoursTimelineProps = {
  value: QuietHoursValue;
  localHour: number;
  localMinute: number;
  status?: QuietHoursStatus | null;
};

export function QuietHoursTimeline({
  value,
  localHour,
  localMinute,
  status,
}: QuietHoursTimelineProps) {
  const durationHours = (value.end_hour - value.start_hour + 24) % 24;
  const segments = useMemo(
    () => (value.enabled ? buildQuietSegments(value.start_hour, value.end_hour) : []),
    [value.enabled, value.start_hour, value.end_hour],
  );
  const nowAxis = (localHour < 12 ? localHour + 24 : localHour) + localMinute / 60;
  const nowPercent = ((nowAxis - 12) / 24) * 100;
  const localTimeLabel = `${String(localHour).padStart(2, "0")}:${String(localMinute).padStart(
    2,
    "0",
  )}`;
  const displayedLocalTime =
    status?.timezone === value.timezone && status?.local_time ? status.local_time : localTimeLabel;

  return (
    <div
      className={`border-border bg-background/35 rounded-xl border px-4 py-4 transition-opacity duration-200 ${
        value.enabled ? "opacity-100" : "opacity-50"
      }`}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="text-foreground flex items-center gap-2 font-semibold tabular-nums">
          <span>
            {value.enabled
              ? `${formatHour(value.start_hour)} – ${formatHour(value.end_hour)}`
              : "Disabled"}
          </span>
          {value.enabled && (
            <span className="border-border bg-background/60 text-muted-foreground rounded-md border px-2 py-0.5 text-[10px] font-medium">
              {durationHours} {durationHours === 1 ? "hour" : "hours"}
            </span>
          )}
        </div>
        <div className="text-muted-foreground flex items-center gap-1.5 text-[11px] tabular-nums">
          <Clock size={12} />
          <span>
            Local time: {displayedLocalTime} ({value.timezone})
          </span>
        </div>
      </div>

      <div className="bg-muted/40 relative h-3 w-full overflow-visible rounded-full">
        {segments.map((segment, index) => (
          <div
            key={`${segment.left}-${index}`}
            className="bg-primary/70 absolute inset-y-0 rounded-full transition-all duration-200"
            style={{
              left: `${Math.max(0, Math.min(100, segment.left))}%`,
              width: `${Math.max(0, Math.min(100, segment.width))}%`,
            }}
          />
        ))}
        <div
          title={`Current local time (${displayedLocalTime})`}
          className="border-background bg-foreground absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 shadow-sm transition-all duration-300"
          style={{ left: `${Math.max(0, Math.min(100, nowPercent))}%` }}
        />
      </div>

      <div className="text-muted-foreground mt-2.5 flex items-center justify-between text-[10px] font-medium tabular-nums">
        {TIMELINE_MARKS.map((mark) => (
          <span key={mark.axis}>{mark.label}</span>
        ))}
      </div>
    </div>
  );
}
