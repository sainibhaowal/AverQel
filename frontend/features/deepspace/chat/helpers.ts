import type { ProviderConfig } from "@/lib/api/providers-api";
import type { OperationalSummary as OperationalSummaryData } from "@/app/dashboard/deepspace/_components/OperationalSummary";
import type { DeepSpaceVoiceState } from "@/app/dashboard/deepspace/_components/VoicePresence";
import { isValidReasoningEffort } from "@/app/dashboard/deepspace/_lib/reasoning-options";

export function isDeepSpaceVoiceState(value: unknown): value is DeepSpaceVoiceState {
  return value === "idle" || value === "listening" || value === "thinking" || value === "speaking";
}

export function customProviderReasoningOptions(provider: ProviderConfig | undefined) {
  if (provider?.provider_type !== "custom") {
    return {
      supportedReasoningEfforts: [] as string[],
      reasoningCapabilitiesKnown: false,
      reasoningToggleOnly: false,
      reasoningAlwaysOn: false,
    };
  }

  const metadata = provider.metadata_json;
  const compatible = metadata.openai_compatible;
  const endpointSettings =
    compatible && typeof compatible === "object" && !Array.isArray(compatible)
      ? (compatible as Record<string, unknown>)
      : {};
  const reasoning =
    endpointSettings.reasoning &&
    typeof endpointSettings.reasoning === "object" &&
    !Array.isArray(endpointSettings.reasoning)
      ? (endpointSettings.reasoning as Record<string, unknown>)
      : {};
  const rootEfforts = metadata.supported_reasoning_efforts;
  const nestedEfforts = reasoning.supported_efforts;
  const configuredEfforts =
    Array.isArray(rootEfforts) && rootEfforts.length > 0 ? rootEfforts : nestedEfforts;
  const supportedReasoningEfforts = Array.isArray(configuredEfforts)
    ? configuredEfforts.filter(isValidReasoningEffort)
    : [];

  return {
    supportedReasoningEfforts,
    // Custom endpoint capability is explicit. An empty list means the
    // endpoint has no advertised reasoning controls; it must not fall back to
    // generic-provider guesses in the composer.
    reasoningCapabilitiesKnown: true,
    reasoningToggleOnly:
      Boolean(reasoning.toggle_parameter) && supportedReasoningEfforts.length === 0,
    reasoningAlwaysOn:
      supportedReasoningEfforts.length > 0 &&
      !Boolean(reasoning.toggle_parameter) &&
      reasoning.effort_off_value === undefined,
  };
}

// The worker normally emits a durable terminal event within a couple of
// seconds of a cancellation request. Do not leave the browser in a perpetual
// active state if that connection or worker has failed after accepting Stop.
export const STOP_RECONCILIATION_GRACE_MS = 8_000;
export const subscribeToHydration = () => () => {};
export const getClientMountedSnapshot = () => true;
export const getServerMountedSnapshot = () => false;

export function readPartialJsonStringValue(input: string, key: string): string | null {
  const keyStart = input.indexOf(`"${key}"`);
  if (keyStart < 0) return null;
  const colon = input.indexOf(":", keyStart + key.length + 2);
  if (colon < 0) return null;
  const openingQuote = input.indexOf('"', colon + 1);
  if (openingQuote < 0) return null;

  let value = "";
  for (let index = openingQuote + 1; index < input.length; index += 1) {
    const character = input[index]!;
    if (character === '"') return value;
    if (character !== "\\") {
      value += character;
      continue;
    }
    const escaped = input[index + 1];
    if (!escaped) break;
    if (escaped === "u") {
      const code = input.slice(index + 2, index + 6);
      if (code.length < 4 || !/^[0-9a-f]{4}$/i.test(code)) break;
      value += String.fromCharCode(Number.parseInt(code, 16));
      index += 5;
      continue;
    }
    const escapes: Record<string, string> = {
      '"': '"',
      "\\": "\\",
      "/": "/",
      b: "\b",
      f: "\f",
      n: "\n",
      r: "\r",
      t: "\t",
    };
    if (!(escaped in escapes)) break;
    value += escapes[escaped]!;
    index += 1;
  }
  return value;
}

export function readWritePreview(input: string): { markdown: string; mode: "replace" | "append" } | null {
  const markdown = readPartialJsonStringValue(input, "markdown");
  if (markdown === null) return null;
  return {
    markdown,
    mode: readPartialJsonStringValue(input, "mode") === "append" ? "append" : "replace",
  };
}
export const buildInitialPrompt = (
  messages: ReadonlyArray<{ content?: string; text?: string }>,
  currentContent?: string,
): string => {
  const wordsSet = new Set<string>([
    "AverQel",
    "DeepSpace",
    "LiveKit",
    "Docker",
    "Next.js",
    "TypeScript",
    "Minio",
    "Postgres",
    "Redis",
    "compose",
    "git",
    "status",
    "workspace",
    "orchestrator",
    "agent",
  ]);

  const recentMessages = messages.slice(-3);
  for (const msg of recentMessages) {
    const text = msg.content || msg.text || "";
    const cleanText = text.replace(/[^\w\s-]/g, " ");
    const words = cleanText.split(/\s+/);
    for (const w of words) {
      if (w.length > 3 && !/^\d+$/.test(w)) {
        wordsSet.add(w);
      }
    }
  }

  if (currentContent) {
    const textSnippet = currentContent.slice(0, 1000);
    const cleanSnippet = textSnippet.replace(/<[^>]*>/g, " ").replace(/[^\w\s-]/g, " ");
    const words = cleanSnippet.split(/\s+/);
    for (const w of words) {
      if (w.length > 3 && !/^\d+$/.test(w) && wordsSet.size < 100) {
        wordsSet.add(w);
      }
    }
  }

  return Array.from(wordsSet).join(" ");
};


export type QueuedTurn = {
  clientRequestId: string;
  regenerateMessageId?: string | null;
  prompt: string;
  priority: number;
  sequence: number;
  status: "queued" | "running" | "cancelling" | "awaiting_user" | "awaiting_approval" | "failed";
  error?: string | null;
};

export type EditingQueuedTurn = {
  clientRequestId: string;
  originalPrompt: string;
};

export type QueueState = {
  paused: boolean;
  reason: string | null;
  failedRequestId: string | null;
  activeRequestId: string | null;
  pausedAt: string | null;
};

export type ProviderOperationalSummary = OperationalSummaryData["providers"][number];

export function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function isFailureRate(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;
}

export function isLatency(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0);
}

export function isProviderOperationalSummary(value: unknown): value is ProviderOperationalSummary {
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

export const EMPTY_PROMPTS = [
  "Help me think through this idea clearly.",
  "Draft a concise message I can send to my team.",
  "Turn these rough thoughts into a cleaner note.",
  "Explain this topic simply, then improve the wording.",
];

export function visualSaveToastId(messageId: string, blockId: string): string {
  return `visual-save:${messageId}:${blockId}`;
}
