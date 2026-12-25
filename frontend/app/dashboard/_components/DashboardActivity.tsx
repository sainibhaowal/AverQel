"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Cable,
  Database,
  FileClock,
  FileSearch,
  History,
  Layers3,
  ListTodo,
  RefreshCcw,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Upload,
  Zap,
} from "lucide-react";
import Link from "next/link";
import type { ComponentType, ReactNode } from "react";
import { useState } from "react";

import DeepSpaceMark from "@/components/brand/DeepSpaceMark";
import QelConnectMark from "@/components/brand/QelConnectMark";
import { QEL_CONNECT_NAME } from "@/lib/brand";

import type { DashboardActivityItem, DashboardOverview } from "../_lib/dashboard-types";
import type { DashboardResource } from "../_lib/use-dashboard-resource";
import {
  CARD_ENTER,
  EmptyState,
  formatBytes,
  formatRelativeDate,
  formatStatusLabel,
  ResourceError,
  SectionHeader,
  toneClass,
} from "./DashboardShared";

const DASHBOARD_DEEPSPACE_LOGO_SOURCE = "/DeepSpace Logo/DeepSpace_Logo_Only_NoBlack_Exact.svg";

function DashboardDeepSpaceMark({ size = 24 }: { size?: number }) {
  return <DeepSpaceMark size={size} visualScale={1.3} source={DASHBOARD_DEEPSPACE_LOGO_SOURCE} />;
}

type AttentionTone = "healthy" | "working" | "risk" | "neutral";

interface AttentionItem {
  label: string;
  value: ReactNode;
  helper: string;
  icon: ComponentType<{ size?: number; className?: string; strokeWidth?: number }>;
  tone: AttentionTone;
  href: string;
}

interface QuickAction {
  title: string;
  body: string;
  icon: ComponentType<{ size?: number; className?: string }>;
  primary?: boolean;
  onClick?: () => void;
  href?: string;
}

