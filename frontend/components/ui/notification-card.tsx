"use client";

import type { FC, ReactNode } from "react";
import {
  AlertCircle,
  Check,
  Clock,
  ExternalLink,
  Loader2,
} from "lucide-react";

import { cn } from "@/lib/utils";

export type NotificationStatus = "unread" | "read" | "archived";
export type ActionType = "redirect" | "api_call" | "workflow" | "modal";
export type ActionStyle = "primary" | "danger" | "default";

export interface NotificationAction {
  id: string;
  label: string;
  type: ActionType;
  style?: ActionStyle;
  executed?: boolean;
}

export interface NotificationCardProps {
  id: string;
  title: string;
  body: string;
  status?: NotificationStatus;
  createdAt?: string | Date;
  actions?: NotificationAction[];
  onMarkAsRead?: (id: string) => void;
  onAction?: (
    notificationId: string,
    actionId: string,
    actionType: ActionType,
  ) => void;
  loadingActionId?: string;
  icon?: ReactNode;
  className?: string;
}

function formatDate(date: string | Date): string {
  const d = new Date(date);
  if (Number.isNaN(d.getTime())) return String(date);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffMins = Math.floor(diffMs / (1000 * 60));
  const diffHours = Math.floor(diffMs / (1000 * 60 * 60));
  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));

  if (diffMins < 1) return "Just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays < 7) return `${diffDays}d ago`;

  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function getActionIcon(actionType: ActionType) {
  switch (actionType) {
    case "redirect":
      return <ExternalLink className="h-3 w-3" />;
    case "api_call":
      return <Check className="h-3 w-3" />;
    case "workflow":
      return <Clock className="h-3 w-3" />;
    case "modal":
      return <AlertCircle className="h-3 w-3" />;
    default:
      return null;
  }
}

export const NotificationCard: FC<NotificationCardProps> = ({
  id,
  title,
  body,
  status = "unread",
  createdAt,
  actions = [],
  onMarkAsRead,
  onAction,
  loadingActionId,
  icon,
  className,
}) => {
  const isUnread = status === "unread";

  return (
    <div
      className={cn(
        "group relative w-full rounded-2xl border transition-all backdrop-blur-sm",
        isUnread
          ? "border-sky-500/25 bg-white/85 shadow-sm dark:border-sky-400/25 dark:bg-zinc-800/75"
          : "border-slate-900/10 bg-slate-50/75 dark:border-white/10 dark:bg-zinc-800/35",
        className,
      )}
    >
      <div className="px-4 py-3.5">
        <div className="flex items-start justify-between gap-3">
          {icon && (
            <div
              className={cn(
                "flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-xl border",
                isUnread
                  ? "border-sky-500/30 bg-sky-500/12 text-sky-600 dark:border-sky-400/25 dark:bg-sky-500/15 dark:text-sky-300"
                  : "border-slate-900/10 bg-slate-200/70 text-slate-500 dark:border-white/10 dark:bg-white/5 dark:text-zinc-400",
              )}
            >
              {icon}
            </div>
          )}

          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex items-center gap-2">
              <h3
                className={cn(
                  "text-[15px] leading-tight font-semibold",
                  isUnread
                    ? "text-slate-900 dark:text-white"
                    : "text-slate-500 dark:text-zinc-400",
                )}
              >
                {title}
              </h3>
              {isUnread && (
                <div className="h-1.5 w-1.5 shrink-0 rounded-full bg-sky-500" />
              )}
            </div>

            <p
              className={cn(
                "mb-0 text-[13px] leading-relaxed",
                isUnread
                  ? "text-slate-600 dark:text-zinc-300"
                  : "text-slate-500 dark:text-zinc-500",
              )}
            >
              {body}
            </p>
          </div>

          {isUnread && onMarkAsRead && (
            <button
              type="button"
              onClick={() => onMarkAsRead(id)}
              className={cn(
                "rounded-lg p-1.5 transition-colors",
                "text-slate-400 hover:bg-slate-200/80 hover:text-slate-700",
                "dark:text-zinc-400 dark:hover:bg-zinc-700 dark:hover:text-zinc-200",
              )}
              aria-label="Mark as read"
            >
              <Check className="h-4 w-4" />
            </button>
          )}
        </div>

        {(actions.length > 0 || createdAt) && (
          <div className="mt-3 flex flex-wrap items-end justify-between gap-2">
            {actions.length > 0 ? (
              <div
                className={cn(
                  "flex flex-wrap items-center gap-2",
                  !isUnread && "opacity-70",
                )}
              >
                {actions.map((action) => {
                  const isLoading = loadingActionId === action.id;
                  const isExecuted = action.executed || false;
                  const showLoading = isLoading && action.type !== "modal";

                  return (
                    <button
                      key={action.id}
                      type="button"
                      disabled={isLoading || isExecuted}
                      onClick={() => onAction?.(id, action.id, action.type)}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition-colors",
                        action.style === "primary"
                          ? "bg-sky-500/15 text-sky-700 hover:bg-sky-500/25 dark:text-sky-300 dark:hover:bg-sky-500/25"
                          : action.style === "danger"
                            ? "bg-rose-500/15 text-rose-700 hover:bg-rose-500/25 dark:text-rose-300 dark:hover:bg-rose-500/25"
                            : "bg-slate-200/75 text-slate-700 hover:bg-slate-300/80 dark:bg-zinc-700/70 dark:text-zinc-300 dark:hover:bg-zinc-700",
                        showLoading && "opacity-60",
                        isExecuted && "cursor-not-allowed opacity-60",
                      )}
                    >
                      {showLoading ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <>
                          <span>{action.label}</span>
                          {isExecuted ? (
                            <Check className="h-3 w-3" />
                          ) : (
                            getActionIcon(action.type)
                          )}
                        </>
                      )}
                    </button>
                  );
                })}
              </div>
            ) : (
              <span />
            )}

            {createdAt && (
              <span className="inline-block text-[11px] text-slate-500 dark:text-zinc-500">
                {formatDate(createdAt)}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
