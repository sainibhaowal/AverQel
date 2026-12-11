"use client";

import type { FC, ReactNode } from "react";
import { Check, Loader2 } from "lucide-react";

import { RaisedButton } from "@/components/ui/raised-button";
import { cn } from "@/lib/utils";

export type EventStatus = "idle" | "loading" | "completed";
export type EventVariant = "display" | "action";

export interface CalendarEventCardProps {
  eventColor: string;
  status?: EventStatus;
  label?: string;
  children: ReactNode;
  variant?: EventVariant;
  buttonColor?: "primary" | "danger";
  actionLabel?: string;
  completedLabel?: string;
  onAction?: () => void;
  isDotted?: boolean;
  opacity?: number;
  className?: string;
}

export const CalendarEventCard: FC<CalendarEventCardProps> = ({
  eventColor,
  status = "idle",
  label,
  children,
  variant = "display",
  buttonColor = "primary",
  actionLabel = "Confirm",
  completedLabel = "Completed",
  onAction,
  isDotted = false,
  opacity = 1,
  className,
}) => {
  const hasAction = variant === "action" && typeof onAction === "function";
  const finalOpacity = status === "completed" ? 0.68 : opacity;
  const safeColor = eventColor || "#3b82f6";

  const buttonColorClasses = {
    primary:
      "bg-sky-600 hover:bg-sky-500 text-white shadow-sm shadow-sky-600/20 dark:bg-sky-500 dark:hover:bg-sky-400",
    danger:
      "bg-rose-600 hover:bg-rose-500 text-white shadow-sm shadow-rose-600/20 dark:bg-rose-500 dark:hover:bg-rose-400",
  };

  return (
    <div
      className={cn(
        "relative flex gap-3 rounded-xl p-3.5 pr-3 pl-5 transition-all duration-200 backdrop-blur-sm",
        hasAction ? "items-end justify-between" : "items-start",
        isDotted
          ? "border-2 border-dashed"
          : "border border-slate-900/10 dark:border-white/10",
        className,
      )}
      style={{
        ...(isDotted
          ? {
              borderColor: `${safeColor}85`,
              backgroundColor: `${safeColor}14`,
            }
          : {
              backgroundColor: `${safeColor}1a`,
            }),
        opacity: finalOpacity,
      }}
    >
      {/* Color indicator bar */}
      <div className="pointer-events-none absolute top-0 left-1.5 flex h-full items-center">
        <div
          className="h-[78%] w-1 shrink-0 rounded-full"
          style={{
            backgroundColor: safeColor,
          }}
        />
      </div>

      {/* Content */}
      <div className="min-w-0 flex-1 space-y-0.5">
        {label && (
          <div
            className={cn(
              "mb-1 text-[11px] font-semibold tracking-wide uppercase",
              isDotted
                ? "text-sky-700 dark:text-sky-300"
                : "text-slate-600 dark:text-zinc-400",
            )}
          >
            {label}
          </div>
        )}
        {children}
      </div>

      {/* Action button */}
      {hasAction && (
        <RaisedButton
          type="button"
          size="sm"
          color={buttonColor === "danger" ? "#ef4444" : "#0284c7"}
          disabled={status === "completed" || status === "loading"}
          onClick={onAction}
          className="shrink-0 px-3.5 py-2 text-xs font-semibold"
        >
          {status === "loading" ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>{actionLabel}</span>
            </>
          ) : status === "completed" ? (
            <>
              <Check className="h-3.5 w-3.5" />
              <span>{completedLabel}</span>
            </>
          ) : (
            <span>{actionLabel}</span>
          )}
        </RaisedButton>
      )}
    </div>
  );
};

export interface EventTitleProps {
  children: ReactNode;
  className?: string;
}

export const EventTitle: FC<EventTitleProps> = ({ children, className }) => (
  <h3
    className={cn(
      "text-sm font-semibold leading-snug text-slate-900 dark:text-zinc-100",
      className,
    )}
  >
    {children}
  </h3>
);

export interface EventTimeProps {
  startTime: string;
  endTime?: string;
  className?: string;
}

export const EventTime: FC<EventTimeProps> = ({
  startTime,
  endTime,
  className,
}) => (
  <p className={cn("text-xs font-medium text-slate-700 dark:text-zinc-300", className)}>
    {startTime}
    {endTime ? ` - ${endTime}` : ""}
  </p>
);

export interface EventLocationProps {
  children: ReactNode;
  className?: string;
}

export const EventLocation: FC<EventLocationProps> = ({
  children,
  className,
}) => (
  <p className={cn("text-xs text-slate-600 dark:text-zinc-400", className)}>
    {children}
  </p>
);
