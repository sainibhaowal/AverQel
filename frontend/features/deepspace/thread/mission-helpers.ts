import type {
  ConversationCompactionState,
  DeepSpaceStreamEvent,
  DurableMissionRuntimeState,
  MissionCanvasEvent,
  MissionCanvasState,
  MissionLaneEvent,
  MissionLaneStatus,
  MissionLaneVisual,
  MissionRuntimeState,
} from "@/app/dashboard/deepspace/_lib/stream";
import { nowIso } from "./timeline-helpers";

export function readStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value
    .map((item) => (typeof item === "string" ? item.trim() : String(item ?? "").trim()))
    .filter(Boolean);
}

export function readMissionStatus(value: unknown): MissionCanvasState["status"] {
  const normalized = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (
    normalized === "planning" ||
    normalized === "running" ||
    normalized === "awaiting_approval" ||
    normalized === "completed" ||
    normalized === "failed" ||
    normalized === "cancelled"
  ) {
    return normalized;
  }
  return "running";
}

export function readLaneStatus(value: unknown): MissionLaneStatus {
  const normalized = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (
    normalized === "planned" ||
    normalized === "running" ||
    normalized === "awaiting_approval" ||
    normalized === "completed" ||
    normalized === "failed" ||
    normalized === "cancelled" ||
    normalized === "blocked"
  ) {
    return normalized;
  }
  return "planned";
}

export function ensureMissionGlobalEvent(
  globalEvents: MissionCanvasEvent[],
  event: MissionCanvasEvent,
): MissionCanvasEvent[] {
  if (
    globalEvents.some(
      (existing) =>
        existing.kind === event.kind &&
        existing.laneId === event.laneId &&
        existing.message === event.message,
    )
  ) {
    return globalEvents;
  }
  return [...globalEvents, event];
}

export function ensureLaneEvent(events: MissionLaneEvent[], event: MissionLaneEvent): MissionLaneEvent[] {
  if (
    events.some(
      (existing) =>
        existing.kind === event.kind &&
        existing.message === event.message &&
        existing.status === event.status,
    )
  ) {
    return events;
  }
  return [...events, event];
}

export function laneLayerRank(laneType: string, metadata?: Record<string, unknown>): number {
  if (laneType === "main_chat") {
    return 0;
  }
  if (laneType === "support" || metadata?.role === "support") {
    return 1;
  }
  if (
    laneType === "research" ||
    laneType === "analysis" ||
    laneType === "planner" ||
    laneType === "file"
  ) {
    return 2;
  }
  if (laneType === "writer" || laneType === "executor") {
    return 3;
  }
  return 4;
}

export function sortMissionLanes(lanes: MissionLaneVisual[]): MissionLaneVisual[] {
  return [...lanes].sort((a, b) => {
    const layerDiff = laneLayerRank(a.laneType, a.metadata) - laneLayerRank(b.laneType, b.metadata);
    if (layerDiff !== 0) {
      return layerDiff;
    }
    if (a.priority !== b.priority) {
      return b.priority - a.priority;
    }
    return a.laneId.localeCompare(b.laneId);
  });
}

export function buildLaneFromBlueprint(blueprint: Record<string, unknown>): MissionLaneVisual | null {
  const laneId = String(blueprint.lane_id ?? blueprint.ref ?? "").trim();
  if (!laneId) {
    return null;
  }
  return {
    laneId,
    laneType: String(blueprint.lane_type ?? "task"),
    title: String(blueprint.title ?? laneId),
    prompt: String(blueprint.prompt ?? ""),
    priority: typeof blueprint.priority === "number" ? blueprint.priority : 0,
    status: readLaneStatus(blueprint.status ?? "planned"),
    dependsOn: readStringList(blueprint.depends_on),
    blockedBy: readStringList(blueprint.blocked_by),
    subagentType:
      blueprint.subagent_type === null || blueprint.subagent_type === undefined
        ? null
        : String(blueprint.subagent_type),
    metadata:
      blueprint.metadata &&
      typeof blueprint.metadata === "object" &&
      !Array.isArray(blueprint.metadata)
        ? (blueprint.metadata as Record<string, unknown>)
        : undefined,
    summary: typeof blueprint.summary === "string" ? blueprint.summary : undefined,
    output: typeof blueprint.output === "string" ? blueprint.output : undefined,
    events: [],
  };
}