export function DashboardActivitySection({
  overview,
  onUpload,
  hasProviderSettingsAccess,
}: {
  overview: DashboardResource<DashboardOverview>;
  onUpload: () => void;
  hasProviderSettingsAccess: boolean;
}) {
  const data = overview.data;
  const initialLoading = overview.loading && !data;
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});

  const breakdown = data?.document_breakdown ?? {
    indexed: 0,
    processing: 0,
    failed: 0,
    queued: 0,
    quarantined: 0,
  };
  const stats = data?.stats ?? {
    total_documents: 0,
    total_queries: 0,
    storage_used_bytes: 0,
    active_jobs: 0,
  };

  const attentionItems: AttentionItem[] = [
    {
      label: "Failed documents",
      value: data ? breakdown.failed : "—",
      helper: breakdown.failed > 0 ? "Needs retry or diagnosis" : "No failed ingestions",
      icon: ShieldAlert,
      tone: breakdown.failed > 0 ? "risk" : "healthy",
      href: "/dashboard/documents",
    },
    {
      label: "Processing now",
      value: data ? breakdown.processing + stats.active_jobs : "—",
      helper:
        breakdown.processing + stats.active_jobs > 0
          ? "Indexing is still in flight"
          : "No active processing backlog",
      icon: RefreshCcw,
      tone: breakdown.processing + stats.active_jobs > 0 ? "working" : "neutral",
      href: "/dashboard/documents",
    },
    {
      label: "Queued",
      value: data ? breakdown.queued : "—",
      helper: breakdown.queued > 0 ? "Waiting for pipeline capacity" : "No queued uploads",
      icon: FileClock,
      tone: breakdown.queued > 0 ? "working" : "neutral",
      href: "/dashboard/documents",
    },
    {
      label: "Quarantined",
      value: data ? breakdown.quarantined : "—",
      helper: breakdown.quarantined > 0 ? "Review extraction quality" : "No quarantined files",
      icon: AlertTriangle,
      tone: breakdown.quarantined > 0 ? "risk" : "healthy",
      href: "/dashboard/documents",
    },
  ];

  const activityGroups: { id: string; items: DashboardActivityItem[] }[] = [];
  const events = data?.recent_activity ?? [];
  let currentActivityGroup: DashboardActivityItem[] = [];
  events.forEach((item, idx) => {
    if (idx === 0) {
      currentActivityGroup = [item];
    } else {
      const prev = events[idx - 1];
      if (item.action === prev.action && item.resource_type === prev.resource_type) {
        currentActivityGroup.push(item);
      } else {
        activityGroups.push({ id: currentActivityGroup[0].id, items: currentActivityGroup });
        currentActivityGroup = [item];
      }
    }
  });
  if (currentActivityGroup.length > 0) {
    activityGroups.push({ id: currentActivityGroup[0].id, items: currentActivityGroup });
  }

  const quickActions: QuickAction[] = [
    {
      title: "Upload documents",
      body: "Bring PDFs and text files into the workspace and index them for grounded answers.",
      icon: Upload,
      onClick: onUpload,
      primary: true,
    },
    {
      title: "Ask a grounded query",
      body: "Search, summarize, compare, and inspect evidence from the current document set.",
      icon: FileSearch,
      href: "/dashboard/query",
    },
    {
      title: "Capture a task",
      body: "Add priorities, due dates, subtasks, and project tags to your persistent todo list.",
      icon: ListTodo,
      href: "/dashboard/todos",
    },
    {
      title: "Open Daily Briefing",
      body: "Review today’s priorities, unread alerts, schedules, pins, and connected sources.",
      icon: Sun,
      href: "/dashboard/briefing",
    },
    {
      title: "Review MCP connections",
      body: "Check saved and connected servers for mail, calendar, research, and workspace tools.",
      icon: Cable,
      href: "/dashboard/mcp",
    },
    {
      title: "Open Quick Spotlight",
      body: "Launch the compact prompt surface with Ctrl+Shift+Space.",
      icon: Zap,
      href: "/dashboard/quick-ask",
    },
  ];
  if (hasProviderSettingsAccess) {
    quickActions.push({
      title: "Review providers",
      body: "Confirm chat and embedding routes are healthy before query traffic hits them.",
      icon: Settings2,
      href: "/dashboard/settings/providers",
    });
  }

  return (
    <section aria-label="Workspace activity and resources" className="space-y-4">
      <div className="px-1">
        <p className="text-primary text-[10px] font-bold tracking-[0.18em] uppercase">
          Workspace activity
        </p>
        <h2 className="text-foreground mt-1 text-xl font-bold tracking-tight">
          Documents, collections, activity, and next steps
        </h2>
      </div>

      <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        <div className="theme-panel min-w-0 rounded-[1.25rem] p-4">
          <SectionHeader eyebrow="Needs attention" title="Today’s workspace state" chip="Live" />
          {overview.error ? (
            <div className="mt-3">
              <ResourceError
                compact
                message="Workspace state could not be loaded."
                onRetry={overview.reload}
                retryLabel="Retry workspace state"
              />
            </div>
          ) : null}
          <div className="mt-3 space-y-0.5">
            {initialLoading ? (
              [1, 2, 3, 4].map((row) => (
                <div
                  key={row}
                  className="bg-foreground/[0.03] h-14 animate-pulse rounded-lg"
                />
              ))
            ) : data ? (
              attentionItems.map((item) => {
                const Icon = item.icon;
                const tone = toneClass(item.tone);
                return (
                  <Link
                    key={item.label}
                    href={item.href}
                    prefetch={false}
                    className="group border-foreground/5 hover:bg-foreground/[0.015] flex items-center gap-3.5 rounded-lg border-b px-2 py-3.5 transition-all last:border-0 dark:border-white/5 dark:hover:bg-white/[0.015]"
                  >
                    <div
                      className={`flex h-9 w-9 items-center justify-center rounded-lg border ${tone.chip}`}
                    >
                      <Icon size={16} className="stroke-[3]" />
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-3">
                        <p className="text-foreground truncate text-sm font-semibold">
                          {item.label}
                        </p>
                        <span
                          className={`text-base font-black tracking-tight ${tone.chip
                            .split(" ")
                            .filter((c) => c.includes("text-"))
                            .join(" ")}`}
                        >
                          {item.value}
                        </span>
                      </div>
                      <p className="text-muted-foreground mt-0.5 text-xs font-medium">
                        {item.helper}
                      </p>
                    </div>
                    <ArrowRight
                      size={14}
                      className="text-muted-foreground/30 group-hover:text-primary transition group-hover:translate-x-0.5"
                    />
                  </Link>
                );
              })
            ) : null}
          </div>
        </div>

        <div className="theme-panel min-w-0 rounded-[1.25rem] p-4">
          <SectionHeader
            eyebrow="Recent documents"
            title="Latest indexed or processing files"
            chip={`${data?.recent_documents.length ?? 0} items`}
          />
          {overview.error ? (
            <div className="mt-3">
              <ResourceError
                compact
                message="Recent documents could not be loaded."
                onRetry={overview.reload}
                retryLabel="Retry recent documents"
              />
            </div>
          ) : null}
          <div className="mt-3 space-y-0.5">
            {initialLoading ? (
              [1, 2, 3].map((row) => (
                <div
                  key={row}
                  className="bg-foreground/[0.03] border-foreground/5 h-16 animate-pulse rounded-lg border-b last:border-0 dark:border-white/5 dark:bg-white/[0.02]"
                />
              ))
            ) : data && data.recent_documents.length > 0 ? (
              data.recent_documents.map((document) => (
                <Link
                  key={document.document_id}
                  href={`/dashboard/documents/${document.document_id}`}
                  prefetch={false}
                  className="group border-foreground/5 hover:bg-foreground/[0.015] block rounded-lg border-b px-2 py-3.5 transition-all last:border-0 dark:border-white/5 dark:hover:bg-white/[0.015]"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <p className="text-foreground group-hover:text-primary truncate text-sm font-semibold transition-colors">
                        {document.filename}
                      </p>
                      <div className="text-muted-foreground mt-1 flex flex-wrap items-center gap-2 text-xs font-medium">
                        <span
                          className={`font-semibold tracking-wider uppercase ${
                            document.status === "indexed"
                              ? "text-emerald-500"
                              : document.status === "failed"
                                ? "text-rose-500"
                                : "text-amber-500"
                          }`}
                        >
                          {formatStatusLabel(document.status)}
                        </span>
                        <span>•</span>
                        <span>{formatBytes(document.size_bytes)}</span>
                        <span>•</span>
                        <span suppressHydrationWarning>
                          {formatRelativeDate(document.created_at)}
                        </span>
                      </div>

                      {document.collection_names.length > 0 ? (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {document.collection_names.slice(0, 2).map((name) => (
                            <span
                              key={name}
                              className="theme-chip rounded-lg px-2 py-0.5 text-[9px] font-semibold"
                            >
                              {name}
                            </span>
                          ))}
                        </div>
                      ) : null}
                    </div>

                    <div className="flex items-center gap-2">
                      {document.status !== "indexed" ? (
                        <span className="theme-chip rounded-lg px-2.5 py-1 text-[10px] font-medium">
                          {document.processing_progress}%
                        </span>
                      ) : null}
                      <ArrowRight
                        size={14}
                        className="text-muted-foreground/30 group-hover:text-primary transition group-hover:translate-x-0.5"
                      />
                    </div>
                  </div>
                </Link>
              ))
            ) : data ? (
              <EmptyState
                icon={FileSearch}
                title="No documents yet"
                body="Upload your first file to start grounded answers and indexing."
              />
            ) : null}
          </div>
        </div>

        <div className="theme-panel min-w-0 rounded-[1.25rem] p-4">
          <SectionHeader
            eyebrow={QEL_CONNECT_NAME}
            title="Organized project spaces"
            chip={`${data?.collections_total ?? 0} total`}
          />
          {overview.error ? (
            <div className="mt-3">
              <ResourceError
                compact
                message="Collection preview could not be loaded."
                onRetry={overview.reload}
                retryLabel="Retry collections preview"
              />
            </div>
          ) : null}
          <div className="mt-3 space-y-0.5">
            {initialLoading ? (
              [1, 2, 3].map((row) => (
                <div
                  key={row}
                  className="bg-foreground/[0.03] border-foreground/5 h-14 animate-pulse rounded-lg border-b last:border-0 dark:border-white/5 dark:bg-white/[0.02]"
                />
              ))
            ) : data && data.collections.length > 0 ? (
              <>
                {data.collections.map((collection) => (
                  <Link
                    key={collection.collection_id}
                    href={`/dashboard/collections/${collection.collection_id}`}
                    prefetch={false}
                    className="group border-foreground/5 hover:bg-foreground/[0.015] block rounded-lg border-b px-2 py-3.5 transition-all last:border-0 dark:border-white/5 dark:hover:bg-white/[0.015]"
                  >
                    <div className="flex items-start gap-3">
                      <div className="theme-accent-pill flex h-9 w-9 items-center justify-center rounded-lg">
                        <QelConnectMark size={20} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-3">
                          <p className="text-foreground group-hover:text-primary truncate text-sm font-semibold transition-colors">
                            {collection.name}
                          </p>
                          <ArrowRight
                            size={14}
                            className="text-muted-foreground/30 group-hover:text-primary shrink-0 transition group-hover:translate-x-0.5"
                          />
                        </div>
                        <p className="text-muted-foreground mt-0.5 text-xs font-medium">
                          {collection.document_count} document
                          {collection.document_count === 1 ? "" : "s"} • updated{" "}
                          <span suppressHydrationWarning>
                            {formatRelativeDate(collection.updated_at)}
                          </span>
                        </p>
                      </div>
                    </div>
                  </Link>
                ))}
                {data.collections_total > data.collections.length ? (
                  <p className="text-muted-foreground px-2 pt-2 text-[10px]">
                    Showing {data.collections.length} of {data.collections_total} collections.
                  </p>
                ) : null}
              </>
            ) : data ? (
              <EmptyState
                icon={QelConnectMark}
                title={`No ${QEL_CONNECT_NAME} spaces yet`}
                body={`Create ${QEL_CONNECT_NAME} spaces to keep document sets focused and reusable.`}
              />
            ) : null}
          </div>
        </div>

        <div className="theme-panel min-w-0 rounded-[1.25rem] p-4">
          <SectionHeader
            eyebrow="Recent work"
            title="Activity stream"
            chip={`${data?.recent_activity.length ?? 0} items`}
          />
          {overview.error ? (
            <div className="mt-3">
              <ResourceError
                compact
                message="Activity stream could not be loaded."
                onRetry={overview.reload}
                retryLabel="Retry activity stream"
              />
            </div>
          ) : null}
          <div className="mt-3 space-y-0.5">
            {initialLoading ? (
              [1, 2, 3, 4].map((row) => (
                <div
                  key={row}
                  className="bg-foreground/[0.03] border-foreground/5 h-14 animate-pulse rounded-lg border-b last:border-0 dark:border-white/5 dark:bg-white/[0.02]"
                />
              ))
            ) : data && data.recent_activity.length > 0 ? (
              activityGroups.map((group) => {
                const isGroup = group.items.length > 1;
                const isExpanded = expandedGroups[group.id];
                const mainEvent = group.items[0];
                const config = getActivityConfig(mainEvent);
                const Icon = config.icon;

                return (
                  <div
                    key={group.id}
                    className="border-foreground/5 border-b last:border-0 dark:border-white/5"
                  >
                    <div className="group flex flex-col rounded-lg transition-all">
                      <button
                        type="button"
                        onClick={() =>
                          isGroup &&
                          setExpandedGroups((prev) => ({
                            ...prev,
                            [group.id]: !prev[group.id],
                          }))
                        }
                        disabled={!isGroup}
                        className="hover:bg-foreground/[0.015] flex w-full items-start justify-between gap-3 rounded-lg px-2 py-3.5 text-left transition-colors dark:hover:bg-white/[0.015]"
                      >
                        <div className="flex min-w-0 items-start gap-3">
                          <div className="theme-accent-pill flex h-9 w-9 items-center justify-center rounded-lg">
                            <Icon size={15} className={`${config.color} stroke-[2.5]`} />
                          </div>
                          <div className="min-w-0">
                            <p className="text-foreground group-hover:text-primary truncate text-sm font-bold tracking-tight transition-colors">
                              {config.label}
                              {isGroup && (
                                <span className="bg-foreground/5 text-muted-foreground ml-2 rounded-lg px-2 py-0.5 text-[9px] font-bold dark:bg-white/5">
                                  {group.items.length} events
                                </span>
                              )}
                            </p>
                            <div className="text-muted-foreground mt-1 flex flex-wrap items-center gap-1.5 text-[10px] font-medium">
                              <span className="font-semibold tracking-wider uppercase">
                                {mainEvent.resource_type}
                              </span>
                              <span>•</span>
                              <span>{isGroup ? `Latest: ${config.detail}` : config.detail}</span>
                              <span>•</span>
                              <span suppressHydrationWarning>
                                {formatRelativeDate(mainEvent.created_at)}
                              </span>
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-2.5 self-center">
                          <div
                            className={`h-1.5 w-1.5 rounded-full ${
                              config.color.includes("emerald")
                                ? "bg-emerald-500"
                                : config.color.includes("blue")
                                  ? "bg-cyan-500"
                                  : config.color.includes("amber")
                                    ? "bg-amber-500"
                                    : "bg-primary"
                            }`}
                          />
                          {isGroup && (
                            <motion.div
                              animate={{ rotate: isExpanded ? 180 : 0 }}
                              className="text-muted-foreground/30"
                            >
                              <ArrowRight size={13} className="rotate-90" />
                            </motion.div>
                          )}
                        </div>
                      </button>

                      <AnimatePresence>
                        {isGroup && isExpanded && (
                          <motion.div
                            initial={{ height: 0, opacity: 0 }}
                            animate={{ height: "auto", opacity: 1 }}
                            exit={{ height: 0, opacity: 0 }}
                            className="overflow-hidden"
                          >
                            <div className="border-foreground/5 bg-foreground/[0.005] border-t px-2 py-1 pb-3 dark:border-white/5 dark:bg-white/[0.005]">
                              {group.items.slice(1).map((item) => {
                                const subConfig = getActivityConfig(item);
                                return (
                                  <div
                                    key={item.id}
                                    className="border-foreground/5 mt-3 ml-4.5 flex items-center justify-between border-l-2 pl-3.5 dark:border-white/5"
                                  >
                                    <div className="min-w-0">
                                      <p className="text-foreground/80 truncate text-[11px] font-bold">
                                        {subConfig.label}
                                      </p>
                                      <div className="text-muted-foreground mt-0.5 flex items-center gap-1.5 text-[10px]">
                                        <span>{subConfig.detail}</span>
                                        <span>•</span>
                                        <span suppressHydrationWarning>
                                          {formatRelativeDate(item.created_at)}
                                        </span>
                                      </div>
                                    </div>
                                    <div
                                      className={`h-1 w-1 rounded-full ${
                                        subConfig.color.includes("emerald")
                                          ? "bg-emerald-500/50"
                                          : subConfig.color.includes("blue")
                                            ? "bg-cyan-500/50"
                                            : "bg-primary/50"
                                      }`}
                                    />
                                  </div>
                                );
                              })}
                            </div>
                          </motion.div>
                        )}
                      </AnimatePresence>
                    </div>
                  </div>
                );
              })
            ) : data ? (
              <EmptyState
                icon={History}
                title="No recent activity"
                body="Uploads, queries, retries, and provider changes will appear here."
              />
            ) : null}
          </div>
        </div>

        <div className="theme-panel min-w-0 rounded-[1.25rem] p-4">
          <SectionHeader
            eyebrow="Provider runtime"
            title="Active model routes"
            chip={`${data?.provider_runtimes.length ?? 0} scopes`}
          />
          {overview.error ? (
            <div className="mt-3">
              <ResourceError
                compact
                message="Provider runtime could not be loaded."
                onRetry={overview.reload}
                retryLabel="Retry provider runtime"
              />
            </div>
          ) : null}
          <div className="mt-3 space-y-0.5">
            {initialLoading ? (
              [1, 2, 3].map((row) => (
                <div
                  key={row}
                  className="bg-foreground/[0.03] border-foreground/5 h-16 animate-pulse rounded-lg border-b last:border-0 dark:border-white/5 dark:bg-white/[0.02]"
                />
              ))
            ) : data && data.provider_runtimes.length > 0 ? (
              data.provider_runtimes.map((runtime) => (
                <div
                  key={runtime.feature_scope}
                  className="group border-foreground/5 hover:bg-foreground/[0.015] rounded-lg border-b px-2 py-3.5 transition-all last:border-0 dark:border-white/5 dark:hover:bg-white/[0.015]"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded-md border px-2.5 py-0.5 text-[9px] font-black tracking-[0.12em] uppercase ${
                            runtime.feature_scope === "chat"
                              ? "dark:!border-primary/40 dark:!bg-primary/15 dark:!text-primary !border-teal-300 !bg-teal-50/70 !text-teal-900"
                              : runtime.feature_scope === "embeddings"
                                ? "!border-cyan-300 !bg-cyan-50/70 !text-cyan-900 dark:!border-cyan-500/40 dark:!bg-cyan-500/15 dark:!text-cyan-300"
                                : runtime.feature_scope === "reranking"
                                  ? "!border-teal-300 !bg-teal-50/70 !text-teal-900 dark:!border-teal-500/40 dark:!bg-teal-500/15 dark:!text-teal-300"
                                  : "!border-amber-300 !bg-amber-50/70 !text-amber-900 dark:!border-amber-500/40 dark:!bg-amber-500/15 dark:!text-amber-300"
                          }`}
                        >
                          {runtime.feature_scope.replace("_", " ")}
                        </span>

                        {runtime.health_status ? (
                          <span
                            className={`rounded-md border px-2.5 py-0.5 text-[9px] font-black tracking-[0.1em] uppercase ${
                              runtime.health_status === "healthy"
                                ? "!border-emerald-300 !bg-emerald-50/70 !text-emerald-900 dark:!border-emerald-500/40 dark:!bg-emerald-500/15 dark:!text-emerald-400"
                                : "!border-amber-300 !bg-amber-50/70 !text-amber-900 dark:!border-amber-500/40 dark:!bg-amber-500/15 dark:!text-amber-400"
                            }`}
                          >
                            {runtime.health_status}
                          </span>
                        ) : null}
                      </div>
                      <p
                        className={`mt-2 text-sm font-bold ${
                          runtime.provider_type === "unconfigured"
                            ? "text-foreground/45"
                            : "text-foreground"
                        }`}
                      >
                        {runtime.provider_display_name}
                      </p>
                      <p className="text-muted-foreground mt-0.5 text-[10px] font-bold tracking-wider uppercase">
                        {runtime.model_name}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-muted-foreground/60 mt-1.5 text-[9px] font-black tracking-widest uppercase">
                        {runtime.latency_ms ? `${runtime.latency_ms} ms` : "No health sample"}
                      </p>
                    </div>
                  </div>
                </div>
              ))
            ) : data ? (
              <EmptyState
                icon={Cable}
                title="No provider runtimes reported"
                body="Configure chat, embedding, or reranking routes to see active runtime scopes."
              />
            ) : null}
          </div>
        </div>

        <div className="theme-panel min-w-0 rounded-[1.25rem] p-4">
          <SectionHeader
            eyebrow="Quick actions"
            title="Move the workspace forward"
            chip={`${quickActions.length} actions`}
            accent
          />
          <div className="mt-4 space-y-3">
            {quickActions.map((action, idx) => {
              const Icon = action.icon;
              const card = (
                <motion.div
                  {...CARD_ENTER}
                  transition={{ duration: 0.28, delay: idx * 0.04 }}
                  className={
                    action.primary
                      ? "group border-primary/20 from-primary to-primary/80 text-primary-foreground rounded-xl border bg-gradient-to-br p-4 shadow-lg transition-all hover:scale-[1.015] hover:brightness-110 active:scale-95"
                      : "group border-foreground/5 bg-foreground/[0.01] hover:bg-foreground/[0.03] hover:border-primary/20 rounded-xl border p-4 transition-all duration-200 dark:border-white/5 dark:bg-white/[0.01] dark:hover:bg-white/[0.03]"
                  }
                >
                  <div className="flex items-start gap-3">
                    <div
                      className={
                        action.primary
                          ? "flex h-10 w-10 items-center justify-center rounded-lg border border-white/20 bg-white/10 text-white"
                          : "theme-accent-pill flex h-10 w-10 items-center justify-center rounded-lg"
                      }
                    >
                      <Icon size={16} className="stroke-[2.8]" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-sm font-semibold">{action.title}</p>
                        <ArrowRight
                          size={14}
                          className={
                            action.primary
                              ? "text-white/70"
                              : "text-muted-foreground/40 group-hover:text-primary transition-all group-hover:translate-x-0.5"
                          }
                        />
                      </div>
                      <p
                        className={`mt-1 text-xs leading-5 ${action.primary ? "opacity-90" : "text-muted-foreground/80 font-medium"}`}
                      >
                        {action.body}
                      </p>
                    </div>
                  </div>
                </motion.div>
              );

              if (action.onClick) {
                return (
                  <button
                    key={action.title}
                    type="button"
                    onClick={action.onClick}
                    className="w-full text-left"
                  >
                    {card}
                  </button>
                );
              }

              return (
                <Link key={action.title} href={action.href ?? "/dashboard"} prefetch={false}>
                  {card}
                </Link>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}

function getActivityConfig(event: DashboardActivityItem) {
  const action = event.action.toLowerCase();
  const status = event.status?.toLowerCase() || "";

  const isSuccess = status === "success" || status === "completed" || status === "indexed";
  const isError = status === "failed" || status === "error" || status === "risk";

  if (action.includes("agent") || action.includes("autonomous") || action.includes("deepspace")) {
    return {
      icon: DashboardDeepSpaceMark,
      label: "Autonomous Action",
      color: "text-primary",
      detail: "DeepSpace Intelligence",
    };
  }

  if (action.includes("health") || action.includes("test")) {
    return {
      icon: isSuccess ? ShieldCheck : isError ? AlertTriangle : Activity,
      label: isSuccess
        ? "Infrastructure Verified"
        : isError
          ? "Probe Warning"
          : "Connectivity Probe",
      color: isSuccess ? "text-emerald-500" : isError ? "text-rose-500" : "text-cyan-600",
      detail: event.resource_id ? `Target: ${event.resource_id.slice(0, 8)}` : "System Path",
    };
  }
  if (action.includes("indexed") || action.includes("processed")) {
    return {
      icon: Database,
      label: "Knowledge Indexed",
      color: "text-emerald-500",
      detail: event.resource_id ? `DocID: ${event.resource_id.slice(0, 8)}` : "Document Storage",
    };
  }
  if (action.includes("processing") || action.includes("ingest")) {
    return {
      icon: Zap,
      label: "Intelligence Pipeline",
      color: "text-amber-500",
      detail: "Stream Ingestion",
    };
  }
  if (action.includes("query")) {
    return {
      icon: FileSearch,
      label: "Intelligence Query",
      color: "text-primary",
      detail: "Context Retrieval",
    };
  }
  if (action.includes("auth") || action.includes("login")) {
    return {
      icon: ShieldCheck,
      label: "Security Access",
      color: "text-slate-500",
      detail: "User Verified",
    };
  }
  if (action.includes("settings") || action.includes("config")) {
    return {
      icon: Settings2,
      label: "System Configuration",
      color: "text-teal-600",
      detail: "Sync Applied",
    };
  }
  if (action.includes("collection")) {
    return {
      icon: Layers3,
      label: "Namespace Event",
      color: "text-emerald-600",
      detail: "State Change",
    };
  }

  return {
    icon: History,
    label: event.action
      .split(".")
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" "),
    color: "text-foreground",
    detail: "Log Event",
  };
}
