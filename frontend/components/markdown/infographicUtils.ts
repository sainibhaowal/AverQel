import type { StreamInfographicBlock } from "@/app/dashboard/query/_lib/stream-protocol";

export type NormalizedInfographicInput = {
  title: string;
  subtitle: string | null;
  layout: StreamInfographicBlock["layout"];
  direction: StreamInfographicBlock["direction"];
  items: StreamInfographicBlock["items"];
  note: string | null;
};

const VALID_LAYOUTS = new Set<StreamInfographicBlock["layout"]>([
  "steps",
  "timeline",
  "comparison",
  "feature_grid",
  "stats",
]);

function coerceLayout(
  rawLayout: unknown,
  items: StreamInfographicBlock["items"],
): StreamInfographicBlock["layout"] | null {
  if (typeof rawLayout === "string") {
    const normalized = rawLayout.trim().toLowerCase();
    if (VALID_LAYOUTS.has(normalized as StreamInfographicBlock["layout"])) {
      return normalized as StreamInfographicBlock["layout"];
    }
    if (
      normalized === "dashboard" ||
      normalized === "kpi_dashboard" ||
      normalized === "kpis" ||
      normalized === "metrics"
    ) {
      return items.some((item) => item.value !== null && item.value !== undefined)
        ? "stats"
        : "feature_grid";
    }
    if (
      normalized === "flow" ||
      normalized === "pipeline" ||
      normalized === "process" ||
      normalized === "workflow"
    ) {
      return "steps";
    }
    if (normalized === "grid" || normalized === "cards" || normalized === "overview") {
      return "feature_grid";
    }
  }
  return null;
}

function asString(value: unknown): string | null {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : null;
}

function extractFallbackItems(
  payload: Record<string, unknown>,
  readDescription: (item: Record<string, unknown>) => string | null,
  isIcon: (icon: unknown) => boolean,
): StreamInfographicBlock["items"] {
  const candidates =
    (Array.isArray(payload.items) && payload.items) ||
    (Array.isArray(payload.kpi_dashboard) && payload.kpi_dashboard) ||
    (Array.isArray(payload.metrics) && payload.metrics) ||
    (Array.isArray(payload.cards) && payload.cards) ||
    (Array.isArray(payload.sections) && payload.sections) ||
    (Array.isArray(payload.system_flow) && payload.system_flow) ||
    [];

  const parsed = candidates.flatMap((entry): StreamInfographicBlock["items"] => {
    if (typeof entry === "string" && entry.trim()) {
      return [
        {
          title: entry.trim(),
          description: null,
          value: null,
          date: null,
          icon: null,
          image_url: null,
        },
      ];
    }
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) {
      return [];
    }
    const item = entry as Record<string, unknown>;
    const title =
      asString(item.title) ??
      asString(item.metric) ??
      asString(item.name) ??
      asString(item.label) ??
      asString(item.category);
    if (!title) return [];

    const rawValue = item.value ?? item.score ?? item.target ?? item.current;
    const value =
      typeof rawValue === "string" || typeof rawValue === "number"
        ? rawValue
        : null;
    const trend = asString(item.trend);
    const category = asString(item.category);
    const baseDesc = readDescription(item) ?? asString(item.summary);
    const description =
      baseDesc ??
      (category && category !== title
        ? trend
          ? `${category} · ${trend}`
          : category
        : trend);

    return [
      {
        title,
        description: description ?? null,
        value,
        date: asString(item.date),
        icon: isIcon(item.icon)
          ? (item.icon as StreamInfographicBlock["items"][number]["icon"])
          : null,
        image_url: asString(item.image_url),
      },
    ];
  });

  return parsed.slice(0, 8);
}

export function isInfographicJsonPayload(source: string): boolean {
  try {
    const parsed = JSON.parse(source) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return false;
    const hasLayoutWithItems =
      typeof parsed.layout === "string" &&
      (VALID_LAYOUTS.has(parsed.layout.trim().toLowerCase() as StreamInfographicBlock["layout"]) ||
        ["dashboard", "kpi_dashboard", "kpis", "metrics", "flow", "pipeline", "process", "workflow", "grid", "cards", "overview"].includes(
          parsed.layout.trim().toLowerCase(),
        )) &&
      Array.isArray(parsed.items) &&
      parsed.items.length >= 2;
    return (
      typeof parsed.title === "string" &&
      (parsed.type === "infographic" ||
        hasLayoutWithItems ||
        Array.isArray(parsed.kpi_dashboard) ||
        Array.isArray(parsed.system_flow))
    );
  } catch {
    return false;
  }
}

export function normalizeInfographicPayload(
  source: string,
  readDescription: (item: Record<string, unknown>) => string | null,
  isIcon: (icon: unknown) => boolean,
): NormalizedInfographicInput | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    if (!payload || Array.isArray(payload) || typeof payload.title !== "string") {
      return null;
    }

    const items = extractFallbackItems(payload, readDescription, isIcon);
    if (items.length < 2) return null;

    const layout =
      coerceLayout(payload.layout, items) ??
      (payload.type === "infographic"
        ? items.some((item) => item.value !== null)
          ? "stats"
          : "feature_grid"
        : null);

    if (layout === null) return null;
    if (layout === "timeline" && items.some((item) => !item.date?.trim())) {
      return null;
    }

    const finalLayout: StreamInfographicBlock["layout"] =
      layout === "stats" && items.some((item) => item.value == null)
        ? "feature_grid"
        : layout;

    return {
      title: payload.title,
      subtitle: asString(payload.subtitle),
      layout: finalLayout,
      direction:
        payload.direction === "RL" ||
        payload.direction === "TD" ||
        payload.direction === "DT"
          ? payload.direction
          : "LR",
      items,
      note: asString(payload.note),
    };
  } catch {
    return null;
  }
}