export function readMissionRuntimeState(value: unknown): MissionRuntimeState | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return undefined;
  }
  const runtime = value as Record<string, unknown>;
  const diagnostics =
    runtime.diagnostics &&
    typeof runtime.diagnostics === "object" &&
    !Array.isArray(runtime.diagnostics)
      ? (runtime.diagnostics as Record<string, unknown>)
      : null;
  return {
    plannerMode: typeof runtime.planner_mode === "string" ? runtime.planner_mode : undefined,
    plannerValidationStatus:
      typeof runtime.planner_validation_status === "string"
        ? (runtime.planner_validation_status as MissionRuntimeState["plannerValidationStatus"])
        : undefined,
    runtimeHooksState:
      typeof runtime.runtime_hooks_state === "string"
        ? (runtime.runtime_hooks_state as MissionRuntimeState["runtimeHooksState"])
        : undefined,
    subagentProfile:
      typeof runtime.subagent_profile === "string" ? runtime.subagent_profile : undefined,
    subagentProfileClassification:
      typeof runtime.subagent_profile_classification === "string"
        ? (runtime.subagent_profile_classification as MissionRuntimeState["subagentProfileClassification"])
        : undefined,
    diagnostics: diagnostics
      ? {
          planner:
            diagnostics.planner &&
            typeof diagnostics.planner === "object" &&
            !Array.isArray(diagnostics.planner)
              ? {
                  source:
                    typeof (diagnostics.planner as Record<string, unknown>).source === "string"
                      ? String((diagnostics.planner as Record<string, unknown>).source)
                      : undefined,
                  mode:
                    typeof (diagnostics.planner as Record<string, unknown>).mode === "string"
                      ? String((diagnostics.planner as Record<string, unknown>).mode)
                      : undefined,
                  laneCount:
                    typeof (diagnostics.planner as Record<string, unknown>).lane_count === "number"
                      ? Number((diagnostics.planner as Record<string, unknown>).lane_count)
                      : typeof (diagnostics.planner as Record<string, unknown>).laneCount ===
                          "number"
                        ? Number((diagnostics.planner as Record<string, unknown>).laneCount)
                        : undefined,
                  parallelLimit:
                    typeof (diagnostics.planner as Record<string, unknown>).parallel_limit ===
                    "number"
                      ? Number((diagnostics.planner as Record<string, unknown>).parallel_limit)
                      : typeof (diagnostics.planner as Record<string, unknown>).parallelLimit ===
                          "number"
                        ? Number((diagnostics.planner as Record<string, unknown>).parallelLimit)
                        : undefined,
                  gatedActionsDetected:
                    typeof (diagnostics.planner as Record<string, unknown>)
                      .gated_actions_detected === "boolean"
                      ? Boolean(
                          (diagnostics.planner as Record<string, unknown>).gated_actions_detected,
                        )
                      : typeof (diagnostics.planner as Record<string, unknown>)
                            .gatedActionsDetected === "boolean"
                        ? Boolean(
                            (diagnostics.planner as Record<string, unknown>).gatedActionsDetected,
                          )
                        : undefined,
                  dynamicFanout:
                    typeof (diagnostics.planner as Record<string, unknown>).dynamic_fanout ===
                    "number"
                      ? Number((diagnostics.planner as Record<string, unknown>).dynamic_fanout)
                      : typeof (diagnostics.planner as Record<string, unknown>).dynamicFanout ===
                          "number"
                        ? Number((diagnostics.planner as Record<string, unknown>).dynamicFanout)
                        : undefined,
                }
              : undefined,
          hooks:
            diagnostics.hooks &&
            typeof diagnostics.hooks === "object" &&
            !Array.isArray(diagnostics.hooks)
              ? {
                  active:
                    typeof (diagnostics.hooks as Record<string, unknown>).active === "boolean"
                      ? Boolean((diagnostics.hooks as Record<string, unknown>).active)
                      : undefined,
                  counts:
                    (diagnostics.hooks as Record<string, unknown>).counts &&
                    typeof (diagnostics.hooks as Record<string, unknown>).counts === "object" &&
                    !Array.isArray((diagnostics.hooks as Record<string, unknown>).counts)
                      ? ((diagnostics.hooks as Record<string, unknown>).counts as Record<
                          string,
                          number
                        >)
                      : undefined,
                  recent: Array.isArray((diagnostics.hooks as Record<string, unknown>).recent)
                    ? (
                        (diagnostics.hooks as Record<string, unknown>).recent as Array<
                          Record<string, unknown>
                        >
                      ).map((item) => ({
                        phase: typeof item.phase === "string" ? item.phase : undefined,
                        hook: typeof item.hook === "string" ? item.hook : undefined,
                        status: typeof item.status === "string" ? item.status : undefined,
                        changedFields: readStringList(item.changed_fields ?? item.changedFields),
                        toolName:
                          typeof item.tool_name === "string"
                            ? item.tool_name
                            : typeof item.toolName === "string"
                              ? item.toolName
                              : undefined,
                      }))
                    : undefined,
                }
              : undefined,
          policy:
            diagnostics.policy &&
            typeof diagnostics.policy === "object" &&
            !Array.isArray(diagnostics.policy)
              ? {
                  counts:
                    (diagnostics.policy as Record<string, unknown>).counts &&
                    typeof (diagnostics.policy as Record<string, unknown>).counts === "object" &&
                    !Array.isArray((diagnostics.policy as Record<string, unknown>).counts)
                      ? {
                          allow: Number(
                            (
                              (diagnostics.policy as Record<string, unknown>).counts as Record<
                                string,
                                unknown
                              >
                            ).allow ?? 0,
                          ),
                          approval: Number(
                            (
                              (diagnostics.policy as Record<string, unknown>).counts as Record<
                                string,
                                unknown
                              >
                            ).approval ?? 0,
                          ),
                          block: Number(
                            (
                              (diagnostics.policy as Record<string, unknown>).counts as Record<
                                string,
                                unknown
                              >
                            ).block ?? 0,
                          ),
                        }
                      : undefined,
                  recent: Array.isArray((diagnostics.policy as Record<string, unknown>).recent)
                    ? (
                        (diagnostics.policy as Record<string, unknown>).recent as Array<
                          Record<string, unknown>
                        >
                      ).map((item) => ({
                        toolName:
                          typeof item.tool_name === "string"
                            ? item.tool_name
                            : typeof item.toolName === "string"
                              ? item.toolName
                              : undefined,
                        decision: typeof item.decision === "string" ? item.decision : undefined,
                        reason: typeof item.reason === "string" ? item.reason : undefined,
                        tier: typeof item.tier === "number" ? item.tier : undefined,
                        mode: typeof item.mode === "string" ? item.mode : undefined,
                        argKeys: readStringList(item.arg_keys ?? item.argKeys),
                      }))
                    : undefined,
                }
              : undefined,
          memory:
            diagnostics.memory &&
            typeof diagnostics.memory === "object" &&
            !Array.isArray(diagnostics.memory)
              ? {
                  recent: Array.isArray((diagnostics.memory as Record<string, unknown>).recent)
                    ? (
                        (diagnostics.memory as Record<string, unknown>).recent as Array<
                          Record<string, unknown>
                        >
                      ).map((item) => ({
                        kind: typeof item.kind === "string" ? item.kind : undefined,
                        count: typeof item.count === "number" ? item.count : undefined,
                        fastBootstrap:
                          typeof item.fast_bootstrap === "boolean"
                            ? item.fast_bootstrap
                            : typeof item.fastBootstrap === "boolean"
                              ? item.fastBootstrap
                              : undefined,
                      }))
                    : undefined,
                }
              : undefined,
          compaction:
            diagnostics.compaction &&
            typeof diagnostics.compaction === "object" &&
            !Array.isArray(diagnostics.compaction)
              ? {
                  latest:
                    (diagnostics.compaction as Record<string, unknown>).latest &&
                    typeof (diagnostics.compaction as Record<string, unknown>).latest ===
                      "object" &&
                    !Array.isArray((diagnostics.compaction as Record<string, unknown>).latest)
                      ? ((diagnostics.compaction as Record<string, unknown>).latest as Record<
                          string,
                          unknown
                        >)
                      : null,
                  recent: Array.isArray((diagnostics.compaction as Record<string, unknown>).recent)
                    ? ((diagnostics.compaction as Record<string, unknown>).recent as Array<
                        Record<string, unknown>
                      >)
                    : undefined,
                }
              : undefined,
          toolDensity:
            diagnostics.tool_density &&
            typeof diagnostics.tool_density === "object" &&
            !Array.isArray(diagnostics.tool_density)
              ? {
                  started: Number(
                    (diagnostics.tool_density as Record<string, unknown>).started ?? 0,
                  ),
                  completed: Number(
                    (diagnostics.tool_density as Record<string, unknown>).completed ?? 0,
                  ),
                  failed: Number((diagnostics.tool_density as Record<string, unknown>).failed ?? 0),
                  blocked: Number(
                    (diagnostics.tool_density as Record<string, unknown>).blocked ?? 0,
                  ),
                  awaitingApproval: Number(
                    (diagnostics.tool_density as Record<string, unknown>).awaiting_approval ??
                      (diagnostics.tool_density as Record<string, unknown>).awaitingApproval ??
                      0,
                  ),
                }
              : undefined,
        }
      : undefined,
  };
}

