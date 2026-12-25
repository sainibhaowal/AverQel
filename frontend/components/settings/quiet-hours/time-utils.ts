import type { QuietHoursValue } from "./types";

export const HOUR_OPTIONS = Array.from({ length: 24 }, (_, hour) => ({
  value: String(hour),
  label: formatHour(hour),
}));

export const TIMELINE_MARKS = [
  { axis: 12, label: "Noon" },
  { axis: 18, label: "18:00" },
  { axis: 24, label: "Midnight" },
  { axis: 30, label: "06:00" },
  { axis: 36, label: "Noon" },
];

export const COMMON_TIMEZONES = [
  "UTC",
  "Europe/Berlin",
  "Europe/London",
  "Europe/Paris",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Asia/Kolkata",
  "Asia/Tokyo",
  "Asia/Singapore",
  "Australia/Sydney",
];

export function formatHour(hour: number): string {
  const normalized = ((hour % 24) + 24) % 24;
  return `${String(normalized).padStart(2, "0")}:00`;
}

export function getLocalHourFraction(timezone: string): { hour: number; minute: number } {
  try {
    const formatter = new Intl.DateTimeFormat("en-GB", {
      timeZone: timezone || "UTC",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
    const parts = formatter.formatToParts(new Date());
    const hourPart = Number(parts.find((part) => part.type === "hour")?.value ?? 0);
    const minutePart = Number(parts.find((part) => part.type === "minute")?.value ?? 0);
    return {
      hour: Number.isFinite(hourPart) ? hourPart % 24 : 0,
      minute: Number.isFinite(minutePart) ? minutePart % 60 : 0,
    };
  } catch {
    const now = new Date();
    return { hour: now.getUTCHours(), minute: now.getUTCMinutes() };
  }
}

export function isLocalHourQuiet(value: QuietHoursValue, hour: number): boolean {
  if (!value.enabled) return false;
  if (value.start_hour < value.end_hour) {
    return hour >= value.start_hour && hour < value.end_hour;
  }
  return hour >= value.start_hour || hour < value.end_hour;
}

/** Highlighted segments on the 24-hour Noon (12) -> Midnight (24) -> Noon (36) axis. */
export function buildQuietSegments(
  startHour: number,
  endHour: number,
): Array<{ left: number; width: number }> {
  const toAxis = (hour: number) => (hour < 12 ? hour + 24 : hour);
  const startAxis = toAxis(startHour);
  const endAxis = toAxis(endHour);

  if (startAxis < endAxis) {
    return [{ left: ((startAxis - 12) / 24) * 100, width: ((endAxis - startAxis) / 24) * 100 }];
  }
  return [
    { left: ((startAxis - 12) / 24) * 100, width: ((36 - startAxis) / 24) * 100 },
    { left: 0, width: ((endAxis - 12) / 24) * 100 },
  ];
}
