export type OperationalSummaryData = {
  sample_size: number;
  failure_rate: number;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
  providers: Array<{
    provider: string;
    sample_size: number;
    failure_rate: number;
    p50_latency_ms: number | null;
    p95_latency_ms: number | null;
  }>;
};

type ProviderOperationalSummary = OperationalSummaryData["providers"][number];

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isFailureRate(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;
}

function isLatency(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0);
}

function isProviderOperationalSummary(value: unknown): value is ProviderOperationalSummary {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const metric = value as Record<string, unknown>;
  return (
    typeof metric.provider === "string" &&
    metric.provider.length > 0 &&
    isNonNegativeInteger(metric.sample_size) &&
    isFailureRate(metric.failure_rate) &&
    isLatency(metric.p50_latency_ms) &&
    isLatency(metric.p95_latency_ms)
  );
}

export function parseOperationalSummary(value: unknown): OperationalSummaryData | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const summary = value as Record<string, unknown>;
  if (
    !isNonNegativeInteger(summary.sample_size) ||
    !isFailureRate(summary.failure_rate) ||
    !isLatency(summary.p50_latency_ms) ||
    !isLatency(summary.p95_latency_ms) ||
    !Array.isArray(summary.providers)
  ) {
    return null;
  }
  const providers = summary.providers;
  if (!providers.every(isProviderOperationalSummary)) return null;
  return {
    sample_size: summary.sample_size,
    failure_rate: summary.failure_rate,
    p50_latency_ms: summary.p50_latency_ms,
    p95_latency_ms: summary.p95_latency_ms,
    providers,
  };
}

export function formatFailureRate(rate: number): string {
  if (!Number.isFinite(rate)) return "—";
  return new Intl.NumberFormat(undefined, {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(Math.min(1, Math.max(0, rate)));
}

export function formatLatency(latency: number | null): string {
  return latency === null || !Number.isFinite(latency) ? "—" : `${Math.round(latency)} ms`;
}

export function splitProviderModel(value: string): { provider: string; model: string } {
  const separator = value.indexOf(":");
  if (separator < 0) return { provider: value || "Unknown provider", model: "Unknown model" };
  return {
    provider: value.slice(0, separator) || "Unknown provider",
    model: value.slice(separator + 1) || "Unknown model",
  };
}