export function mergeMissionRuntimeState(
  current: MissionRuntimeState | undefined,
  incoming: MissionRuntimeState | undefined,
): MissionRuntimeState | undefined {
  if (!current) {
    return incoming;
  }
  if (!incoming) {
    return current;
  }
  return {
    plannerMode: incoming.plannerMode ?? current.plannerMode,
    plannerValidationStatus: incoming.plannerValidationStatus ?? current.plannerValidationStatus,
    runtimeHooksState: incoming.runtimeHooksState ?? current.runtimeHooksState,
    subagentProfile: incoming.subagentProfile ?? current.subagentProfile,
    subagentProfileClassification:
      incoming.subagentProfileClassification ?? current.subagentProfileClassification,
    diagnostics: {
      ...(current.diagnostics ?? {}),
      ...(incoming.diagnostics ?? {}),
      planner: {
        ...(current.diagnostics?.planner ?? {}),
        ...(incoming.diagnostics?.planner ?? {}),
      },
      hooks: {
        ...(current.diagnostics?.hooks ?? {}),
        ...(incoming.diagnostics?.hooks ?? {}),
      },
      policy: {
        ...(current.diagnostics?.policy ?? {}),
        ...(incoming.diagnostics?.policy ?? {}),
      },
      memory: {
        ...(current.diagnostics?.memory ?? {}),
        ...(incoming.diagnostics?.memory ?? {}),
      },
      compaction: {
        ...(current.diagnostics?.compaction ?? {}),
        ...(incoming.diagnostics?.compaction ?? {}),
      },
      toolDensity: {
        ...(current.diagnostics?.toolDensity ?? {}),
        ...(incoming.diagnostics?.toolDensity ?? {}),
      },
    },
  };
}

