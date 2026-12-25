"use client";

import { ArrowRight, BellRing, CalendarDays, CheckSquare, Pin, Sparkles } from "lucide-react";
import Link from "next/link";

import AverQelLoading from "@/components/ui/AverQelLoading";
import type { DailyBriefingResponse } from "@/lib/api/workspace-api";

import type { DashboardNotificationsSummary } from "../_lib/dashboard-api";
import type { DashboardResource } from "../_lib/use-dashboard-resource";
import { EmptyState, formatRelativeDate, ResourceError, SectionHeader } from "./DashboardShared";

export function TodaySummaryPanel({
  briefing,
}: {
  briefing: DashboardResource<DailyBriefingResponse>;
}) {
  const data = briefing.data;
  const initialLoading = briefing.loading && !data;

  return (
    <section
      aria-label="Today summary"
      data-testid="today-summary"
      className="theme-panel min-w-0 rounded-[1.45rem] p-5"
    >
      <SectionHeader
        eyebrow="Today"
        title="Daily Briefing summary"
        chip={initialLoading ? "Loading" : "Summary"}
        accent
      />

      {briefing.error ? (
        <div className="mt-3">
          <ResourceError
            message="Today’s briefing summary could not be loaded."
            onRetry={briefing.reload}
            retryLabel="Retry daily briefing summary"
          />
        </div>
      ) : null}

      {initialLoading ? (
        <div className="mt-4 rounded-xl border border-dashed border-foreground/10 p-6">
          <AverQelLoading size="compact" label="Loading Today summary" />
        </div>
      ) : data ? (
        <div className="mt-4 space-y-4">
          <div>
            <p className="text-primary text-sm font-bold">{data.greeting}</p>
            <p className="text-muted-foreground mt-1 text-xs leading-relaxed">{data.summary}</p>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {[
              { label: "Open tasks", value: data.stats.open_todos, icon: CheckSquare },
              { label: "Overdue", value: data.stats.overdue_todos, icon: CalendarDays },
              { label: "Due in 24h", value: data.stats.due_today_todos, icon: CalendarDays },
              { label: "Unread alerts", value: data.stats.unread_notifications, icon: BellRing },
              { label: "Active schedules", value: data.stats.active_schedules, icon: Sparkles },
              { label: "Pinned items", value: data.stats.pinned_items, icon: Pin },
            ].map((stat) => {
              const Icon = stat.icon;
              return (
                <div
                  key={stat.label}
                  className="border-foreground/5 bg-foreground/[0.02] rounded-xl border px-3 py-2.5 dark:border-white/5 dark:bg-white/[0.02]"
                >
                  <div className="text-muted-foreground flex items-center justify-between gap-2 text-[10px] font-bold tracking-wider uppercase">
                    <span>{stat.label}</span>
                    <Icon size={12} className="text-primary shrink-0" />
                  </div>
                  <p className="text-foreground mt-1 text-xl font-black tabular-nums">
                    {stat.value}
                  </p>
                </div>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {data.active_persona ? (
                <span className="theme-chip rounded-lg px-2 py-1 text-[10px] font-semibold">
                  Persona · {data.active_persona.name}
                </span>
              ) : null}
              {data.connected_sources.length > 0 ? (
                data.connected_sources.map((source) => (
                  <span
                    key={source}
                    className="theme-chip rounded-lg px-2 py-1 text-[10px] font-semibold"
                  >
                    {source}
                  </span>
                ))
              ) : (
                <span className="text-muted-foreground text-[11px]">
                  No mail or calendar MCP source connected yet.
                </span>
              )}
            </div>
            <Link
              href="/dashboard/briefing"
              prefetch={false}
              className="text-primary inline-flex items-center gap-1.5 text-xs font-bold hover:underline"
            >
              Open Daily Briefing <ArrowRight size={13} />
            </Link>
          </div>

          {data.top_todos.length > 0 ? (
            <div className="border-foreground/5 border-t pt-3 dark:border-white/5">
              <p className="text-muted-foreground text-[10px] font-bold tracking-wider uppercase">
                Top open tasks
              </p>
              <ul className="mt-2 space-y-1.5">
                {data.top_todos.slice(0, 3).map((todo) => (
                  <li
                    key={todo.id}
                    className="flex items-center justify-between gap-3 text-xs"
                  >
                    <span className="text-foreground truncate font-semibold">{todo.title}</span>
                    <span className="text-muted-foreground shrink-0 text-[10px] capitalize">
                      {todo.priority}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

export function NotificationsSummaryPanel({
  notifications,
}: {
  notifications: DashboardResource<DashboardNotificationsSummary>;
}) {
  const data = notifications.data;
  const initialLoading = notifications.loading && !data;

  return (
    <section
      aria-label="Notifications summary"
      data-testid="notifications-summary"
      className="theme-panel min-w-0 rounded-[1.45rem] p-5"
    >
      <SectionHeader
        eyebrow="Notifications"
        title="Unread summary"
        chip={
          initialLoading
            ? "Loading"
            : data
              ? `${data.unread} unread`
              : "Unavailable"
        }
      />

      {notifications.error ? (
        <div className="mt-3">
          <ResourceError
            message="Notifications summary could not be loaded."
            onRetry={notifications.reload}
            retryLabel="Retry notifications summary"
          />
        </div>
      ) : null}

      {initialLoading ? (
        <div className="mt-4 space-y-2">
          {[1, 2, 3].map((row) => (
            <div
              key={row}
              className="bg-foreground/[0.03] h-14 animate-pulse rounded-lg"
            />
          ))}
        </div>
      ) : data ? (
        <div className="mt-4 space-y-3">
          <p className="text-muted-foreground text-xs font-medium">
            {data.unread} unread · {data.total} recent notification
            {data.total === 1 ? "" : "s"}
          </p>
          {data.total === 0 ? (
            <EmptyState
              icon={BellRing}
              title="No notifications yet"
              body="Workspace activity, support updates, and collection alerts will appear here."
            />
          ) : (
            <ul className="space-y-2">
              {data.latest.map((item) => (
                <li key={`${item.source}:${item.id}`}>
                  <Link
                    href="/dashboard/notifications"
                    prefetch={false}
                    className={`group block rounded-xl border px-3 py-2.5 transition hover:border-primary/30 ${
                      item.read_at
                        ? "border-foreground/5 bg-foreground/[0.015] dark:border-white/5 dark:bg-white/[0.015]"
                        : "border-primary/20 bg-primary/5"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-foreground group-hover:text-primary truncate text-xs font-bold transition-colors">
                        {item.title}
                      </span>
                      {!item.read_at ? (
                        <span className="bg-primary h-1.5 w-1.5 shrink-0 rounded-full" />
                      ) : null}
                    </div>
                    {item.message ? (
                      <p className="text-muted-foreground mt-1 line-clamp-2 text-[11px] leading-relaxed">
                        {item.message}
                      </p>
                    ) : null}
                    <div className="text-muted-foreground/70 mt-1 flex flex-wrap items-center gap-1.5 text-[10px]">
                      <span className="uppercase">{item.source}</span>
                      <span>•</span>
                      <span suppressHydrationWarning>{formatRelativeDate(item.created_at)}</span>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <div className="flex justify-end">
            <Link
              href="/dashboard/notifications"
              prefetch={false}
              className="text-primary inline-flex items-center gap-1.5 text-xs font-bold hover:underline"
            >
              {data.unread > 0 ? "Review unread" : "Open notifications"} <ArrowRight size={13} />
            </Link>
          </div>
        </div>
      ) : null}
    </section>
  );
}
