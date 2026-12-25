"use client";

import {
  ArrowRight,
  BellRing,
  Cable,
  Database,
  FileSearch,
  FileText,
  FolderKanban,
  HardDrive,
  LockKeyhole,
  MonitorSmartphone,
  Shield,
  UserRound,
  Volume2,
} from "lucide-react";
import Link from "next/link";
import type { ComponentType, ReactNode } from "react";

import DeepSpaceMark from "@/components/brand/DeepSpaceMark";
import QelConnectMark from "@/components/brand/QelConnectMark";
import AverQelLoading from "@/components/ui/AverQelLoading";
import { QEL_CONNECT_NAME } from "@/lib/brand";
import { formatLatency, type OperationalSummaryData } from "@/lib/operational-summary";

import type { DashboardNotificationsSummary } from "../_lib/dashboard-api";
import type { DashboardOverview, DashboardPlanSummary } from "../_lib/dashboard-types";
import type { DashboardResource } from "../_lib/use-dashboard-resource";
import { formatBytes, ResourceError } from "./DashboardShared";

const DASHBOARD_DEEPSPACE_LOGO_SOURCE = "/DeepSpace Logo/DeepSpace_Logo_Only_NoBlack_Exact.svg";

function DashboardDeepSpaceMark({ size = 24 }: { size?: number }) {
  return <DeepSpaceMark size={size} visualScale={1.3} source={DASHBOARD_DEEPSPACE_LOGO_SOURCE} />;
}

function countLabel<T>(
  resource: DashboardResource<T>,
  value: (data: T) => ReactNode,
  loadingLabel: string,
  unavailableLabel: string,
): ReactNode {
  if (resource.loading && !resource.data) {
    return <AverQelLoading size="inline" label={loadingLabel} />;
  }
  if (!resource.data) return unavailableLabel;
  return value(resource.data);
}

export function CoreDestinations({
  overview,
  operationalSummary,
  notifications,
}: {
  overview: DashboardResource<DashboardOverview>;
  operationalSummary: DashboardResource<OperationalSummaryData>;
  notifications: DashboardResource<DashboardNotificationsSummary>;
}) {
  const destinations: Array<{
    id: string;
    title: string;
    detail: string;
    count: ReactNode;
    href: string;
    icon: ComponentType<{ size?: number; className?: string }>;
    accent: string;
  }> = [
    {
      id: "documents",
      title: "Documents Hub",
      detail: "Upload, process, and inspect your files",
      count: countLabel(
        overview,
        (data: DashboardOverview) => `${data.stats.total_documents} documents`,
        "Loading document count",
        "Document count unavailable",
      ),
      href: "/dashboard/documents",
      icon: FileText,
      accent: "border-cyan-500/20 bg-cyan-500/10 text-cyan-800 dark:text-cyan-300",
    },
    {
      id: "document-organization",
      title: "Document Organization",
      detail: "Tags, folders, saved views, classification rules, and automations",
      count: "Available for all roles",
      href: "/dashboard/documents/organization",
      icon: FolderKanban,
      accent: "border-teal-500/20 bg-teal-500/10 text-teal-800 dark:text-teal-300",
    },
    {
      id: "collections",
      title: QEL_CONNECT_NAME,
      detail: "Keep related documents together in shared spaces",
      count: countLabel(
        overview,
        (data: DashboardOverview) =>
          `${data.collections_total} collection${data.collections_total === 1 ? "" : "s"}`,
        "Loading collection count",
        "Collection count unavailable",
      ),
      href: "/dashboard/collections",
      icon: QelConnectMark,
      accent: "border-violet-500/20 bg-violet-500/10 text-violet-800 dark:text-violet-300",
    },
    {
      id: "query",
      title: "Query",
      detail: "Get answers grounded in your documents",
      count: countLabel(
        overview,
        (data: DashboardOverview) => `${data.stats.total_queries} queries`,
        "Loading query count",
        "Query count unavailable",
      ),
      href: "/dashboard/query",
      icon: FileSearch,
      accent: "border-emerald-500/20 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
    },
    {
      id: "deepspace",
      title: "DeepSpace",
      detail: "Work with an agent, tools, and memory",
      count: countLabel(
        operationalSummary,
        (data: OperationalSummaryData) =>
          data.sample_size === 0
            ? "No chat usage recorded yet"
            : `${data.sample_size} samples · p50 ${formatLatency(data.p50_latency_ms)}`,
        "Loading DeepSpace status",
        "Operational summary unavailable",
      ),
      href: "/dashboard/deepspace",
      icon: DashboardDeepSpaceMark,
      accent: "border-indigo-500/20 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300",
    },
    {
      id: "notifications",
      title: "Notifications",
      detail: "Review unread workspace, support, and collection alerts",
      count: countLabel(
        notifications,
        (data: DashboardNotificationsSummary) =>
          `${data.unread} unread · ${data.total} recent`,
        "Loading notification count",
        "Notification summary unavailable",
      ),
      href: "/dashboard/notifications",
      icon: BellRing,
      accent: "border-amber-500/20 bg-amber-500/10 text-amber-800 dark:text-amber-300",
    },
  ];

  return (
    <section aria-label="Workspace destinations" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3 px-1">
        <div>
          <p className="text-primary text-[10px] font-black tracking-[0.2em] uppercase">
            Get to work
          </p>
          <h2 className="text-foreground mt-1 text-xl font-bold tracking-tight">
            Your workspace
          </h2>
          <p className="text-muted-foreground mt-1 text-sm">Choose where you want to continue.</p>
        </div>
        <Link
          href="/dashboard/settings"
          prefetch={false}
          className="text-primary inline-flex items-center gap-1.5 text-sm font-semibold hover:underline"
        >
          Account &amp; settings <ArrowRight size={14} />
        </Link>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {destinations.map((destination) => {
          const Icon = destination.icon;
          return (
            <Link
              key={destination.id}
              href={destination.href}
              prefetch={false}
              data-testid={`destination-${destination.id}`}
              className="theme-panel group hover:border-primary/30 rounded-2xl p-4 transition hover:-translate-y-0.5 hover:shadow-md"
            >
              <div className="flex items-start justify-between gap-3">
                <span
                  className={`flex h-10 w-10 items-center justify-center rounded-xl border ${destination.accent}`}
                >
                  <Icon size={18} />
                </span>
                <ArrowRight
                  size={16}
                  className="text-muted-foreground/50 group-hover:text-primary transition group-hover:translate-x-0.5"
                />
              </div>
              <h3 className="text-foreground mt-3 text-base font-bold">{destination.title}</h3>
              <p className="text-muted-foreground mt-1 min-h-10 text-xs leading-5">
                {destination.detail}
              </p>
              <div className="text-primary mt-2 text-xs font-semibold">{destination.count}</div>
            </Link>
          );
        })}
      </div>
    </section>
  );
}

