"use client";

import React, { useContext, useState } from "react";
import { z } from "zod/v4";
import { defineComponent } from "@openuidev/react-lang";
import { Bell, Bookmark, Calendar, CheckSquare, Clock, Mail, Plus } from "lucide-react";
import { BriefingActionsContext, TONE_BADGE_MAP } from "./shared";

function formatSafeDate(value: string | null | undefined, dateOnly = false): string | null {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return dateOnly ? parsed.toLocaleDateString() : parsed.toLocaleString();
}

export const TodoListBlockComponent = defineComponent({
  name: "TodoListBlock",
  description: "List of workspace todo items with priority and optional due date.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        title: z.string(),
        priority: z.string().optional(),
        status: z.string().optional(),
        due_at: z.string().nullable().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">No open tasks right now.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((item, idx) => {
          const priority = (item.priority || "medium").toLowerCase();
          const badgeTone =
            priority === "urgent" || priority === "high"
              ? TONE_BADGE_MAP.danger
              : priority === "low"
                ? TONE_BADGE_MAP.neutral
                : TONE_BADGE_MAP.warning;
          return (
            <li
              key={item.id || `${item.title}-${idx}`}
              className="border-border/80 bg-surface-1/55 flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
            >
              <div className="flex min-w-0 items-center gap-2">
                <CheckSquare size={13} className="shrink-0 text-[#0f766e]" />
                <div className="min-w-0">
                  <div className="text-foreground truncate font-medium">{item.title}</div>
                  {item.due_at ? (
                    <div className="text-muted-foreground text-[10px]">
                      Due {formatSafeDate(item.due_at, true)}
                    </div>
                  ) : null}
                </div>
              </div>
              <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${badgeTone}`}>
                {priority}
              </span>
            </li>
          );
        })}
      </ul>
    );
  },
});

function EmailListRenderer({
  items,
}: {
  items: Array<{
    id?: string;
    subject: string;
    from?: string;
    snippet?: string;
  }>;
}) {
  const { onEmailToTodo } = useContext(BriefingActionsContext);
  const [addedIds, setAddedIds] = useState<Record<string, boolean>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  if (!items.length) {
    return (
      <p className="text-muted-foreground text-xs">
        No recent emails returned from connected mail server.
      </p>
    );
  }

  return (
    <ul className="space-y-2">
      {items.map((email, idx) => {
        const key = email.id || `email-${idx}`;
        const isAdded = Boolean(addedIds[key]);
        const isBusy = busyId === key;
        return (
          <li
            key={key}
            className="border-border/80 bg-surface-1/55 flex items-start justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <div className="flex min-w-0 items-start gap-2">
              <Mail size={13} className="mt-0.5 shrink-0 text-[#0f766e]" />
              <div className="min-w-0">
                <div className="text-foreground truncate font-medium">{email.subject}</div>
                {email.from ? (
                  <div className="text-muted-foreground truncate text-[10px]">{email.from}</div>
                ) : null}
                {email.snippet ? (
                  <div className="text-foreground/65 mt-0.5 line-clamp-1 text-[10px]">
                    {email.snippet}
                  </div>
                ) : null}
              </div>
            </div>
            {onEmailToTodo ? (
              <button
                type="button"
                disabled={isBusy || isAdded}
                onClick={async () => {
                  setBusyId(key);
                  try {
                    await onEmailToTodo({
                      id: key,
                      subject: email.subject,
                      from: email.from,
                      snippet: email.snippet,
                    });
                    setAddedIds((prev) => ({ ...prev, [key]: true }));
                  } finally {
                    setBusyId(null);
                  }
                }}
                className={`inline-flex shrink-0 items-center gap-1 rounded-md border px-2 py-1 text-[10px] font-medium transition ${
                  isAdded
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700"
                    : "border-border bg-surface-0/85 text-foreground/80 hover:border-[#0f766e]/40 hover:text-[#0f766e]"
                }`}
              >
                <Plus size={10} />
                {isAdded ? "Added" : isBusy ? "Adding…" : "Todo"}
              </button>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export const EmailListBlockComponent = defineComponent({
  name: "EmailListBlock",
  description: "List of live inbox emails with an interactive + Todo action button.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        subject: z.string(),
        from: z.string().optional(),
        snippet: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => <EmailListRenderer items={props.items} />,
});

export const CalendarListBlockComponent = defineComponent({
  name: "CalendarListBlock",
  description: "Upcoming calendar events list.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        summary: z.string(),
        start: z.string().nullable().optional(),
        end: z.string().nullable().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return (
        <p className="text-muted-foreground text-xs">
          No upcoming events returned. Connect Google or Outlook Calendar in MCP Servers.
        </p>
      );
    }
    return (
      <ul className="space-y-2">
        {props.items.map((ev, idx) => (
          <li
            key={ev.id || `${ev.summary}-${idx}`}
            className="border-border/80 bg-surface-1/55 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <Calendar size={13} className="mt-0.5 shrink-0 text-[#0f766e]" />
            <div className="min-w-0">
              <div className="text-foreground font-medium">{ev.summary}</div>
              {ev.start ? (
                <div className="text-muted-foreground text-[10px]">
                  {ev.start} {ev.end ? `→ ${ev.end}` : ""}
                </div>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    );
  },
});

export const NotificationListBlockComponent = defineComponent({
  name: "NotificationListBlock",
  description: "List of unread workspace notifications.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        title: z.string(),
        message: z.string().optional(),
        count: z.number().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">All caught up on notifications.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((n, idx) => (
          <li
            key={n.id || `${n.title}-${idx}`}
            className="border-border/80 bg-surface-1/55 rounded-lg border px-3 py-2 text-xs"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-foreground flex items-center gap-1.5 font-medium">
                <Bell size={12} className="text-[#0f766e]" />
                {n.title}
              </span>
              {n.count && n.count > 1 ? (
                <span className="border-border bg-surface-0/85 text-muted-foreground rounded-full border px-2 py-0.5 text-[10px]">
                  ×{n.count}
                </span>
              ) : null}
            </div>
            {n.message ? (
              <div className="text-muted-foreground mt-0.5 text-[11px]">{n.message}</div>
            ) : null}
          </li>
        ))}
      </ul>
    );
  },
});

export const ScheduleListBlockComponent = defineComponent({
  name: "ScheduleListBlock",
  description: "List of active scheduled automations.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        name: z.string(),
        next_run_at: z.string().nullable().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">No active schedules configured.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((s, idx) => (
          <li
            key={s.id || `${s.name}-${idx}`}
            className="border-border/80 bg-surface-1/55 flex items-center gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <Clock size={13} className="shrink-0 text-[#0f766e]" />
            <div className="min-w-0">
              <div className="text-foreground font-medium">{s.name}</div>
              {s.next_run_at ? (
                <div className="text-muted-foreground text-[10px]">
                  Next run: {formatSafeDate(s.next_run_at)}
                </div>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    );
  },
});

export const PinListBlockComponent = defineComponent({
  name: "PinListBlock",
  description: "List of recent pinned findings and bookmarks.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        title: z.string(),
        excerpt: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">No pinned items yet.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((p, idx) => (
          <li
            key={p.id || `${p.title}-${idx}`}
            className="border-border/80 bg-surface-1/55 rounded-lg border px-3 py-2 text-xs"
          >
            <div className="text-foreground flex items-center gap-1.5 font-medium">
              <Bookmark size={12} className="shrink-0 text-[#0f766e]" />
              <span className="truncate">{p.title}</span>
            </div>
            {p.excerpt ? (
              <div className="text-muted-foreground mt-0.5 line-clamp-2 text-[11px]">
                {p.excerpt}
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    );
  },
});
