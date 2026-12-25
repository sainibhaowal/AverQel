import { TOOL_LABELS } from "@/app/dashboard/deepspace/_lib/constants";
import type {
  AgentPhase,
  AgentStep,
  ConversationCompactionState,
  DeepSpaceStreamEvent,
  StructuredBlock,
  TimelineStep,
} from "@/app/dashboard/deepspace/_lib/stream";
import { appendStreamingText } from "./agent-step-helpers";

export function nowIso(): string {
  return new Date().toISOString();
}

export function computeStepDurationMs(
  step: Pick<AgentStep, "startedAt" | "completedAt" | "durationMs">,
  completedAt: string,
): number | undefined {
  if (
    typeof step.durationMs === "number" &&
    Number.isFinite(step.durationMs) &&
    step.durationMs >= 0
  ) {
    return step.durationMs;
  }

  const startedAt = Date.parse(step.startedAt);
  const endedAt = Date.parse(completedAt);
  if (!Number.isFinite(startedAt) || !Number.isFinite(endedAt) || endedAt < startedAt) {
    return undefined;
  }

  return Math.max(0, endedAt - startedAt);
}

export function finalizeAgentStep(
  step: AgentStep,
  completedAt: string,
  status: "completed" | "failed",
): AgentStep {
  return {
    ...step,
    status,
    completedAt: step.completedAt ?? completedAt,
    durationMs: computeStepDurationMs(step, step.completedAt ?? completedAt),
  };
}


export function upsertTimelineStep(timeline: TimelineStep[], incoming: TimelineStep): TimelineStep[] {
  // A thinking entry is an ordered stream segment, not one message-wide
  // bucket. Only append to the immediately preceding active segment; a tool,
  // plan, observation, or verification event deliberately starts the next
  // thinking segment so users can see the real execution chain.
  const lastIndex = timeline.length - 1;
  const last = timeline[lastIndex];
  const index =
    incoming.type === "thinking"
      ? last &&
        last.type === "thinking" &&
        last.status === "running" &&
        last.turnIndex === incoming.turnIndex
        ? lastIndex
        : -1
      : timeline.findIndex((step) => {
          if (step.type !== incoming.type) return false;
          if (incoming.type === "tool_call") {
            if (step.toolName && incoming.toolName && step.toolName !== incoming.toolName) {
              return false;
            }
            if (step.toolId && incoming.toolId) {
              return step.toolId === incoming.toolId;
            }
          }
          return (
            step.stepId === incoming.stepId ||
            Boolean(step.toolId && incoming.toolId && step.toolId === incoming.toolId)
          );
        });

  let nextTimeline = [...timeline];

  if (index === -1) {
    // Any non-thinking event closes the preceding thought segment while a
    // tool is prepared or executed. This preserves the visible order without
    // incorrectly ending a running tool when a status update arrives.
    if (incoming.type !== "thinking") {
      nextTimeline = nextTimeline.map((step) =>
        step.type === "thinking" && step.status === "running"
          ? { ...step, status: "completed" as const, completedAt: incoming.startedAt }
          : step,
      );
    }
    return [...nextTimeline, incoming];
  }

  const existing = nextTimeline[index]!;

  nextTimeline[index] = {
    ...existing,
    ...incoming,
    // Keep the React identity stable while a provider streams fragments.
    // Thinking events frequently omit step_id, so `incoming.id` may be a
    // newly generated fallback on every fragment. Replacing the existing id
    // remounts the timeline row, which resets its spinner and scroll state.
    id: existing.id,
    startedAt: existing.startedAt || incoming.startedAt,
    status:
      incoming.status === "running" &&
      (existing.status === "completed" || existing.status === "failed")
        ? existing.status
        : incoming.status,
    toolOutput: incoming.toolOutput
      ? appendStreamingText(existing.toolOutput, incoming.toolOutput)
      : existing.toolOutput,
    // A persisted tool_result often omits arguments. Do not replace the
    // earlier tool_start payload with an empty object during replay.
    toolInput:
      incoming.toolInput && Object.keys(incoming.toolInput).length > 0
        ? incoming.toolInput
        : existing.toolInput,
    toolId: incoming.toolId || existing.toolId,
    toolInputStream: incoming.toolInputStream
      ? appendStreamingText(existing.toolInputStream, incoming.toolInputStream)
      : existing.toolInputStream,
    details:
      incoming.type === "thinking"
        ? appendStreamingText(existing.details, incoming.details ?? "")
        : (incoming.details ?? existing.details),
    durationMs: incoming.durationMs ?? existing.durationMs,
    completedAt: incoming.completedAt ?? existing.completedAt,
    success: incoming.success ?? existing.success,
  };

  return nextTimeline;
}

let timelineFallbackSequence = 0;