export function SettingsShortcutsPanel({
  hasProviderSettingsAccess,
  planSummary,
}: {
  hasProviderSettingsAccess: boolean;
  planSummary: DashboardResource<DashboardPlanSummary>;
}) {
  const shortcuts: Array<{
    label: string;
    href: string;
    icon: ComponentType<{ size?: number }>;
  }> = [
    { label: "Profile", href: "/dashboard/settings/profile", icon: UserRound },
    { label: "Security", href: "/dashboard/settings/security", icon: Shield },
    { label: "Sessions", href: "/dashboard/settings/sessions", icon: MonitorSmartphone },
    { label: "Privacy", href: "/dashboard/settings/privacy", icon: LockKeyhole },
    { label: "Notifications", href: "/dashboard/settings/notifications", icon: BellRing },
    { label: "Storage", href: "/dashboard/settings/storage", icon: HardDrive },
    { label: "Plan", href: "/dashboard/settings/plan", icon: Database },
    { label: "Voice", href: "/dashboard/settings/voice", icon: Volume2 },
  ];
  if (hasProviderSettingsAccess) {
    shortcuts.push({
      label: "Providers",
      href: "/dashboard/settings/providers",
      icon: Cable,
    });
  }

  const plan = planSummary.data;
  const planInitialLoading = planSummary.loading && !plan;
  const storagePercent = plan
    ? Math.min(
        100,
        Math.round(
          (plan.usage.total_bytes /
            Math.max(1, plan.current_plan.storage_limit_bytes)) *
            100,
        ),
      )
    : null;

  return (
    <section
      aria-label="Settings shortcuts"
      data-testid="settings-shortcuts"
      className="theme-panel rounded-[1.45rem] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-primary text-[10px] font-black tracking-[0.2em] uppercase">
            Settings shortcuts
          </p>
          <h2 className="text-foreground mt-1 text-lg font-bold tracking-tight">
            Account and workspace controls
          </h2>
        </div>
        <Link
          href="/dashboard/settings"
          prefetch={false}
          className="text-primary inline-flex items-center gap-1.5 text-xs font-bold hover:underline"
        >
          All settings <ArrowRight size={13} />
        </Link>
      </div>

      <div className="mt-4">
        {planSummary.error ? (
          <ResourceError
            compact
            message="Plan and storage usage could not be loaded."
            onRetry={planSummary.reload}
            retryLabel="Retry plan and storage usage"
          />
        ) : null}
        <Link
          href="/dashboard/settings/plan"
          prefetch={false}
          data-testid="plan-usage"
          className="theme-chip hover:border-primary/30 group mt-2 block rounded-xl border p-4 transition first:mt-0"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="theme-accent-pill flex h-9 w-9 items-center justify-center rounded-lg">
                <Database size={16} />
              </span>
              <div>
                <p className="text-foreground text-sm font-bold">Plan &amp; storage</p>
                <p className="text-muted-foreground mt-0.5 text-xs">
                  {planInitialLoading ? (
                    <AverQelLoading size="inline" label="Loading plan usage" />
                  ) : plan ? (
                    `${plan.current_plan.name} · ${formatBytes(plan.usage.total_bytes)} of ${formatBytes(plan.current_plan.storage_limit_bytes)} used`
                  ) : (
                    "Plan usage is unavailable right now"
                  )}
                </p>
              </div>
            </div>
            <ArrowRight
              size={15}
              className="text-muted-foreground/50 group-hover:text-primary transition group-hover:translate-x-0.5"
            />
          </div>
          {plan && storagePercent !== null ? (
            <div
              className="bg-foreground/10 mt-3 h-1.5 overflow-hidden rounded-sm dark:bg-white/10"
              role="progressbar"
              aria-label="Plan storage used"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={storagePercent}
            >
              <div
                className="bg-primary h-full rounded-sm transition-all"
                style={{ width: `${storagePercent}%` }}
              />
            </div>
          ) : null}
        </Link>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
        {shortcuts.map((shortcut) => {
          const Icon = shortcut.icon;
          return (
            <Link
              key={shortcut.href}
              href={shortcut.href}
              prefetch={false}
              className="theme-chip hover:border-primary/30 group flex items-center gap-2 rounded-xl border px-3 py-2.5 text-xs font-semibold transition"
            >
              <Icon size={14} />
              <span className="truncate">{shortcut.label}</span>
              <ArrowRight
                size={12}
                className="text-muted-foreground/40 group-hover:text-primary ml-auto shrink-0 transition group-hover:translate-x-0.5"
              />
            </Link>
          );
        })}
      </div>
    </section>
  );
}
