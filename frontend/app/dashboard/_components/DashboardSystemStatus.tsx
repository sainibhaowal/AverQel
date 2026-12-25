"use client";

import { motion } from "framer-motion";
import {
  Activity,
  BrainCircuit,
  Cable,
  Database,
  FileSearch,
  Globe2,
  Mic2,
  Radio,
  ServerCog,
} from "lucide-react";
import type { ComponentType, ReactNode } from "react";

import AverQelLoading from "@/components/ui/AverQelLoading";
import type { MCPConnection } from "@/lib/api/mcp-api";
import {
  formatFailureRate,
  formatLatency,
  splitProviderModel,
  type OperationalSummaryData,
} from "@/lib/operational-summary";
import type { RealtimeConnectionState } from "@/lib/realtime";

import { describeNativeVoiceReadiness, summarizeMCPConnections } from "../_lib/dashboard-helpers";
import type {
  DashboardCapabilities,
  DashboardOverview,
  DashboardTrendPoint,
} from "../_lib/dashboard-types";
import type { DashboardResource } from "../_lib/use-dashboard-resource";
import { CARD_ENTER, EmptyState, ResourceError, SectionHeader } from "./DashboardShared";

export function DashboardTelemetry({
  overview,
  theme,
}: {
  overview: DashboardResource<DashboardOverview>;
  theme: string;
}) {
  const data = overview.data;
  const initialLoading = overview.loading && !data;
  const breakdown = data?.document_breakdown ?? {
    indexed: 0,
    processing: 0,
    failed: 0,
    queued: 0,
    quarantined: 0,
  };
  const pipeline = [
    {
      label: "Indexed",
      value: breakdown.indexed,
      tone: "bg-emerald-400",
      text: "text-emerald-700 dark:text-emerald-300",
    },
    {
      label: "Processing",
      value: breakdown.processing,
      tone: "bg-cyan-400",
      text: "text-cyan-700 dark:text-cyan-300",
    },
    {
      label: "Queued",
      value: breakdown.queued,
      tone: "bg-amber-400",
      text: "text-amber-700 dark:text-amber-300",
    },
    {
      label: "Failed",
      value: breakdown.failed,
      tone: "bg-rose-400",
      text: "text-rose-700 dark:text-rose-300",
    },
    {
      label: "Quarantined",
      value: breakdown.quarantined,
      tone: "bg-violet-400",
      text: "text-violet-700 dark:text-violet-300",
    },
  ];
  const pipelineTotal = pipeline.reduce((sum, item) => sum + item.value, 0);

  return (
    <motion.section
      {...CARD_ENTER}
      transition={{ duration: 0.45, delay: 0.12 }}
      className="min-w-0"
      aria-label="Document processing status"
      data-testid="document-processing-status"
    >
      <div className="theme-panel relative overflow-hidden rounded-[1.45rem] p-5">
        <div className="pointer-events-none absolute -top-20 -right-16 h-48 w-48 rounded-full bg-cyan-400/10 blur-3xl" />
        <SectionHeader eyebrow="Document health" title="Processing status" chip="Current files" />
        {overview.error ? (
          <div className="mt-4">
            <ResourceError
              message="Document processing status could not be loaded."
              onRetry={overview.reload}
              retryLabel="Retry document processing status"
            />
          </div>
        ) : null}
        {initialLoading ? (
          <div className="mt-4 rounded-xl border border-dashed border-foreground/10 py-10">
            <AverQelLoading size="compact" label="Loading document processing status" />
          </div>
        ) : data ? (
          <div className="mt-5 flex flex-col gap-5 sm:flex-row sm:items-center">
            <div className="relative mx-auto h-36 w-36 shrink-0 sm:mx-0">
              <svg
                viewBox="0 0 120 120"
                className="h-full w-full -rotate-90"
                role="img"
                aria-label="Document pipeline distribution"
              >
                <circle
                  cx="60"
                  cy="60"
                  r="46"
                  fill="none"
                  stroke={theme === "dark" ? "rgba(255,255,255,.07)" : "rgba(15,23,42,.08)"}
                  strokeWidth="12"
                />
                {pipeline.map((item, index) => {
                  const previous = pipeline
                    .slice(0, index)
                    .reduce((sum, entry) => sum + entry.value, 0);
                  const circumference = 2 * Math.PI * 46;
                  const length = pipelineTotal
                    ? (item.value / pipelineTotal) * circumference
                    : 0;
                  const offset = -(previous / Math.max(1, pipelineTotal)) * circumference;
                  const color = item.tone.replace("bg-", "").replace("-400", "");
                  const stroke =
                    color === "emerald"
                      ? "#34d399"
                      : color === "cyan"
                        ? "#22d3ee"
                        : color === "amber"
                          ? "#fbbf24"
                          : color === "rose"
                            ? "#fb7185"
                            : color === "violet"
                              ? "#a78bfa"
                              : "#34d399";
                  return (
                    <motion.circle
                      key={item.label}
                      cx="60"
                      cy="60"
                      r="46"
                      fill="none"
                      stroke={stroke}
                      strokeWidth="12"
                      strokeLinecap="round"
                      strokeDasharray={`${length} ${circumference - length}`}
                      initial={{ strokeDashoffset: 0, opacity: 0 }}
                      animate={{ strokeDashoffset: offset, opacity: 1 }}
                      transition={{ duration: 0.8, delay: index * 0.08, ease: "easeOut" }}
                    />
                  );
                })}
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-2xl font-black">{pipelineTotal}</span>
                <span className="text-muted-foreground text-[9px] font-bold tracking-widest uppercase">
                  tracked
                </span>
              </div>
            </div>
            <div className="grid flex-1 grid-cols-2 gap-x-5 gap-y-3">
              {pipeline.map((item) => (
                <div
                  key={item.label}
                  className="flex items-center justify-between gap-2 text-xs"
                >
                  <span className="text-muted-foreground flex items-center gap-2">
                    <span className={`h-2 w-2 rounded-full ${item.tone}`} />
                    {item.label}
                  </span>
                  <span className={`font-black ${item.text}`}>{item.value}</span>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </motion.section>
  );
}

export function DashboardOperationalSummary({
  operationalSummary,
}: {
  operationalSummary: DashboardResource<OperationalSummaryData>;
}) {
  const data = operationalSummary.data;
  const initialLoading = operationalSummary.loading && !data;

  return (
    <motion.section
      {...CARD_ENTER}
      transition={{ duration: 0.45, delay: 0.14 }}
      className="theme-panel min-w-0 rounded-[1.45rem] p-5"
      aria-label="DeepSpace operational summary"
      data-testid="operational-summary"
    >
      <SectionHeader
        eyebrow="DeepSpace operations"
        title="Operational summary"
        chip={initialLoading ? "Loading" : data ? `${data.sample_size} samples` : "Unavailable"}
      />
      {operationalSummary.error ? (
        <div className="mt-3">
          <ResourceError
            message="DeepSpace operational summary could not be loaded."
            onRetry={operationalSummary.reload}
            retryLabel="Retry operational summary"
          />
        </div>
      ) : null}
      {initialLoading ? (
        <div className="mt-4 rounded-xl border border-dashed border-foreground/10 py-8">
          <AverQelLoading size="compact" label="Loading DeepSpace operational summary" />
        </div>
      ) : data ? (
        data.sample_size === 0 ? (
          <div className="mt-4">
            <EmptyState
              icon={Activity}
              title="No DeepSpace usage recorded yet"
              body="Operational metrics will appear after DeepSpace chat turns are recorded. No health status is inferred from an empty sample."
            />
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <MetricTile label="Samples" value={data.sample_size} />
              <MetricTile label="Failure rate" value={formatFailureRate(data.failure_rate)} />
              <MetricTile label="p50 latency" value={formatLatency(data.p50_latency_ms)} />
              <MetricTile label="p95 latency" value={formatLatency(data.p95_latency_ms)} />
            </div>
            {data.providers.length > 0 ? (
              <div className="space-y-1.5">
                <p className="text-muted-foreground text-[10px] font-bold tracking-wider uppercase">
                  Provider breakdown
                </p>
                <div className="space-y-1.5">
                  {data.providers.map((provider) => {
                    const parsed = splitProviderModel(provider.provider);
                    return (
                      <div
                        key={provider.provider}
                        className="border-foreground/5 bg-foreground/[0.02] flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-[11px] dark:border-white/5 dark:bg-white/[0.02]"
                      >
                        <div className="min-w-0">
                          <p className="text-foreground truncate font-bold">{parsed.provider}</p>
                          <p className="text-muted-foreground truncate text-[10px]">
                            {parsed.model}
                          </p>
                        </div>
                        <div className="text-muted-foreground flex flex-wrap items-center gap-3 text-[10px] tabular-nums">
                          <span>{provider.sample_size} samples</span>
                          <span>{formatFailureRate(provider.failure_rate)} failed</span>
                          <span>p50 {formatLatency(provider.p50_latency_ms)}</span>
                          <span>p95 {formatLatency(provider.p95_latency_ms)}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </div>
        )
      ) : null}
    </motion.section>
  );
}

function MetricTile({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="border-foreground/5 bg-foreground/[0.02] rounded-xl border p-3 dark:border-white/5 dark:bg-white/[0.02]">
      <p className="text-muted-foreground text-[9px] font-bold tracking-wider uppercase">
        {label}
      </p>
      <p className="text-foreground mt-1 text-lg font-black tabular-nums">{value}</p>
    </div>
  );
}

export function DashboardCapabilityGrid({
  capabilities,
  storage,
  mcp,
  operationalSummary,
  realtimeStatus,
}: {
  capabilities: DashboardResource<DashboardCapabilities>;
  storage: DashboardResource<boolean>;
  mcp: DashboardResource<MCPConnection[]>;
  operationalSummary: DashboardResource<OperationalSummaryData>;
  realtimeStatus: RealtimeConnectionState;
}) {
  const capabilityData = capabilities.data;
  const capabilitiesInitialLoading = capabilities.loading && !capabilityData;
  const storageInitialLoading = storage.loading && !storage.data;
  const mcpInitialLoading = mcp.loading && !mcp.data;
  const operationalInitialLoading = operationalSummary.loading && !operationalSummary.data;

  const mcpSummary = mcp.data ? summarizeMCPConnections(mcp.data) : null;
  const statusClass = (ready: boolean, attention = false) => {
    if (ready)
      return "border-emerald-600/20 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300";
    if (attention) return "border-amber-600/25 bg-amber-500/10 text-amber-800 dark:text-amber-300";
    return "border-slate-500/20 bg-slate-500/5 text-slate-600 dark:text-slate-400";
  };
  const realtimeReady = realtimeStatus === "connected";

  const capabilityUnavailable = Boolean(capabilities.error && !capabilityData);
  const capabilityChecking = capabilitiesInitialLoading;

  const cards: Array<{
    label: string;
    detail: string;
    value: string;
    ready: boolean;
    attention?: boolean;
    icon: ComponentType<{ size?: number; className?: string }>;
  }> = [
    {
      label: "Realtime gateway",
      detail:
        realtimeStatus === "connected"
          ? "Live events and missed-event replay active"
          : realtimeStatus === "reconnecting"
            ? "Reconnecting and restoring missed events"
            : "Waiting for authenticated event connection",
      value: realtimeStatus === "connected" ? "Live" : realtimeStatus,
      ready: realtimeReady,
      icon: Radio,
    },
    {
      label: "DeepSpace agent",
      detail: operationalSummary.error
        ? "Operational data unavailable"
        : operationalInitialLoading
          ? "Loading operational summary"
          : operationalSummary.data?.sample_size === 0
            ? "Operational endpoint available · no chat usage recorded yet"
            : operationalSummary.data
              ? "Operational summary available for DeepSpace chats"
              : "Operational data unavailable",
      value: operationalSummary.error
        ? "Unavailable"
        : operationalInitialLoading
          ? "Checking"
          : operationalSummary.data
            ? "Ready"
            : "Unavailable",
      ready: Boolean(operationalSummary.data) && !operationalSummary.error,
      icon: BrainCircuit,
    },
    {
      label: "Research tools",
      detail: capabilityUnavailable
        ? "Capability status unavailable"
        : capabilityChecking
          ? "Checking research capability"
          : capabilityData?.research_enabled
            ? capabilityData.browser_renderer_enabled
              ? "Web search, URL reading, and browser fallback enabled"
              : "Web search and URL reading enabled"
            : "Research tools disabled",
      value: capabilityUnavailable
        ? "Unavailable"
        : capabilityChecking
          ? "Checking"
          : capabilityData?.research_enabled
            ? "Ready"
            : "Off",
      ready: capabilityData?.research_enabled === true,
      icon: Globe2,
    },
    {
      label: "Sandbox",
      detail: capabilityUnavailable
        ? "Capability status unavailable"
        : capabilityChecking
          ? "Checking sandbox capability"
          : capabilityData?.sandbox_enabled
            ? "Isolated execution endpoint enabled"
            : "Disabled until isolated executor is deployed",
      value: capabilityUnavailable
        ? "Unavailable"
        : capabilityChecking
          ? "Checking"
          : capabilityData?.sandbox_enabled
            ? "Ready"
            : "Not enabled",
      ready: capabilityData?.sandbox_enabled === true,
      icon: ServerCog,
    },
    {
      label: "Native Aevora voice",
      detail: capabilityData
        ? describeNativeVoiceReadiness(capabilityData)
        : capabilities.error
          ? "Voice capability status unavailable"
          : "Checking native voice capability",
      value: capabilityData
        ? capabilityData.voice_enabled
          ? "Ready"
          : "Not configured"
        : capabilities.error
          ? "Unavailable"
          : "Checking",
      ready: capabilityData?.voice_enabled === true,
      icon: Mic2,
    },
    {
      label: "Storage lifecycle",
      detail: storage.error
        ? "Storage status unavailable"
        : storageInitialLoading
          ? "Checking storage lifecycle"
          : storage.data
            ? "Quota, retention, and archive state available"
            : "Storage status unavailable",
      value: storage.error
        ? "Unavailable"
        : storageInitialLoading
          ? "Checking"
          : storage.data
            ? "Ready"
            : "Unavailable",
      ready: storage.data === true && !storage.error,
      icon: Database,
    },
    {
      label: "MCP connections",
      detail: mcp.error
        ? "MCP status unavailable"
        : mcpInitialLoading
          ? "Checking MCP connections"
          : mcpSummary
            ? mcpSummary.saved === 0
              ? "No MCP servers saved yet"
              : mcpSummary.connected > 0
                ? `${mcpSummary.connected} connected · ${mcpSummary.saved} saved — enabled connected servers are ready`
                : `0 connected · ${mcpSummary.saved} saved — connect or enable a server in MCP Servers`
            : "MCP status unavailable",
      value: mcp.error
        ? "Unavailable"
        : mcpInitialLoading
          ? "Checking"
          : mcpSummary
            ? mcpSummary.connected > 0
              ? "Ready"
              : mcpSummary.saved > 0
                ? "Not connected"
                : "Empty"
            : "Unavailable",
      ready: Boolean(mcpSummary && mcpSummary.connected > 0) && !mcp.error,
      attention: Boolean(mcpSummary && mcpSummary.saved > 0 && mcpSummary.connected === 0),
      icon: Cable,
    },
    {
      label: "Document intelligence",
      detail: capabilityUnavailable
        ? "Capability status unavailable"
        : capabilityChecking
          ? "Checking document intelligence"
          : `OCR ${capabilityData?.ocr_enabled ? "enabled" : "off"} · Vision ${capabilityData?.vision_enabled ? "enabled" : "off"}`,
      value: capabilityUnavailable
        ? "Unavailable"
        : capabilityChecking
          ? "Checking"
          : capabilityData?.ocr_enabled || capabilityData?.vision_enabled
            ? "Ready"
            : "Basic",
      ready: Boolean(capabilityData && (capabilityData.ocr_enabled || capabilityData.vision_enabled)),
      icon: FileSearch,
    },
  ];

  return (
    <motion.section
      {...CARD_ENTER}
      transition={{ duration: 0.45, delay: 0.16 }}
      className="theme-panel relative min-w-0 overflow-hidden rounded-[1.45rem] p-5 sm:p-6"
      aria-label="AverQel capability health"
      data-testid="capability-grid"
    >
      <div className="pointer-events-none absolute -top-24 right-0 h-48 w-48 rounded-full bg-cyan-400/10 blur-3xl" />
      <div className="relative flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-primary text-[10px] font-black tracking-[0.22em] uppercase">
            Capability network
          </p>
          <h2 className="text-foreground mt-1 text-xl font-black tracking-tight">
            Everything connected to your workspace
          </h2>
          <p className="text-muted-foreground mt-1 text-xs leading-5">
            Live readiness signals for the systems behind your daily work.
          </p>
        </div>
        <span
          className={`rounded-lg border px-3 py-1.5 text-[10px] font-black tracking-[0.12em] uppercase ${statusClass(realtimeReady, !realtimeReady)}`}
        >
          {realtimeReady ? "Live monitoring" : "Reconnecting"}
        </span>
      </div>

      {capabilities.error ||
      storage.error ||
      mcp.error ||
      operationalSummary.error ? (
        <div className="relative mt-4 space-y-2">
          {capabilities.error ? (
            <ResourceError
              compact
              message="Capability readiness could not be loaded."
              onRetry={capabilities.reload}
              retryLabel="Retry capabilities"
            />
          ) : null}
          {storage.error ? (
            <ResourceError
              compact
              message="Storage lifecycle status could not be loaded."
              onRetry={storage.reload}
              retryLabel="Retry storage status"
            />
          ) : null}
          {mcp.error ? (
            <ResourceError
              compact
              message="MCP connection details could not be loaded."
              onRetry={mcp.reload}
              retryLabel="Retry MCP connections"
            />
          ) : null}
          {operationalSummary.error ? (
            <ResourceError
              compact
              message="DeepSpace operational status could not be loaded."
              onRetry={operationalSummary.reload}
              retryLabel="Retry DeepSpace status"
            />
          ) : null}
        </div>
      ) : null}

      <div className="relative mt-5 grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="group border-foreground/10 bg-foreground/[0.025] hover:border-primary/25 rounded-xl border p-3.5 transition-colors dark:border-white/8 dark:bg-white/[0.025]"
            >
              <div className="flex items-start justify-between gap-3">
                <span className="theme-accent-pill flex h-8 w-8 items-center justify-center rounded-lg">
                  <Icon size={15} />
                </span>
                <span
                  className={`rounded-lg border px-2 py-1 text-[9px] font-black uppercase ${statusClass(card.ready, card.attention)}`}
                >
                  {card.value}
                </span>
              </div>
              <p className="text-foreground mt-3 text-xs font-bold">{card.label}</p>
              <p className="text-muted-foreground mt-1 min-h-8 text-[10px] leading-4">
                {card.detail}
              </p>
            </div>
          );
        })}
      </div>
    </motion.section>
  );
}

export function DashboardTrends({
  overview,
}: {
  overview: DashboardResource<DashboardOverview>;
}) {
  const data = overview.data;
  const loading = overview.loading && !data;
  const activity = data?.activity_trend ?? [];
  const provider = data?.provider_trend ?? [];
  const activityTotal = activity.reduce((sum, point) => sum + point.documents + point.queries, 0);
  const failures = activity.reduce((sum, point) => sum + point.failures, 0);
  const checks = provider.reduce((sum, point) => sum + point.checks, 0);
  const providerFailures = provider.reduce((sum, point) => sum + point.failures, 0);
  const latestLatency = [...provider].reverse().find((point) => point.average_latency_ms !== null);

  return (
    <motion.section
      {...CARD_ENTER}
      transition={{ duration: 0.45, delay: 0.18 }}
      className="grid gap-4 xl:grid-cols-2"
      aria-label="Workspace trends"
      data-testid="workspace-trends"
    >
      {overview.error ? (
        <div className="xl:col-span-2">
          <ResourceError
            message="Usage and reliability trends could not be loaded."
            onRetry={overview.reload}
            retryLabel="Retry workspace trends"
          />
        </div>
      ) : null}
      <div className="theme-panel rounded-[1.45rem] p-5">
        <SectionHeader
          eyebrow="Last 7 days"
          title="Workspace pulse"
          chip={
            loading ? (
              <AverQelLoading size="inline" label="Loading activity" />
            ) : activityTotal > 0 ? (
              "Live telemetry"
            ) : (
              "No activity yet"
            )
          }
        />
        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs">
          <TrendLegend color="bg-[#0e7490] dark:bg-cyan-400" label="Documents" />
          <TrendLegend color="bg-[#047857] dark:bg-emerald-400" label="Queries" />
          <span className="text-muted-foreground ml-auto">
            {loading ? (
              <AverQelLoading size="inline" label="Loading telemetry" />
            ) : (
              `${activityTotal} actions recorded`
            )}
          </span>
        </div>
        <TrendChart points={activity} loading={loading} />
        <p className="text-muted-foreground/70 mt-2 text-[11px]">
          Counts come from persisted documents and grounded queries in this workspace. A zero state
          means there was no recorded document or query activity during the last seven days.
        </p>
      </div>
      <div className="theme-panel rounded-[1.45rem] p-5">
        <SectionHeader eyebrow="Provider operations" title="Reliability pulse" chip="Last 7 days" />
        <div className="mt-5 grid gap-3 sm:grid-cols-3">
          <PulseStat
            label="Health checks"
            value={
              loading ? (
                <AverQelLoading size="inline" label="Loading provider checks" />
              ) : (
                checks
              )
            }
            detail="Recorded checks"
          />
          <PulseStat
            label="Check failures"
            value={
              loading ? (
                <AverQelLoading size="inline" label="Loading provider failures" />
              ) : (
                providerFailures
              )
            }
            detail={providerFailures ? "Review provider health" : "No failed checks recorded"}
            tone={providerFailures ? "risk" : "healthy"}
          />
          <PulseStat
            label="Latest latency"
            value={
              loading ? (
                <AverQelLoading size="inline" label="Loading provider latency" />
              ) : latestLatency?.average_latency_ms != null ? (
                `${latestLatency.average_latency_ms} ms`
              ) : (
                "Not measured"
              )
            }
            detail="Most recent recorded average"
          />
        </div>
        <div className="border-foreground/5 bg-foreground/[0.02] mt-4 rounded-xl border p-3 text-xs dark:border-white/5 dark:bg-white/[0.02]">
          <div className="flex items-center justify-between">
            <span className="text-muted-foreground">Failures in workspace activity</span>
            <span
              className={
                failures
                  ? "font-bold text-rose-700 dark:text-rose-300"
                  : "font-bold text-emerald-700 dark:text-emerald-300"
              }
            >
              {loading ? (
                <AverQelLoading size="inline" label="Loading failure count" />
              ) : (
                failures
              )}
            </span>
          </div>
          <p className="text-muted-foreground/70 mt-2 text-[11px]">
            Only recorded events are shown. AverQel does not invent a healthy status when no check
            exists.
          </p>
        </div>
      </div>
    </motion.section>
  );
}

function TrendLegend({ color, label }: { color: string; label: string }) {
  return (
    <span className="text-muted-foreground flex items-center gap-2">
      <span className={`h-2 w-2 rounded-full ${color}`} />
      {label}
    </span>
  );
}

function PulseStat({
  label,
  value,
  detail,
  tone = "neutral",
}: {
  label: string;
  value: ReactNode;
  detail: string;
  tone?: "neutral" | "healthy" | "risk";
}) {
  return (
    <div className="border-foreground/5 bg-foreground/[0.02] rounded-xl border p-3 dark:border-white/5 dark:bg-white/[0.02]">
      <p className="text-muted-foreground text-[10px] font-bold tracking-wider uppercase">
        {label}
      </p>
      <p
        className={`mt-2 text-xl font-black ${
          tone === "healthy"
            ? "text-emerald-700 dark:text-emerald-300"
            : tone === "risk"
              ? "text-rose-700 dark:text-rose-300"
              : ""
        }`}
      >
        {value}
      </p>
      <p className="text-muted-foreground/70 mt-1 text-[11px]">{detail}</p>
    </div>
  );
}

function TrendChart({
  points,
  loading,
}: {
  points: DashboardTrendPoint[];
  loading: boolean;
}) {
  const width = 640;
  const height = 150;
  const plotTop = 14;
  const plotBottom = 112;
  const max = Math.max(1, ...points.flatMap((point) => [point.documents, point.queries]));
  const hasActivity = points.some((point) => point.documents > 0 || point.queries > 0);
  const makePath = (key: "documents" | "queries") =>
    points
      .map((point, index) => {
        const x =
          points.length <= 1 ? width / 2 : 8 + (index / (points.length - 1)) * (width - 16);
        const y = plotBottom - (point[key] / max) * (plotBottom - plotTop);
        return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
      })
      .join(" ");

  return (
    <div className="border-foreground/5 mt-3 overflow-hidden rounded-xl border bg-black/10 px-2 py-3 dark:border-white/5">
      {loading || points.length === 0 || !hasActivity ? (
        <div className="flex h-[150px] flex-col items-center justify-center gap-2 text-center">
          {loading ? (
            <AverQelLoading size="compact" label="Loading workspace activity" />
          ) : (
            <span className="text-foreground/70 text-xs font-bold">
              No activity recorded in the last 7 days
            </span>
          )}
          {!loading && (
            <span className="text-muted-foreground max-w-sm text-[11px]">
              Upload a document or run a grounded query to start your workspace pulse.
            </span>
          )}
        </div>
      ) : (
        <>
          <div className="text-muted-foreground mb-1 flex justify-between px-1 text-[9px]">
            <span>Events per day</span>
            <span>Scale: 0–{max}</span>
          </div>
          <svg
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio="none"
            className="block h-[132px] w-full"
            role="img"
            aria-label={`Seven day workspace activity trend, scaled from zero to ${max} events per day`}
          >
            {[0, 0.5, 1].map((fraction) => {
              const y = plotBottom - fraction * (plotBottom - plotTop);
              return (
                <line
                  key={fraction}
                  x1="0"
                  x2={width}
                  y1={y}
                  y2={y}
                  stroke="currentColor"
                  className="text-foreground/10"
                />
              );
            })}
            <motion.path
              d={makePath("documents")}
              fill="none"
              className="dashboard-trend-documents"
              strokeWidth="3"
              strokeLinecap="round"
              initial={{ pathLength: 0 }}
              animate={{ pathLength: 1 }}
              transition={{ duration: 0.9 }}
            />
            <motion.path
              d={makePath("queries")}
              fill="none"
              className="dashboard-trend-queries"
              strokeWidth="3"
              strokeLinecap="round"
              initial={{ pathLength: 0 }}
              animate={{ pathLength: 1 }}
              transition={{ duration: 0.9, delay: 0.1 }}
            />
            {points.map((point, index) => {
              const x =
                points.length <= 1
                  ? width / 2
                  : 8 + (index / (points.length - 1)) * (width - 16);
              return (
                <g key={point.date}>
                  <circle
                    cx={x}
                    cy={plotBottom - (point.documents / max) * (plotBottom - plotTop)}
                    r="3.5"
                    className="dashboard-trend-document-point"
                  />
                  <circle
                    cx={x}
                    cy={plotBottom - (point.queries / max) * (plotBottom - plotTop)}
                    r="3.5"
                    className="dashboard-trend-query-point"
                  />
                </g>
              );
            })}
          </svg>
        </>
      )}
      {!loading && points.length > 0 && hasActivity ? (
        <div className="text-muted-foreground grid grid-cols-7 gap-1 px-1 pt-1 text-center text-[10px]">
          {points.map((point) => (
            <span key={point.date}>{point.date.slice(5)}</span>
          ))}
        </div>
      ) : null}
    </div>
  );
}