export function mapEventToTimelineStep(event: DeepSpaceStreamEvent): TimelineStep | null {
  const data = event.data;
  const turnIndex = typeof data.turn_index === "number" ? data.turn_index : 0;
  // Status/observation events do not all have a backend step id. A monotonic
  // client fallback prevents two adjacent events received in the same
  // millisecond from being merged into one timeline row.
  const stepId = String(
    data.step_id ?? data.stepNumber ?? `${event.event}_${++timelineFallbackSequence}`,
  );
  const phase = (data.phase as AgentPhase) || "exploring";
  const timestamp = String(data.timestamp || new Date().toISOString());

  switch (event.event) {
    case "research_status":
      return {
        id: `research_${stepId}`,
        stepId,
        turnIndex,
        phase: "exploring",
        type: "tool_call",
        title: String(data.message ?? "Web Research"),
        status: data.phase === "fallback" ? "failed" : "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        toolName: "research_status",
        toolOutput: data.quality ? JSON.stringify(data.quality) : undefined,
        success: data.phase !== "fallback",
      };
    case "agent_plan":
      return {
        id: `plan_${stepId}`,
        stepId,
        turnIndex,
        phase: "planning",
        type: "plan",
        title: String(data.title ?? data.message ?? "Strategic Plan"),
        status: "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        details: String(data.plan ?? ""),
      };
    case "tool_start":
    case "tool_delta": {
      const toolName = String(data.tool_name ?? "");
      const title =
        data.message && data.message !== "Execution step started."
          ? String(data.message)
          : toolName
            ? (TOOL_LABELS[toolName] ?? toolName.replace(/_/g, " "))
            : "Executing Tool";
      return {
        id: `tool_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title,
        status: "running",
        startedAt: timestamp,
        toolName,
        toolInput: (data.tool_input as Record<string, unknown>) ?? {},
        toolId: String(data.tool_id ?? ""),
        toolInputStream: event.event === "tool_delta" ? String(data.text ?? "") : undefined,
      };
    }
    case "tool_result": {
      const toolName = String(data.tool_name ?? "");
      const title =
        data.message && data.message !== "Execution step started."
          ? String(data.message)
          : toolName
            ? (TOOL_LABELS[toolName] ?? toolName.replace(/_/g, " "))
            : "Tool Result";
      return {
        id: `tool_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title,
        status: data.success ? "completed" : "failed",
        startedAt: timestamp,
        completedAt: String(data.completed_at || timestamp),
        durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
        toolName,
        toolInput: (data.tool_input as Record<string, unknown>) ?? {},
        toolOutput: String(data.output ?? ""),
        toolId: String(data.tool_id ?? ""),
        success: Boolean(data.success),
      };
    }
    case "thinking":
    case "lane_thinking":
    case "lane_agent_thinking":
    case "agent_thinking":
      return {
        id: `think_${stepId}`,
        stepId,
        turnIndex,
        phase: "thinking",
        type: "thinking",
        title: "Internal Thought",
        status: data.status === "completed" ? "completed" : "running",
        startedAt: timestamp,
        completedAt: data.status === "completed" ? timestamp : undefined,
        details: String(data.text ?? ""),
        durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
      };
    case "model_message":
      return {
        id: `model_message_${stepId}`,
        stepId,
        turnIndex,
        phase: "thinking",
        type: "model_message",
        title: "Model message",
        status: "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        details: String(data.text ?? ""),
        data: { kind: "provisional_model_message" },
      };
    // Observing without a concrete status is omitted; actual tool calls/results
    // have their own auditable timeline events.
    case "agent_status":
    case "observing":
      return null;
    case "permission_request":
    case "ask_user_question":
      return {
        id: `perm_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "permission",
        title: event.event === "ask_user_question" ? "Clarification Needed" : "Clearance Required",
        status: "awaiting_approval",
        startedAt: timestamp,
        toolName: String(data.tool_name ?? ""),
        toolInput: (data.tool_input as Record<string, unknown>) ?? {},
        toolId: String(data.tool_id ?? ""),
        details: String(data.message ?? ""),
        data: event.data,
      };
    case "permission_granted":
    case "permission_denied":
      return {
        id: `perm_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "permission",
        title: event.event === "permission_granted" ? "Approval granted" : "Approval denied",
        status: event.event === "permission_granted" ? "running" : "failed",
        startedAt: timestamp,
        completedAt: event.event === "permission_denied" ? timestamp : undefined,
        toolName: String(data.tool_name ?? ""),
        toolId: String(data.tool_id ?? ""),
        details: String(data.message ?? ""),
        data: event.data,
      };
    case "agent_testing":
    case "agent_verifying":
    case "agent_self_correct":
      return {
        id: `test_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase: "testing",
        type: "testing",
        title:
          event.event === "agent_testing"
            ? "Testing Changes"
            : event.event === "agent_verifying"
              ? "Verifying Fix"
              : "Self-Correcting",
        status:
          event.event === "agent_self_correct"
            ? "failed"
            : typeof data.status === "string" &&
                (data.status === "running" ||
                  data.status === "completed" ||
                  data.status === "failed" ||
                  data.status === "awaiting_approval")
              ? data.status
              : "completed",
        startedAt: timestamp,
        completedAt: String(data.completed_at || timestamp),
        durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
        toolName: String(data.tool_name ?? ""),
        toolOutput: String(data.output ?? ""),
        toolId: String(data.tool_id ?? ""),
        success: Boolean(data.success),
      };
    case "tool_error":
      return {
        id: `tool_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title: "Execution Error",
        status: "failed",
        startedAt: timestamp,
        completedAt: timestamp,
        toolName: String(data.tool_name ?? ""),
        toolOutput: String(data.error ?? "Unknown error"),
        toolId: String(data.tool_id ?? ""),
      };
    case "error":
      const errorCode = String(data.code ?? "");
      const errorCategory = String(data.error_category ?? "");
      const errorTitle =
        errorCode === "LLM_REQUEST_REJECTED" || errorCategory === "request"
          ? "Request rejected"
          : errorCode === "LLM_RATE_LIMITED"
            ? "Provider rate limit"
            : errorCode === "LLM_PROVIDER_AUTH_REJECTED"
              ? "Provider credentials rejected"
              : errorCode === "LLM_PROVIDER_ACCESS_DENIED"
                ? "Provider access denied"
                : errorCode === "LLM_MODEL_OR_ENDPOINT_NOT_FOUND"
                  ? "Model or endpoint not found"
                  : errorCode === "LLM_PROVIDER_UNAVAILABLE"
                    ? "Provider unavailable"
                    : errorCategory === "provider" ||
                        errorCode === "OPENCODE_FREE_TIER_CLIENT_ONLY" ||
                        errorCode === "LLM_REQUEST_FAILED"
                      ? "Provider error"
                      : "DeepSpace error";
      return {
        id: `error_${stepId}`,
        stepId,
        turnIndex,
        phase: "exploring",
        type: "error",
        title: errorTitle,
        status: "failed",
        startedAt: timestamp,
        completedAt: timestamp,
        details: String(data.message ?? data.code ?? "DeepSpace could not complete this step."),
        data: event.data,
      };
    case "done":
      // Stream completion is transport state, not model reasoning or a tool
      // execution. The real final tool call and answer remain visible.
      return null;
    default:
      return null;
  }
}

