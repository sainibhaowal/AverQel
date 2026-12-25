"use client";

import {
  ArrowRight,
  BrainCircuit,
  CheckSquare,
  Inbox,
  Mic2,
  Pin,
  Sun,
  UsersRound,
  Zap,
} from "lucide-react";
import Link from "next/link";
import type { ComponentType, ReactNode } from "react";

import AverQelLoading from "@/components/ui/AverQelLoading";
import type {
  DailyBriefingResponse,
  WorkspaceMemoryItem,
  WorkspaceMemoryPreferences,
  WorkspacePersonaItem,
  WorkspacePinItem,
  WorkspaceTodoListResponse,
} from "@/lib/api/workspace-api";

import type {
  WorkspaceCalendarResponse,
  WorkspaceInboxResponse,
} from "../_lib/dashboard-api";
import { describeNativeVoiceReadiness } from "../_lib/dashboard-helpers";
import type { DashboardCapabilities } from "../_lib/dashboard-types";
import type { DashboardResource } from "../_lib/use-dashboard-resource";
import { ResourceError } from "./DashboardShared";

interface WorkspaceSuiteProps {
  todos: DashboardResource<WorkspaceTodoListResponse>;
  briefing: DashboardResource<DailyBriefingResponse>;
  memories: DashboardResource<{
    items: WorkspaceMemoryItem[];
    preferences: WorkspaceMemoryPreferences;
  }>;
  inbox: DashboardResource<WorkspaceInboxResponse>;
  calendar: DashboardResource<WorkspaceCalendarResponse>;
  personas: DashboardResource<{
    items: WorkspacePersonaItem[];
    active_persona: WorkspacePersonaItem | null;
  }>;
  pins: DashboardResource<{ items: WorkspacePinItem[] }>;
  capabilities: DashboardResource<DashboardCapabilities>;
}

interface WorkspaceCardError {
  message: string;
  retryLabel: string;
  onRetry: () => void;
}

function WorkspaceCard({
  id,
  title,
  description,
  href,
  icon: Icon,
  accent,
  badge,
  status,
  loading,
  loadingLabel,
  errors = [],
  extra,
}: {
  id: string;
  title: string;
  description: string;
  href: string;
  icon: ComponentType<{ size?: number; className?: string }>;
  accent: string;
  badge?: ReactNode;
  status: ReactNode;
  loading?: boolean;
  loadingLabel?: string;
  errors?: WorkspaceCardError[];
  extra?: ReactNode;
}) {
  return (
    <div
      data-testid={`workspace-card-${id}`}
      className="theme-panel flex h-full min-w-0 flex-col rounded-2xl p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <span
          className={`flex h-10 w-10 items-center justify-center rounded-xl border ${accent}`}
        >
          <Icon size={18} />
        </span>
        {badge ? (
          <span className="theme-chip shrink-0 rounded-lg px-2 py-1 text-[10px] font-bold">
            {badge}
          </span>
        ) : null}
      </div>

      <Link href={href} prefetch={false} className="group mt-3 flex flex-1 flex-col">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-foreground group-hover:text-primary text-sm font-bold transition-colors">
            {title}
          </h3>
          <ArrowRight
            size={14}
            className="text-muted-foreground/40 group-hover:text-primary shrink-0 transition group-hover:translate-x-0.5"
          />
        </div>
        <p className="text-muted-foreground mt-1 text-[11px] leading-5">{description}</p>
        <div className="text-primary mt-auto pt-3 text-[11px] leading-5 font-semibold">
          {loading ? (
            <AverQelLoading size="inline" label={loadingLabel ?? `Loading ${title}`} />
          ) : (
            status
          )}
        </div>
      </Link>

      {errors.length > 0 ? (
        <div className="mt-3 space-y-2">
          {errors.map((error) => (
            <ResourceError
              key={error.retryLabel}
              compact
              message={error.message}
              onRetry={error.onRetry}
              retryLabel={error.retryLabel}
            />
          ))}
        </div>
      ) : null}

      {extra ? <div className="mt-3">{extra}</div> : null}
    </div>
  );
}

