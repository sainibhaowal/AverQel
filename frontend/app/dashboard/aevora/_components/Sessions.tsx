"use client";

import { Pin, PinOff, Plus, Search, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import type { AevoraSession } from "../_lib/api";

interface AevoraSessionsSidebarProps {
  sessions: AevoraSession[];
  activeSessionId: string | null;
  onSelectSession: (session: AevoraSession) => void;
  onNewSession: () => void;
  onTogglePin: (session: AevoraSession) => void;
  onDeleteSession: (sessionId: string) => void;
}

export default function AevoraSessionsSidebar({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  onTogglePin,
  onDeleteSession,
}: AevoraSessionsSidebarProps) {
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter(
      (s) =>
        s.title.toLowerCase().includes(q) || s.session_id.toLowerCase().includes(q),
    );
  }, [search, sessions]);

  const pinned = filtered.filter((s) => s.pinned);
  const recent = filtered.filter((s) => !s.pinned);

  const renderSessionRow = (session: AevoraSession) => {
    const active = session.session_id === activeSessionId;
    return (
      <div
        key={session.session_id}
        className={`group flex items-center justify-between gap-1.5 rounded-xl px-2.5 py-2 text-xs transition ${
          active
          ? "bg-primary/15 text-foreground ring-1 ring-primary/25"
            : "text-foreground/85 hover:bg-surface-1"
        }`}
      >
        <button
          type="button"
          onClick={() => onSelectSession(session)}
          className="min-w-0 flex-1 text-left"
        >
          <p className="truncate font-medium">{session.title}</p>
          <p className="text-muted-foreground truncate font-mono text-[9px]">
            {session.session_id.slice(0, 8)} · {session.messages.length} msgs
          </p>
        </button>
        <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition group-hover:opacity-100">
          <button
            type="button"
            onClick={() => onTogglePin(session)}
            title={session.pinned ? "Unpin session" : "Pin session"}
            className="text-muted-foreground hover:text-foreground rounded p-1"
          >
            {session.pinned ? <PinOff size={12} /> : <Pin size={12} />}
          </button>
          <button
            type="button"
            onClick={() => onDeleteSession(session.session_id)}
            title="Delete session"
            className="text-muted-foreground rounded p-1 hover:text-rose-500"
          >
            <Trash2 size={12} />
          </button>
        </div>
      </div>
    );
  };

  return (
    <aside className="border-glass-border bg-surface-1 flex h-full w-64 shrink-0 flex-col overflow-hidden rounded-2xl border shadow-sm">
      <div className="border-border/70 space-y-2.5 border-b p-3">
        <button
          type="button"
          onClick={onNewSession}
          className="border-glass-border bg-background/80 text-foreground hover:border-emerald-500/45 flex w-full items-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold transition"
        >
          <Plus size={14} className="text-emerald-500" />
          New session
        </button>
        <div className="border-glass-border bg-background/60 focus-within:border-primary/70 flex items-center gap-2 rounded-xl border px-2.5 py-1.5 transition-colors">
          <Search size={13} className="text-muted-foreground shrink-0" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search sessions…"
            className="search-shell-input text-foreground w-full bg-transparent text-xs outline-none"
          />
        </div>
      </div>

      <div className="custom-scrollbar flex-1 space-y-4 overflow-y-auto p-2.5">
        {pinned.length > 0 ? (
          <div className="space-y-1">
            <p className="text-muted-foreground px-2 font-mono text-[10px] font-bold tracking-wider uppercase">
              Pinned
            </p>
            {pinned.map(renderSessionRow)}
          </div>
        ) : null}

        <div className="space-y-1">
          <p className="text-muted-foreground px-2 font-mono text-[10px] font-bold tracking-wider uppercase">
            Sessions
          </p>
          {recent.length === 0 && pinned.length === 0 ? (
            <p className="text-muted-foreground px-2 py-4 text-[11px]">
              No sessions yet. Start talking or click New session.
            </p>
          ) : (
            recent.map(renderSessionRow)
          )}
        </div>
      </div>
    </aside>
  );
}