export function readConversationCompactionState(value: unknown): ConversationCompactionState | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const raw = value as Record<string, unknown>;
  const compactedAt =
    typeof raw.compacted_at === "string"
      ? raw.compacted_at
      : typeof raw.compactedAt === "string"
        ? raw.compactedAt
        : "";
  if (!compactedAt) {
    return null;
  }
  return {
    version: typeof raw.version === "number" ? raw.version : 1,
    trigger:
      typeof raw.trigger === "string" && raw.trigger.trim().length > 0 ? raw.trigger : "manual",
    compactedAt,
    anchorMessageId:
      typeof raw.anchor_message_id === "string"
        ? raw.anchor_message_id
        : typeof raw.anchorMessageId === "string"
          ? raw.anchorMessageId
          : null,
    summary: typeof raw.summary === "string" ? raw.summary : "",
    summarizedCount:
      typeof raw.summarized_count === "number"
        ? raw.summarized_count
        : typeof raw.summarizedCount === "number"
          ? raw.summarizedCount
          : 0,
    keptRecentCount:
      typeof raw.kept_recent_count === "number"
        ? raw.kept_recent_count
        : typeof raw.keptRecentCount === "number"
          ? raw.keptRecentCount
          : 0,
    beforeTokens:
      typeof raw.before_tokens === "number"
        ? raw.before_tokens
        : typeof raw.beforeTokens === "number"
          ? raw.beforeTokens
          : 0,
    afterTokens:
      typeof raw.after_tokens === "number"
        ? raw.after_tokens
        : typeof raw.afterTokens === "number"
          ? raw.afterTokens
          : 0,
    savedTokens:
      typeof raw.saved_tokens === "number"
        ? raw.saved_tokens
        : typeof raw.savedTokens === "number"
          ? raw.savedTokens
          : 0,
  };
}