export function WorkspaceSuite({
  todos,
  briefing,
  memories,
  inbox,
  calendar,
  personas,
  pins,
  capabilities,
}: WorkspaceSuiteProps) {
  const todoOpen =
    (todos.data?.counts.pending ?? 0) + (todos.data?.counts.in_progress ?? 0);
  const inboxError = inbox.error ?? inbox.data?.error ?? null;
  const calendarError = calendar.error ?? calendar.data?.error ?? null;
  const inboxLoading = inbox.loading && !inbox.data;
  const calendarLoading = calendar.loading && !calendar.data;
  const capabilitiesLoading = capabilities.loading && !capabilities.data;

  const inboxCalendarStatus =
    inboxLoading || calendarLoading ? null : (
      <div className="space-y-1">
        <p>
          {inbox.data && !inboxError
            ? inbox.data.connected
              ? `Mail · ${inbox.data.messages.length} message${inbox.data.messages.length === 1 ? "" : "s"}`
              : "Mail not connected"
            : "Mail status unavailable"}
          {" · "}
          {calendar.data && !calendarError
            ? calendar.data.connected
              ? `Calendar · ${calendar.data.events.length} event${calendar.data.events.length === 1 ? "" : "s"}`
              : "Calendar not connected"
            : "Calendar status unavailable"}
        </p>
        {inbox.data?.connected === false ||
        calendar.data?.connected === false ? (
          <p className="text-muted-foreground text-[10px] leading-4 font-normal">
            Connect Gmail, Outlook, or Google Calendar in MCP Servers to enable live mail and agenda
            triage.
          </p>
        ) : null}
      </div>
    );

  const inboxCalendarErrors: WorkspaceCardError[] = [];
  if (inboxError) {
    inboxCalendarErrors.push({
      message: "Mail could not be loaded.",
      retryLabel: "Retry inbox",
      onRetry: inbox.reload,
    });
  }
  if (calendarError) {
    inboxCalendarErrors.push({
      message: "Calendar could not be loaded.",
      retryLabel: "Retry calendar",
      onRetry: calendar.reload,
    });
  }

  return (
    <section aria-label="Workspace suite" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3 px-1">
        <div>
          <p className="text-primary text-[10px] font-black tracking-[0.2em] uppercase">
            Workspace suite
          </p>
          <h2 className="text-foreground mt-1 text-xl font-bold tracking-tight">
            Productivity tools &amp; assistants
          </h2>
          <p className="text-muted-foreground mt-1 text-sm">
            Jump directly into tasks, memory, mail, personas, pins, Spotlight, and Aevora.
          </p>
        </div>
        <Link
          href="/dashboard/briefing"
          prefetch={false}
          className="text-primary inline-flex items-center gap-1.5 text-sm font-semibold hover:underline"
        >
          Open Daily Briefing <ArrowRight size={14} />
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
        <WorkspaceCard
          id="todos"
          title="Todos"
          description="Persistent tasks synced across DeepSpace, Aevora, Inbox, and Briefing."
          href="/dashboard/todos"
          icon={CheckSquare}
          accent="border-amber-500/20 bg-amber-500/10 text-amber-800 dark:text-amber-300"
          badge="Tasks"
          loading={todos.loading && !todos.data}
          loadingLabel="Loading todos"
          status={
            todos.data
              ? `${todoOpen} open · ${todos.data.counts.completed} completed · ${todos.data.counts.total} total`
              : "Todos unavailable"
          }
          errors={
            todos.error
              ? [
                  {
                    message: "Todos could not be loaded.",
                    retryLabel: "Retry todos",
                    onRetry: todos.reload,
                  },
                ]
              : []
          }
        />

        <WorkspaceCard
          id="briefing"
          title="Daily Briefing"
          description="Today’s tasks, unread alerts, schedules, pins, personas, and connected sources."
          href="/dashboard/briefing"
          icon={Sun}
          accent="border-sky-500/20 bg-sky-500/10 text-sky-800 dark:text-sky-300"
          badge="Today"
          loading={briefing.loading && !briefing.data}
          loadingLabel="Loading Daily Briefing"
          status={
            briefing.data
              ? `${briefing.data.stats.open_todos} open tasks · ${briefing.data.stats.unread_notifications} unread alerts`
              : "Briefing summary unavailable"
          }
          errors={
            briefing.error
              ? [
                  {
                    message: "Daily Briefing summary could not be loaded.",
                    retryLabel: "Retry Daily Briefing summary",
                    onRetry: briefing.reload,
                  },
                ]
              : []
          }
        />

        <WorkspaceCard
          id="memory"
          title="Memory"
          description="Inspect, edit, and control facts remembered by DeepSpace and Aevora."
          href="/dashboard/memory"
          icon={BrainCircuit}
          accent="border-violet-500/20 bg-violet-500/10 text-violet-800 dark:text-violet-300"
          badge="Memory"
          loading={memories.loading && !memories.data}
          loadingLabel="Loading memory"
          status={
            memories.data
              ? `${memories.data.items.length} memories · retrieval ${memories.data.preferences.memory_retrieval_enabled ? "on" : "off"}`
              : "Memory status unavailable"
          }
          errors={
            memories.error
              ? [
                  {
                    message: "Memory could not be loaded.",
                    retryLabel: "Retry memory",
                    onRetry: memories.reload,
                  },
                ]
              : []
          }
        />

        <WorkspaceCard
          id="inbox-calendar"
          title="Inbox & Calendar"
          description="Triage connected mail, review your agenda, and turn emails into todos."
          href="/dashboard/inbox"
          icon={Inbox}
          accent="border-emerald-500/20 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
          badge="Mail"
          loading={inboxLoading || calendarLoading}
          loadingLabel="Loading inbox and calendar"
          status={inboxCalendarStatus}
          errors={inboxCalendarErrors}
          extra={
            <Link
              href="/dashboard/mcp"
              prefetch={false}
              className="text-muted-foreground hover:text-primary inline-flex items-center gap-1 text-[11px] font-semibold hover:underline"
            >
              Manage MCP sources <ArrowRight size={12} />
            </Link>
          }
        />

        <WorkspaceCard
          id="personas"
          title="Personas & Playbooks"
          description="Switch assistant personas or save repeatable multi-step playbooks."
          href="/dashboard/personas"
          icon={UsersRound}
          accent="border-fuchsia-500/20 bg-fuchsia-500/10 text-fuchsia-800 dark:text-fuchsia-300"
          badge="Assistants"
          loading={personas.loading && !personas.data}
          loadingLabel="Loading personas"
          status={
            personas.data
              ? personas.data.active_persona
                ? `Active: ${personas.data.active_persona.name} · ${personas.data.items.length} saved`
                : `${personas.data.items.length} saved · no active persona`
              : "Personas unavailable"
          }
          errors={
            personas.error
              ? [
                  {
                    message: "Personas and playbooks could not be loaded.",
                    retryLabel: "Retry personas",
                    onRetry: personas.reload,
                  },
                ]
              : []
          }
        />

        <WorkspaceCard
          id="pins"
          title="Pins"
          description="Important answers, findings, and snippets saved across workspace surfaces."
          href="/dashboard/pins"
          icon={Pin}
          accent="border-rose-500/20 bg-rose-500/10 text-rose-800 dark:text-rose-300"
          badge="Bookmarks"
          loading={pins.loading && !pins.data}
          loadingLabel="Loading pins"
          status={
            pins.data
              ? `${pins.data.items.length} pinned item${pins.data.items.length === 1 ? "" : "s"}`
              : "Pins unavailable"
          }
          errors={
            pins.error
              ? [
                  {
                    message: "Pinned items could not be loaded.",
                    retryLabel: "Retry pins",
                    onRetry: pins.reload,
                  },
                ]
              : []
          }
        />

        <WorkspaceCard
          id="quick-spotlight"
          title="Quick Spotlight"
          description="Open the compact launcher for DeepSpace, Grounded Query, or quick todo capture."
          href="/dashboard/quick-ask"
          icon={Zap}
          accent="border-cyan-500/20 bg-cyan-500/10 text-cyan-800 dark:text-cyan-300"
          badge="Hotkey"
          status="Ctrl+Shift+Space on web and desktop"
        />

        <WorkspaceCard
          id="aevora"
          title="Aevora"
          description="Open the native voice assistant workspace. Microphone access stays off until you start it there."
          href="/dashboard/aevora"
          icon={Mic2}
          accent="border-indigo-500/20 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300"
          badge={
            capabilitiesError(capabilities)
              ? "Unavailable"
              : capabilities.data
                ? capabilities.data.voice_enabled
                  ? "Ready"
                  : "Not configured"
                : "Checking"
          }
          loading={capabilitiesLoading}
          loadingLabel="Loading Aevora voice status"
          status={
            capabilities.data
              ? describeNativeVoiceReadiness(capabilities.data)
              : "Aevora voice status unavailable"
          }
          errors={
            capabilities.error
              ? [
                  {
                    message: "Aevora voice capability status could not be loaded.",
                    retryLabel: "Retry Aevora status",
                    onRetry: capabilities.reload,
                  },
                ]
              : []
          }
        />
      </div>
    </section>
  );
}

function capabilitiesError(resource: DashboardResource<DashboardCapabilities>): boolean {
  return Boolean(resource.error);
}
