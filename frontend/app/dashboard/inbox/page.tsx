"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Mail, Calendar, Send, CheckSquare, RefreshCw, Cable } from "lucide-react";
import { workspaceApi } from "@/lib/api/workspace-api";

export default function WorkspaceInboxCalendarPage() {
  const [tab, setTab] = useState<"mail" | "calendar">("mail");
  const [inbox, setInbox] = useState<{
    connected: boolean;
    servers: Array<{ id: string; name: string }>;
    messages: Array<Record<string, unknown>>;
    message?: string;
    error?: string;
  } | null>(null);
  const [calendar, setCalendar] = useState<{
    connected: boolean;
    servers: Array<{ id: string; name: string }>;
    events: Array<Record<string, unknown>>;
    message?: string;
    error?: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [to, setTo] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [draftStatus, setDraftStatus] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [inbRes, calRes] = await Promise.allSettled([
        workspaceApi.getInbox(),
        workspaceApi.getCalendar(),
      ]);
      if (inbRes.status === "fulfilled") {
        setInbox(inbRes.value);
      } else {
        setInbox({
          connected: false,
          servers: [],
          messages: [],
          error: inbRes.reason instanceof Error ? inbRes.reason.message : "Failed to load inbox.",
        });
      }
      if (calRes.status === "fulfilled") {
        setCalendar(calRes.value);
      } else {
        setCalendar({
          connected: false,
          servers: [],
          events: [],
          error:
            calRes.reason instanceof Error ? calRes.reason.message : "Failed to load calendar.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => {
      void loadAll();
    });
  }, [loadAll]);

  async function handleDraft(e: React.FormEvent) {
    e.preventDefault();
    setDraftStatus(null);
    const res = await workspaceApi.createEmailDraft({ to, subject, body });
    setDraftStatus(
      res.created ? "Draft saved to connected mail account." : res.message || res.error || "Unable to draft email.",
    );
  }

  async function convertToTodo(msg: Record<string, unknown>) {
    const subj = String(msg.subject || msg.title || "Email follow-up");
    const sender = typeof msg.from === "string" ? msg.from : undefined;
    const snippet = typeof msg.snippet === "string" ? msg.snippet : undefined;
    await workspaceApi.emailToTodo({ subject: subj, sender, snippet });
    setDraftStatus(`Added "${subj}" to Workspace Todos.`);
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-foreground">Unified Mail & Calendar</h1>
          <p className="text-sm text-muted-foreground">
            Triage messages, draft replies, view your agenda, and convert emails into persistent todos via connected MCP accounts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/dashboard/mcp"
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs hover:bg-muted"
          >
            <Cable size={14} /> Manage MCP Connections
          </Link>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs hover:bg-muted"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setTab("mail")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium ${
            tab === "mail"
              ? "bg-primary text-primary-foreground"
              : "border border-border bg-card text-muted-foreground"
          }`}
        >
          <Mail size={14} /> Inbox
        </button>
        <button
          type="button"
          onClick={() => setTab("calendar")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium ${
            tab === "calendar"
              ? "bg-primary text-primary-foreground"
              : "border border-border bg-card text-muted-foreground"
          }`}
        >
          <Calendar size={14} /> Calendar
        </button>
        {(tab === "mail" ? inbox?.servers : calendar?.servers)?.map((srv) => (
          <span
            key={srv.id}
            className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300"
          >
            Connected: {srv.name}
          </span>
        ))}
      </div>

      {draftStatus && (
        <div className="rounded-lg border border-primary/30 bg-primary/10 p-3 text-xs text-foreground">
          {draftStatus}
        </div>
      )}

      {tab === "mail" ? (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-3 lg:col-span-2">
            {inbox?.connected === false ? (
              <div className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                {inbox.message}
              </div>
            ) : (inbox?.messages || []).length === 0 ? (
              <div className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                {inbox?.message || "No messages loaded."}
              </div>
            ) : (
              (inbox?.messages || []).map((msg, idx) => (
                <div
                  key={String(msg.id || idx)}
                  className="flex items-start justify-between gap-3 rounded-xl border border-border bg-card/60 p-4"
                >
                  <div className="space-y-1">
                    <div className="text-sm font-medium text-foreground">
                      {String(msg.subject || msg.title || "Untitled message")}
                    </div>
                    {Boolean(msg.from) && (
                      <div className="text-xs text-muted-foreground">From: {String(msg.from)}</div>
                    )}
                    {Boolean(msg.snippet) && (
                      <div className="text-xs text-muted-foreground">{String(msg.snippet)}</div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => void convertToTodo(msg)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-xs hover:bg-muted"
                  >
                    <CheckSquare size={12} /> To Todo
                  </button>
                </div>
              ))
            )}
          </div>

          <form
            onSubmit={handleDraft}
            className="space-y-3 rounded-xl border border-border bg-card/60 p-4 h-fit"
          >
            <h2 className="text-sm font-semibold">Quick Email Draft</h2>
            <input
              type="email"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              placeholder="Recipient (to@example.com)"
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              required
            />
            <input
              type="text"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="Subject"
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              required
            />
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Write your reply or ask DeepSpace/Aevora to draft it..."
              rows={5}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
              required
            />
            <button
              type="submit"
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-xs font-medium text-primary-foreground"
            >
              <Send size={13} /> Save Draft
            </button>
          </form>
        </div>
      ) : (
        <div className="space-y-3">
          {calendar?.connected === false ? (
            <div className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              {calendar.message}
            </div>
          ) : (calendar?.events || []).length === 0 ? (
            <div className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              {calendar?.message || "No upcoming calendar events."}
            </div>
          ) : (
            (calendar?.events || []).map((ev, idx) => (
              <div
                key={String(ev.id || idx)}
                className="rounded-xl border border-border bg-card/60 p-4"
              >
                <div className="text-sm font-medium text-foreground">
                  {String(ev.summary || ev.title || "Calendar Event")}
                </div>
                {Boolean(ev.start) && (
                  <div className="mt-1 text-xs text-muted-foreground">
                    {String(ev.start)} {ev.end ? `→ ${String(ev.end)}` : ""}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