export function upsertMissionLane(
  mission: MissionCanvasState,
  laneId: string,
  updater: (lane: MissionLaneVisual | null) => MissionLaneVisual,
): MissionCanvasState {
  const existingLane = mission.lanes.find((lane) => lane.laneId === laneId) ?? null;
  const nextLane = updater(existingLane);
  const nextLanes = existingLane
    ? mission.lanes.map((lane) => (lane.laneId === laneId ? nextLane : lane))
    : [...mission.lanes, nextLane];
  return {
    ...mission,
    lanes: sortMissionLanes(nextLanes),
  };
}

export function createMissionEvent(
  kind: MissionCanvasEvent["kind"],
  message: string,
  data: Record<string, unknown>,
): MissionCanvasEvent {
  const at = typeof data.timestamp === "string" ? data.timestamp : nowIso();
  return {
    id: `${kind}_${data.mission_id ?? "mission"}_${data.lane_id ?? "global"}_${at}`,
    kind,
    message,
    at,
    laneId: typeof data.lane_id === "string" ? data.lane_id : undefined,
  };
}

export function createLaneEvent(
  kind: MissionLaneEvent["kind"],
  message: string,
  data: Record<string, unknown>,
  status?: MissionLaneStatus,
): MissionLaneEvent {
  const at = typeof data.timestamp === "string" ? data.timestamp : nowIso();
  return {
    id: `${kind}_${data.lane_id ?? "lane"}_${at}_${message.slice(0, 24)}`,
    kind,
    message,
    at,
    status,
    toolName: typeof data.tool_name === "string" ? data.tool_name : undefined,
  };
}

export function updateDurableMissionRuntime(
  current: DurableMissionRuntimeState | undefined,
  event: DeepSpaceStreamEvent,
): DurableMissionRuntimeState | undefined {
  const data = event.data;
  const durableEventType =
    typeof data.durable_event_type === "string" ? data.durable_event_type : "";
  const runId = typeof data.durable_run_id === "string" ? data.durable_run_id : current?.runId;
  if (!runId && !current) return undefined;
  const sequence = typeof data.sequence === "number" ? data.sequence : (current?.lastSequence ?? 0);
  const transportState =
    typeof data.durable_transport_state === "string" ? data.durable_transport_state : "connected";
  const approvalDelta =
    durableEventType === "approval_requested" || durableEventType === "run_paused_for_approval"
      ? 1
      : durableEventType === "approval_resolved"
        ? -1
        : 0;
  return {
    runId: runId ?? "",
    status:
      typeof data.status === "string"
        ? data.status
        : durableEventType === "run_completed"
          ? "completed"
          : durableEventType === "run_failed"
            ? "failed"
            : durableEventType === "run_cancelled"
              ? "cancelled"
              : current?.status,
    lastSequence: Math.max(current?.lastSequence ?? 0, sequence),
    checkpointSequence:
      typeof data.checkpoint_sequence === "number"
        ? Math.max(current?.checkpointSequence ?? 0, data.checkpoint_sequence)
        : current?.checkpointSequence,
    continuationEpoch:
      typeof data.continuation_epoch === "number"
        ? Math.max(current?.continuationEpoch ?? 0, data.continuation_epoch)
        : current?.continuationEpoch,
    recoveryCount:
      typeof data.recovery_count === "number"
        ? Math.max(current?.recoveryCount ?? 0, data.recovery_count)
        : current?.recoveryCount,
    pendingApprovals: Math.max(0, (current?.pendingApprovals ?? 0) + approvalDelta),
    reconnectState:
      transportState === "reconnecting" || transportState === "interrupted"
        ? transportState
        : "connected",
    budgetUsage:
      data.budget_usage && typeof data.budget_usage === "object"
        ? (data.budget_usage as Record<string, number>)
        : current?.budgetUsage,
    budgetLimits:
      data.budget_limits && typeof data.budget_limits === "object"
        ? (data.budget_limits as Record<string, number>)
        : current?.budgetLimits,
    supervisorDecision:
      typeof data.supervisor_decision === "string"
        ? data.supervisor_decision
        : current?.supervisorDecision,
    replayReadOnly: true,
  };
}

