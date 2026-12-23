"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Bell, Check, Code2, Copy, Eye } from "lucide-react";

import {
  type ActionStyle,
  type ActionType,
  type NotificationAction,
  NotificationCard,
  type NotificationStatus,
} from "@/components/ui/notification-card";

export interface ParsedNotificationItem {
  id: string;
  title: string;
  body: string;
  status: NotificationStatus;
  createdAt?: string;
  actions: NotificationAction[];
}

export interface ParsedNotificationPayload {
  title?: string;
  notifications: ParsedNotificationItem[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asStatus(value: unknown): NotificationStatus {
  return value === "read" || value === "archived" ? value : "unread";
}

function asActionType(value: unknown): ActionType {
  return value === "redirect" ||
    value === "api_call" ||
    value === "workflow" ||
    value === "modal"
    ? value
    : "api_call";
}

function asActionStyle(value: unknown): ActionStyle {
  return value === "primary" || value === "danger" ? value : "default";
}

function normalizeNotification(
  raw: unknown,
  index: number,
): ParsedNotificationItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;

  const title = asString(item.title);
  const body = asString(item.body) ?? asString(item.message);
  if (!title || !body) return null;

  const rawActions = Array.isArray(item.actions) ? item.actions : [];
  const actions: NotificationAction[] = rawActions
    .map((rawAction, actionIdx): NotificationAction | null => {
      if (!rawAction || typeof rawAction !== "object" || Array.isArray(rawAction)) {
        return null;
      }
      const act = rawAction as Record<string, unknown>;
      const label = asString(act.label);
      if (!label) return null;
      return {
        id: asString(act.id) ?? `action-${actionIdx}`,
        label,
        type: asActionType(act.type),
        style: asActionStyle(act.style),
        executed: typeof act.executed === "boolean" ? act.executed : undefined,
      };
    })
    .filter((act): act is NotificationAction => act !== null);

  return {
    id: asString(item.id) ?? `notification-${index}`,
    title,
    body,
    status: asStatus(item.status),
    createdAt: asString(item.createdAt ?? item.created_at),
    actions,
  };
}

export function parseNotificationPayload(
  source: string,
): ParsedNotificationPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const notifications = parsed
      .map((item, idx) => normalizeNotification(item, idx))
      .filter((item): item is ParsedNotificationItem => item !== null);
    return notifications.length > 0 ? { notifications } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    if (Array.isArray(record.notifications)) {
      const notifications = record.notifications
        .map((item, idx) => normalizeNotification(item, idx))
        .filter((item): item is ParsedNotificationItem => item !== null);
      if (notifications.length === 0) return null;
      return {
        title: asString(record.title),
        notifications,
      };
    }

    const single = normalizeNotification(record, 0);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        notifications: [single],
      };
    }
  }

  return null;
}

export interface SharedNotificationBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedNotificationBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedNotificationBlockProps) {
  const payload = useMemo(() => parseNotificationPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const [statusOverrides, setStatusOverrides] = useState<
    Record<string, NotificationStatus>
  >({});
  const [executedActions, setExecutedActions] = useState<Record<string, boolean>>({});
  const copyTimerRef = useRef<number | null>(null);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering notifications...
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
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-notification-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Bell className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Notifications"}</span>
          <span className="rounded-full border border-border/70 bg-surface-1/75 px-2 py-0.5 text-[10px] font-medium text-slate-600 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-400">
            {payload.notifications.length}{" "}
            {payload.notifications.length === 1 ? "item" : "items"}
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
            aria-label="Copy notifications JSON"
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
          {payload.notifications.map((notification) => {
            const effectiveStatus =
              statusOverrides[notification.id] ?? notification.status;
            const actionsWithState = notification.actions.map((action) => ({
              ...action,
              executed:
                executedActions[`${notification.id}:${action.id}`] ??
                action.executed,
            }));

            return (
              <NotificationCard
                key={notification.id}
                id={notification.id}
                title={notification.title}
                body={notification.body}
                status={effectiveStatus}
                createdAt={notification.createdAt}
                actions={actionsWithState}
                onMarkAsRead={(id) =>
                  setStatusOverrides((prev) => ({ ...prev, [id]: "read" }))
                }
                onAction={(notifId, actionId) => {
                  setExecutedActions((prev) => ({
                    ...prev,
                    [`${notifId}:${actionId}`]: true,
                  }));
                }}
              />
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