export function extractThinking(content: string): { text: string; thinking: string } {
  const gemmaMatch = content.match(/<\|channel>thought\n?([\s\S]*?)<channel\|>\n?/);
  if (gemmaMatch) {
    const thinking = gemmaMatch[1]?.trim() ?? "";
    const text = content.replace(gemmaMatch[0], "").trim();
    return { text, thinking };
  }

  let text = "";
  let thinking = "";
  let i = 0;
  let inThink = false;
  const thinkOpen = "<think>";
  const thinkClose = "</think>";

  while (i < content.length) {
    if (!inThink) {
      const start = content.indexOf(thinkOpen, i);
      if (start === -1) {
        text += content.slice(i);
        break;
      }
      text += content.slice(i, start);
      inThink = true;
      i = start + thinkOpen.length;
    } else {
      const end = content.indexOf(thinkClose, i);
      if (end === -1) {
        thinking += content.slice(i);
        break;
      }
      thinking += content.slice(i, end);
      thinking += "\n\n";
      inThink = false;
      i = end + thinkClose.length;
    }
  }
  return { text: text.trim(), thinking: thinking.trim() };
}

export function mergeUniqueBlocks(
  existing: StructuredBlock[],
  incoming: StructuredBlock,
): StructuredBlock[] {
  const index = existing.findIndex(
    (block) => block.id === incoming.id && block.type === incoming.type,
  );
  if (index === -1) {
    return [...existing, incoming];
  }
  const current = existing[index];
  if (JSON.stringify(current) === JSON.stringify(incoming)) {
    return existing;
  }
  const next = [...existing];
  next[index] = incoming;
  return next;
}

export function normalizeIncomingBlock(incoming: StructuredBlock): StructuredBlock {
  if (incoming.type !== "diagram") {
    return incoming;
  }

  return {
    ...incoming,
    diagram_type: incoming.diagram_type ?? "mermaid_flowchart",
    source: incoming.source ?? "mermaid",
    syntax: incoming.syntax ?? "",
    description: incoming.description ?? "",
  };
}