export function updateMissionCanvas(
  mission: MissionCanvasState | null | undefined,
  event: DeepSpaceStreamEvent,
): MissionCanvasState | null | undefined {
  const data = event.data;

  if (event.event === "mission_start") {
    const startedAt = typeof data.started_at === "string" ? data.started_at : nowIso();
    return {
      missionId: String(data.mission_id ?? ""),
      objective: String(data.objective ?? ""),
      status: "planning",
      phase: "planning",
      executionMode: typeof data.execution_mode === "string" ? data.execution_mode : undefined,
      plannerSource: typeof data.planner_source === "string" ? data.planner_source : undefined,
      summary: "Mission initializing.",
      startedAt,
      lastUpdatedAt: startedAt,
      runtimeState: readMissionRuntimeState(data.runtime_state),
      durableRuntime:
        typeof data.durable_run_id === "string"
          ? {
              runId: data.durable_run_id,
              status: typeof data.status === "string" ? data.status : "planning",
              lastSequence: typeof data.sequence === "number" ? data.sequence : 0,
              reconnectState: "connected",
              replayReadOnly: true,
            }
          : undefined,
      approvalQueue: [],
      lanes: [],
      globalEvents: [
        createMissionEvent("mission_start", String(data.objective ?? "Mission started."), data),
      ],
    };
  }

  if (!mission) {
    return mission;
  }

  const stamp = typeof data.timestamp === "string" ? data.timestamp : nowIso();
  const nextBase: MissionCanvasState = {
    ...mission,
    lastUpdatedAt: stamp,
    durableRuntime: updateDurableMissionRuntime(mission.durableRuntime, event),
  };

  if (event.event === "mission_planning") {
    return {
      ...nextBase,
      status: readMissionStatus(data.status ?? "planning"),
      phase: "planning",
      summary: String(data.message ?? "Building mission plan."),
      executionMode:
        typeof data.execution_mode === "string" ? data.execution_mode : nextBase.executionMode,
      runtimeState: mergeMissionRuntimeState(
        nextBase.runtimeState,
        readMissionRuntimeState(data.runtime_state),
      ),
      globalEvents: ensureMissionGlobalEvent(
        nextBase.globalEvents,
        createMissionEvent(
          "mission_planning",
          String(data.message ?? "Building mission plan."),
          data,
        ),
      ),
    };
  }

  if (event.event === "mission_plan") {
    const rawPlan =
      data.plan && typeof data.plan === "object" && !Array.isArray(data.plan)
        ? (data.plan as Record<string, unknown>)
        : {};
    const planLanes = Array.isArray(rawPlan.lanes)
      ? rawPlan.lanes
          .map((lane) =>
            lane && typeof lane === "object"
              ? buildLaneFromBlueprint(lane as Record<string, unknown>)
              : null,
          )
          .filter((lane): lane is MissionLaneVisual => lane !== null)
      : nextBase.lanes;
    return {
      ...nextBase,
      status: "running",
      phase: "graph_ready",
      plannerSource:
        typeof data.planner_source === "string"
          ? data.planner_source
          : typeof rawPlan.planner_source === "string"
            ? rawPlan.planner_source
            : nextBase.plannerSource,
      summary: typeof rawPlan.summary === "string" ? rawPlan.summary : "Mission plan materialized.",
      signals:
        rawPlan.signals && typeof rawPlan.signals === "object"
          ? (rawPlan.signals as Record<string, unknown>)
          : nextBase.signals,
      runtimeState: mergeMissionRuntimeState(
        nextBase.runtimeState,
        readMissionRuntimeState(data.runtime_state ?? rawPlan.runtime_state),
      ),
      approvalQueue: Array.isArray(rawPlan.approval_queue)
        ? (rawPlan.approval_queue as Array<Record<string, unknown>>)
        : nextBase.approvalQueue,
      graph:
        rawPlan.graph && typeof rawPlan.graph === "object"
          ? (rawPlan.graph as MissionCanvasState["graph"])
          : nextBase.graph,
      lanes: sortMissionLanes(planLanes),
      globalEvents: ensureMissionGlobalEvent(
        nextBase.globalEvents,
        createMissionEvent(
          "mission_plan",
          typeof rawPlan.summary === "string" ? rawPlan.summary : "Mission plan created.",
          data,
        ),
      ),
    };
  }

  if (event.event === "mission_graph") {
    return {
      ...nextBase,
      phase: "executing",
      graph:
        data.graph && typeof data.graph === "object"
          ? (data.graph as MissionCanvasState["graph"])
          : nextBase.graph,
      signals:
        data.signals && typeof data.signals === "object"
          ? (data.signals as Record<string, unknown>)
          : nextBase.signals,
      runtimeState: mergeMissionRuntimeState(
        nextBase.runtimeState,
        readMissionRuntimeState(data.runtime_state),
      ),
      globalEvents: ensureMissionGlobalEvent(
        nextBase.globalEvents,
        createMissionEvent("mission_graph", "Mission graph published.", data),
      ),
    };
  }

  if (event.event === "mission_summary") {
    return {
      ...nextBase,
      status: readMissionStatus(data.status ?? nextBase.status),
      phase:
        data.status === "cancelled"
          ? "cancelled"
          : data.status === "failed"
            ? "failed"
            : data.status === "completed"
              ? "completed"
              : nextBase.phase,
      summary: String(data.summary ?? data.message ?? nextBase.summary ?? ""),
      runtimeState: mergeMissionRuntimeState(
        nextBase.runtimeState,
        readMissionRuntimeState(data.runtime_state),
      ),
      globalEvents: ensureMissionGlobalEvent(
        nextBase.globalEvents,
        createMissionEvent(
          "mission_summary",
          String(data.summary ?? data.message ?? "Mission summary updated."),
          data,
        ),
      ),
    };
  }

  if (event.event === "mission_done") {
    return {
      ...nextBase,
      status: readMissionStatus(data.status ?? "completed"),
      phase:
        data.status === "cancelled"
          ? "cancelled"
          : data.status === "failed"
            ? "failed"
            : "completed",
      completedAt: stamp,
      summary: String(data.summary ?? nextBase.summary ?? "Mission complete."),
      runtimeState: mergeMissionRuntimeState(
        nextBase.runtimeState,
        readMissionRuntimeState(data.runtime_state),
      ),
      globalEvents: ensureMissionGlobalEvent(
        nextBase.globalEvents,
        createMissionEvent(
          "mission_done",
          String(data.summary ?? data.message ?? "Mission complete."),
          data,
        ),
      ),
    };
  }

  if (event.event === "approval_request") {
    const laneId = String(data.lane_id ?? "");
    const updatedMission = laneId
      ? upsertMissionLane(nextBase, laneId, (lane) => {
          const baseLane =
            lane ??
            ({
              laneId,
              laneType: String(data.lane_type ?? "task"),
              title: String(data.lane_type ?? laneId),
              prompt: "",
              priority: 0,
              status: "awaiting_approval" as MissionLaneStatus,
              dependsOn: [],
              blockedBy: [],
              events: [],
            } satisfies MissionLaneVisual);
          return {
            ...baseLane,
            status: "awaiting_approval",
            events: ensureLaneEvent(
              baseLane.events,
              createLaneEvent(
                "approval_request",
                String(data.message ?? "Approval required."),
                data,
                "awaiting_approval",
              ),
            ),
          };
        })
      : nextBase;
    return {
      ...updatedMission,
      status: "awaiting_approval",
      phase: "awaiting_approval",
      approvalQueue: [
        ...((updatedMission.approvalQueue ?? []).filter(
          (item) => String(item.lane_id ?? "") !== laneId,
        ) as Array<Record<string, unknown>>),
        data,
      ],
      globalEvents: ensureMissionGlobalEvent(
        updatedMission.globalEvents,
        createMissionEvent("approval_request", String(data.message ?? "Approval required."), data),
      ),
    };
  }

  const laneId = String(data.lane_id ?? "");
  if (!laneId) {
    return nextBase;
  }

  const currentStatus = (() => {
    switch (event.event) {
      case "lane_start":
      case "lane_delta":
      case "lane_thinking":
      case "lane_agent_thinking":
      case "lane_step_summary":
      case "lane_observation":
        return "running" as const;
      case "lane_result":
        return readLaneStatus(data.status ?? "completed");
      case "lane_error":
        return "failed" as const;
      case "lane_blocked":
        return "blocked" as const;
      default:
        return "planned" as const;
    }
  })();

  return upsertMissionLane(nextBase, laneId, (lane) => {
    const baseLane =
      lane ??
      ({
        laneId,
        laneType: String(data.lane_type ?? "task"),
        title: String(data.title ?? laneId),
        prompt: String(data.prompt ?? ""),
        priority: 0,
        status: currentStatus,
        dependsOn: [],
        blockedBy: [],
        subagentType: typeof data.subagent_type === "string" ? data.subagent_type : null,
        events: [],
      } satisfies MissionLaneVisual);

    const message =
      String(
        data.message ??
          data.summary ??
          data.output ??
          data.text ??
          data.error ??
          `${baseLane.title} updated.`,
      ).trim() || `${baseLane.title} updated.`;

    return {
      ...baseLane,
      laneType: String(data.lane_type ?? baseLane.laneType),
      title: String(data.title ?? baseLane.title),
      prompt: String(data.prompt ?? baseLane.prompt),
      subagentType:
        data.subagent_type === undefined
          ? typeof (data.metadata as Record<string, unknown> | undefined)
              ?.resolved_subagent_type === "string"
            ? String((data.metadata as Record<string, unknown>).resolved_subagent_type)
            : baseLane.subagentType
          : data.subagent_type === null
            ? null
            : String(data.subagent_type),
      metadata:
        data.metadata && typeof data.metadata === "object" && !Array.isArray(data.metadata)
          ? {
              ...(baseLane.metadata ?? {}),
              ...(data.metadata as Record<string, unknown>),
            }
          : baseLane.metadata,
      status: currentStatus,
      summary:
        typeof data.summary === "string" && data.summary.trim()
          ? data.summary
          : event.event === "lane_result"
            ? message
            : baseLane.summary,
      output: typeof data.output === "string" && data.output.trim() ? data.output : baseLane.output,
      latestText:
        typeof data.text === "string" && data.text.trim()
          ? data.text
          : typeof data.message === "string" && data.message.trim()
            ? data.message
            : baseLane.latestText,
      error:
        typeof data.error === "string" && data.error.trim()
          ? data.error
          : event.event === "lane_error"
            ? message
            : baseLane.error,
      startedAt: event.event === "lane_start" ? stamp : (baseLane.startedAt ?? stamp),
      completedAt:
        event.event === "lane_result" ||
        event.event === "lane_error" ||
        event.event === "lane_blocked"
          ? stamp
          : baseLane.completedAt,
      events: ensureLaneEvent(
        baseLane.events,
        createLaneEvent(event.event as MissionLaneEvent["kind"], message, data, currentStatus),
      ),
    };
  });
}
