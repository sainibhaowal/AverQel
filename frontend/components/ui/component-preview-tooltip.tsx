"use client";

import {
  type FC,
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { Bell, CheckCircle2, Circle } from "lucide-react";

import {
  CalendarEventCard,
  EventLocation,
  EventTime,
  EventTitle,
} from "@/components/markdown/CalendarEventCard";
import { cn } from "@/lib/utils";

export type PreviewTooltipSide = "top" | "right" | "bottom" | "left";

export interface ComponentPreviewTooltipProps {
  componentName: string;
  children: ReactNode;
  width?: number;
  height?: number;
  scale?: number;
  side?: PreviewTooltipSide;
  className?: string;
  previewContent?: ReactNode;
}

const TodoItemPreview: FC = () => {
  const [checked, setChecked] = useState(false);
  return (
    <div className="w-full max-w-[260px] rounded-xl border border-slate-900/10 bg-white/90 p-3 shadow-sm dark:border-white/10 dark:bg-zinc-900/90">
      <button
        type="button"
        onClick={() => setChecked((prev) => !prev)}
        className="flex w-full items-start gap-2.5 text-left"
      >
        {checked ? (
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
        ) : (
          <Circle className="mt-0.5 h-4 w-4 shrink-0 text-slate-400 dark:text-zinc-500" />
        )}
        <div className="min-w-0 flex-1">
          <p
            className={cn(
              "text-sm font-medium",
              checked
                ? "line-through text-slate-400 dark:text-zinc-500"
                : "text-slate-900 dark:text-zinc-100",
            )}
          >
            Review Q3 roadmap
          </p>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-zinc-400">
            Due today · High priority
          </p>
        </div>
      </button>
    </div>
  );
};

const NotificationCardPreview: FC = () => (
  <div className="w-full max-w-[260px] rounded-xl border border-sky-500/25 bg-sky-500/10 p-3 shadow-sm dark:border-sky-400/20 dark:bg-sky-500/15">
    <div className="flex items-start gap-2.5">
      <div className="mt-0.5 rounded-lg bg-sky-500/20 p-1.5 text-sky-600 dark:text-sky-300">
        <Bell className="h-3.5 w-3.5" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold text-slate-900 dark:text-zinc-100">
          Deployment Ready
        </p>
        <p className="mt-0.5 text-[11px] text-slate-600 dark:text-zinc-300">
          Build #428 passed all quality gates.
        </p>
      </div>
    </div>
  </div>
);

const CalendarEventCardPreview: FC = () => (
  <div className="w-full max-w-[270px]">
    <CalendarEventCard eventColor="#3b82f6" label="Upcoming">
      <EventTitle>Team Sync</EventTitle>
      <EventTime startTime="9:00 AM" endTime="10:00 AM" />
      <EventLocation>Conference Room A</EventLocation>
    </CalendarEventCard>
  </div>
);

const MetricCardPreview: FC = () => (
  <div className="w-full max-w-[240px] rounded-xl border border-emerald-500/25 bg-emerald-500/10 p-3.5 shadow-sm">
    <p className="text-[11px] font-semibold tracking-wide text-emerald-700 uppercase dark:text-emerald-300">
      Active Uptime
    </p>
    <p className="mt-1 text-2xl font-bold text-slate-900 dark:text-zinc-50">
      99.98%
    </p>
    <p className="mt-0.5 text-xs text-slate-600 dark:text-zinc-400">
      +0.12% vs last 30 days
    </p>
  </div>
);

const BUILTIN_PREVIEWS: Record<string, FC> = {
  "todo-item": TodoItemPreview,
  "notification-card": NotificationCardPreview,
  "calendar-event-card": CalendarEventCardPreview,
  calendar: CalendarEventCardPreview,
  "metric-card": MetricCardPreview,
};

interface Coordinates {
  top: number;
  left: number;
}

export const ComponentPreviewTooltip: FC<ComponentPreviewTooltipProps> = ({
  componentName,
  children,
  width = 300,
  height = 200,
  scale = 0.8,
  side = "top",
  className,
  previewContent,
}) => {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<Coordinates | null>(null);
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const closeTimerRef = useRef<number | null>(null);

  const normalizedKey = componentName.trim().toLowerCase();
  const BuiltinPreview = BUILTIN_PREVIEWS[normalizedKey] ?? null;
  const safeScale = scale > 0 ? scale : 0.8;

  useEffect(() => {
    return () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  const updatePosition = useCallback(() => {
    const el = triggerRef.current;
    if (!el || typeof window === "undefined") return;

    const rect = el.getBoundingClientRect();
    const offset = 10;
    const viewportW = window.innerWidth;
    const viewportH = window.innerHeight;

    let top = rect.top - height - offset;
    let left = rect.left + rect.width / 2 - width / 2;

    if (side === "bottom") {
      top = rect.bottom + offset;
    } else if (side === "left") {
      top = rect.top + rect.height / 2 - height / 2;
      left = rect.left - width - offset;
    } else if (side === "right") {
      top = rect.top + rect.height / 2 - height / 2;
      left = rect.right + offset;
    }

    left = Math.max(8, Math.min(viewportW - width - 8, left));
    top = Math.max(8, Math.min(viewportH - height - 8, top));

    setCoords({ top, left });
  }, [height, side, width]);

  const handleOpen = () => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    updatePosition();
    setOpen(true);
  };

  const handleClose = () => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
    }
    closeTimerRef.current = window.setTimeout(() => {
      setOpen(false);
    }, 90);
  };

  useEffect(() => {
    if (!open) return;
    updatePosition();
    window.addEventListener("scroll", updatePosition, true);
    window.addEventListener("resize", updatePosition);
    return () => {
      window.removeEventListener("scroll", updatePosition, true);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open, updatePosition]);

  const tooltipNode =
    typeof document !== "undefined" && open && coords ? (
      <div
        role="tooltip"
        data-component-preview-tooltip={componentName}
        data-side={side}
        onMouseEnter={handleOpen}
        onMouseLeave={handleClose}
        className={cn(
          "fixed z-50 overflow-hidden rounded-3xl border shadow-xl backdrop-blur-md transition-all duration-150",
          "border-slate-900/12 bg-white/95 text-slate-950 dark:border-white/12 dark:bg-zinc-900/95 dark:text-zinc-50",
        )}
        style={{
          top: coords.top,
          left: coords.left,
          width,
          height,
        }}
      >
        <div className="flex h-full w-full flex-col p-3">
          <div className="relative flex-1 overflow-hidden rounded-2xl border border-slate-900/8 bg-slate-50/85 dark:border-white/8 dark:bg-zinc-950/60">
            {previewContent ? (
              <div
                className="origin-top-left absolute top-0 left-0"
                style={{
                  width: `${100 / safeScale}%`,
                  height: `${100 / safeScale}%`,
                  transform: `scale(${safeScale})`,
                }}
              >
                <div className="flex h-full w-full items-center justify-center p-4">
                  {previewContent}
                </div>
              </div>
            ) : BuiltinPreview ? (
              <div
                className="origin-top-left absolute top-0 left-0"
                style={{
                  width: `${100 / safeScale}%`,
                  height: `${100 / safeScale}%`,
                  transform: `scale(${safeScale})`,
                }}
              >
                <div className="flex h-full w-full items-center justify-center p-4">
                  <BuiltinPreview />
                </div>
              </div>
            ) : (
              <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-500 dark:text-zinc-400">
                Preview not found
              </div>
            )}
          </div>
        </div>
      </div>
    ) : null;

  return (
    <>
      <span
        ref={triggerRef}
        tabIndex={0}
        onMouseEnter={handleOpen}
        onMouseLeave={handleClose}
        onFocus={handleOpen}
        onBlur={handleClose}
        className={cn("inline-block cursor-help", className)}
      >
        {children}
      </span>
      {tooltipNode ? createPortal(tooltipNode, document.body) : null}
    </>
  );
};
