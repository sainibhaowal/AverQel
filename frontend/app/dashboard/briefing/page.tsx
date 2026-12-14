"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, CheckSquare, Bell, Clock, Bookmark, Sparkles, Mail, Calendar } from "lucide-react";
import { workspaceApi, type DailyBriefingResponse } from "@/lib/workspace-api";

export default function DailyBriefingPage() {
  const [briefing, setBriefing] = useState<DailyBriefingResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadBriefing = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      setBriefing(await workspaceApi.getBriefing());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load daily briefing");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => {
      void loadBriefing();
    });
  }, [loadBriefing]);

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-foreground">Proactive Daily Briefing</h1>
          <p className="text-sm text-muted-foreground">
            Your daily overview across tasks, notifications, scheduled automations, pins, and connected accounts.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadBriefing()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-3.5 py-2 text-xs font-medium hover:bg-muted"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          Refresh Briefing
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading && !briefing ? (
        <div className="py-12 text-center text-sm text-muted-foreground">Preparing your briefing...</div>
      ) : briefing ? (
        <>
          <div className="rounded-xl border border-primary/25 bg-primary/5 p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-primary">
              <Sparkles size={16} />
              <span>{briefing.greeting}</span>
            </div>
            <p className="mt-2 text-sm text-foreground">{briefing.summary}</p>
            {briefing.active_persona && (
              <p className="mt-2 text-xs text-muted-foreground">
                Active Persona: <strong className="text-foreground">{briefing.active_persona.name}</strong>
              </p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: "Open Tasks", value: briefing.stats.open_todos },
              { label: "Overdue", value: briefing.stats.overdue_todos },
              { label: "Due 24h", value: briefing.stats.due_today_todos },
              { label: "Unread Alerts", value: briefing.stats.unread_notifications },
              { label: "Schedules", value: briefing.stats.active_schedules },
              { label: "Pinned Items", value: briefing.stats.pinned_items },
            ].map((kpi) => (
              <div key={kpi.label} className="rounded-xl border border-border bg-card/60 p-3.5">
                <div className="text-xs text-muted-foreground">{kpi.label}</div>
                <div className="mt-1 text-2xl font-semibold text-foreground">{kpi.value}</div>
              </div>
            ))}
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <CheckSquare size={15} /> Priority & Upcoming Todos
                </h2>
                <Link href="/dashboard/todos" className="text-xs text-primary hover:underline">
                  Open Todos
                </Link>
              </div>
              {briefing.top_todos.length === 0 ? (
                <p className="text-xs text-muted-foreground">No open tasks right now.</p>
              ) : (
                <ul className="space-y-2">
                  {briefing.top_todos.map((t) => (
                    <li key={t.id} className="rounded-lg border border-border/70 bg-background/60 p-2.5 text-xs">
                      <div className="font-medium text-foreground">{t.title}</div>
                      <div className="mt-0.5 text-[11px] text-muted-foreground">
                        {t.priority} {t.due_at ? `· Due ${new Date(t.due_at).toLocaleString()}` : ""}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Bell size={15} /> Unread Notifications
                </h2>
                <Link href="/dashboard/notifications" className="text-xs text-primary hover:underline">
                  View All
                </Link>
              </div>
              {briefing.unread_notifications.length === 0 ? (
                <p className="text-xs text-muted-foreground">All caught up on notifications.</p>
              ) : (
                <ul className="space-y-2">
                  {briefing.unread_notifications.map((n) => (
                    <li key={n.id} className="rounded-lg border border-border/70 bg-background/60 p-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-foreground">{n.title}</span>
                        {n.count && n.count > 1 && (
                          <span className="rounded-full border border-border px-2 py-0.5 text-[10px] text-muted-foreground">
                            ×{n.count}
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-[11px] text-muted-foreground">{n.message}</div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Clock size={15} /> Active Scheduled Automations
              </h2>
              {briefing.active_schedules.length === 0 ? (
                <p className="text-xs text-muted-foreground">No active schedules configured.</p>
              ) : (
                <ul className="space-y-2">
                  {briefing.active_schedules.map((s) => (
                    <li key={s.id} className="rounded-lg border border-border/70 bg-background/60 p-2.5 text-xs">
                      <div className="font-medium text-foreground">{s.name}</div>
                      {s.next_run_at && (
                        <div className="text-[11px] text-muted-foreground">
                          Next run: {new Date(s.next_run_at).toLocaleString()}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Bookmark size={15} /> Recent Pinned Findings
                </h2>
                <Link href="/dashboard/pins" className="text-xs text-primary hover:underline">
                  All Pins
                </Link>
              </div>
              {briefing.recent_pins.length === 0 ? (
                <p className="text-xs text-muted-foreground">No pinned items yet.</p>
              ) : (
                <ul className="space-y-2">
                  {briefing.recent_pins.map((p) => (
                    <li key={p.id} className="rounded-lg border border-border/70 bg-background/60 p-2.5 text-xs">
                      <div className="font-medium text-foreground">{p.title}</div>
                      <div className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">
                        {p.excerpt}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Mail size={15} /> Live Inbox Highlights
                </h2>
                <Link href="/dashboard/inbox" className="text-xs text-primary hover:underline">
                  Open Inbox
                </Link>
              </div>
              {!briefing.recent_emails || briefing.recent_emails.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  {briefing.connected_sources.length > 0
                    ? "No recent emails returned from connected mail server."
                    : "Connect Gmail or Outlook in MCP Servers to see live inbox highlights."}
                </p>
              ) : (
                <ul className="space-y-2">
                  {briefing.recent_emails.map((email) => (
                    <li
                      key={email.id}
                      className="flex items-start justify-between gap-2 rounded-lg border border-border/70 bg-background/60 p-2.5 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-medium text-foreground">{email.subject}</div>
                        {email.from && (
                          <div className="truncate text-[11px] text-muted-foreground">{email.from}</div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          void workspaceApi
                            .emailToTodo({
                              subject: email.subject,
                              sender: email.from,
                              snippet: email.snippet,
                              message_id: email.id,
                            })
                            .then(() => loadBriefing())
                        }
                        className="shrink-0 rounded-md border border-border px-2 py-1 text-[10px] hover:bg-muted"
                      >
                        + Todo
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Calendar size={15} /> Upcoming Calendar Events
                </h2>
                <Link href="/dashboard/inbox" className="text-xs text-primary hover:underline">
                  Open Calendar
                </Link>
              </div>
              {!briefing.upcoming_events || briefing.upcoming_events.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No upcoming events returned. Connect Google Calendar or Outlook Calendar in MCP Servers for agenda triage.
                </p>
              ) : (
                <ul className="space-y-2">
                  {briefing.upcoming_events.map((ev) => (
                    <li
                      key={ev.id}
                      className="rounded-lg border border-border/70 bg-background/60 p-2.5 text-xs"
                    >
                      <div className="font-medium text-foreground">{ev.summary}</div>
                      {ev.start && (
                        <div className="mt-0.5 text-[11px] text-muted-foreground">
                          {ev.start} {ev.end ? `→ ${ev.end}` : ""}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="flex items-center justify-between rounded-xl border border-border bg-card/60 p-4 text-xs">
            <div className="flex items-center gap-2 text-muted-foreground">
              <Mail size={15} />
              <span>
                Connected Mail/Calendar:{" "}
                {briefing.connected_sources.length > 0
                  ? briefing.connected_sources.join(", ")
                  : "None connected yet"}
              </span>
            </div>
            <Link href="/dashboard/inbox" className="text-primary hover:underline">
              Open Mail & Calendar →
            </Link>
          </div>
        </>
      ) : null}
    </div>
  );
}
