"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Calendar, Check, Code2, Copy, Eye } from "lucide-react";

import {
  CalendarEventCard,
  EventLocation,
  EventTime,
  EventTitle,
  type EventStatus,
  type EventVariant,
} from "./CalendarEventCard";

export interface ParsedCalendarEvent {
  id: string;
  title: string;
  startTime: string;
  endTime?: string;
  location?: string;
  eventColor: string;
  label?: string;
  variant: EventVariant;
  status: EventStatus;
  buttonColor: "primary" | "danger";
  actionLabel: string;
  completedLabel: string;
  isDotted: boolean;
  opacity?: number;
}

export interface ParsedCalendarPayload {
  title?: string;
  events: ParsedCalendarEvent[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asBoolean(value: unknown): boolean | undefined {
  return typeof value === "boolean" ? value : undefined;
}

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function normalizeEvent(raw: unknown, index: number): ParsedCalendarEvent | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;

  const title = asString(item.title) ?? asString(item.name) ?? asString(item.summary);
  const startTime =
    asString(item.startTime) ??
    asString(item.start_time) ??
    asString(item.time) ??
    asString(item.date);

  if (!title || !startTime) return null;

  const endTime = asString(item.endTime) ?? asString(item.end_time);
  const location = asString(item.location) ?? asString(item.room) ?? asString(item.place);
  const eventColor =
    asString(item.eventColor) ??
    asString(item.event_color) ??
    asString(item.color) ??
    "#3b82f6";
  const label = asString(item.label) ?? asString(item.tag);

  const rawVariant = asString(item.variant);
  const actionLabel =
    asString(item.actionLabel) ??
    asString(item.action_label) ??
    (rawVariant === "action" ? "Confirm" : undefined);
  const variant: EventVariant =
    rawVariant === "action" || Boolean(actionLabel) ? "action" : "display";

  const rawStatus = asString(item.status);
  const status: EventStatus =
    rawStatus === "loading" || rawStatus === "completed" ? rawStatus : "idle";

  const rawButtonColor = asString(item.buttonColor) ?? asString(item.button_color);
  const buttonColor: "primary" | "danger" =
    rawButtonColor === "danger" ? "danger" : "primary";

  const completedLabel =
    asString(item.completedLabel) ?? asString(item.completed_label) ?? "Completed";
  const isDotted =
    asBoolean(item.isDotted) ?? asBoolean(item.is_dotted) ?? false;
  const opacity = asNumber(item.opacity);

  return {
    id: asString(item.id) ?? `calendar-event-${index}`,
    title,
    startTime,
    endTime,
    location,
    eventColor,
    label,
    variant,
    status,
    buttonColor,
    actionLabel: actionLabel ?? "Confirm",
    completedLabel,
    isDotted,
    opacity,
  };
}

export function parseCalendarPayload(source: string): ParsedCalendarPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const events = parsed
      .map((item, idx) => normalizeEvent(item, idx))
      .filter((item): item is ParsedCalendarEvent => item !== null);
    return events.length > 0 ? { events } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    if (Array.isArray(record.events)) {
      const events = record.events
        .map((item, idx) => normalizeEvent(item, idx))
        .filter((item): item is ParsedCalendarEvent => item !== null);
      if (events.length === 0) return null;
      return {
        title: asString(record.title),
        events,
      };
    }

    const single = normalizeEvent(record, 0);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        events: [single],
      };
    }
  }

  return null;
}

export interface SharedCalendarBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedCalendarBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedCalendarBlockProps) {
  const payload = useMemo(() => parseCalendarPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const [statusOverrides, setStatusOverrides] = useState<Record<string, EventStatus>>({});
  const timersRef = useRef<number[]>([]);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      for (const timerId of timersRef.current) {
        window.clearTimeout(timerId);
      }
      timersRef.current = [];
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering calendar events...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      const timerId = window.setTimeout(() => setCopied(false), 1600);
      timersRef.current.push(timerId);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  const handleAction = (eventId: string) => {
    setStatusOverrides((prev) => ({ ...prev, [eventId]: "loading" }));
    const timerId = window.setTimeout(() => {
      setStatusOverrides((prev) => ({ ...prev, [eventId]: "completed" }));
    }, 650);
    timersRef.current.push(timerId);
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-calendar-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Calendar className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Calendar"}</span>
          <span className="rounded-full border border-border/70 bg-surface-1/75 px-2 py-0.5 text-[10px] font-medium text-slate-600 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-400">
            {payload.events.length} {payload.events.length === 1 ? "event" : "events"}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-border/80 bg-surface-1/75 p-0.5 dark:border-white/12 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Code2 className="h-3 w-3" />
              <span>Code</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-border/80 bg-surface-1/75 px-2 py-0 text-[11px] leading-none font-medium text-slate-700 transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy calendar JSON"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {viewMode === "preview" ? (
        <div className="flex flex-col gap-3 p-3.5">
          {payload.events.map((event) => {
            const effectiveStatus = statusOverrides[event.id] ?? event.status;
            return (
              <CalendarEventCard
                key={event.id}
                eventColor={event.eventColor}
                label={event.label}
                variant={event.variant}
                status={effectiveStatus}
                buttonColor={event.buttonColor}
                actionLabel={event.actionLabel}
                completedLabel={event.completedLabel}
                isDotted={event.isDotted}
                opacity={event.opacity}
                onAction={
                  event.variant === "action"
                    ? () => handleAction(event.id)
                    : undefined
                }
              >
                <EventTitle>{event.title}</EventTitle>
                <EventTime startTime={event.startTime} endTime={event.endTime} />
                {event.location && <EventLocation>{event.location}</EventLocation>}
              </CalendarEventCard>
            );
          })}
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
