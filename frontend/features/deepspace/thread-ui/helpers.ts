import type { DeepSpaceMessage } from "@/app/dashboard/deepspace/_lib/stream";

export type MessageWindow = {
  startIndex: number;
  endIndex: number;
  visibleMessages: DeepSpaceMessage[];
  topSpacerHeight: number;
  bottomSpacerHeight: number;
};

export type MessageLayout = {
  offsets: number[];
  heights: number[];
  totalHeight: number;
};

export const LARGE_THREAD_THRESHOLD = 28;
export const RECENT_MESSAGE_WINDOW = 14;
export const HISTORY_REVEAL_BATCH = 20;
export const VIRTUAL_WINDOW_MIN_MESSAGES = 14;
export const VIRTUAL_WINDOW_OVERSCAN_PX = 1200;
export const EMPTY_RETRYABLE_REQUEST_IDS: ReadonlySet<string> = new Set();
export const ROTATING_PROMPT_BANK = [
  "Turn a rough idea into a clear, practical plan.",
  "Rewrite this message so it sounds concise and confident.",
  "Compare these options and explain the trade-offs.",
  "Help me break this complex task into the next three steps.",
  "Summarize the important points and highlight what is missing.",
  "Review this draft and suggest a stronger structure.",
  "Explain this topic simply, then give me an expert version.",
  "Find the risks in this approach and propose safer alternatives.",
  "Create a focused checklist I can use to finish this work.",
  "Transform these notes into a polished update for my team.",
  "Help me decide what deserves attention first.",
  "Ask the right questions before helping me solve this problem.",
] as const;
export const ROTATING_WELCOME_STATUSES = [
  "READY TO WORK",
  "READY TO STREAM IDEAS",
  "READY TO FIND CLARITY",
  "READY TO SEARCH",
  "READY TO OBSERVE DETAILS",
  "READY TO EXPLORE",
] as const;
export const PROMPT_MOTION_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];
export const PROMPT_MOTION_VARIANTS = [
  {
    cardInitial: { opacity: 0, y: 12, scale: 0.985 },
    cardExit: { opacity: 0, y: -8, scale: 0.99 },
    textInitial: { opacity: 0, y: 5 },
    textExit: { opacity: 0, y: -3 },
  },
  {
    cardInitial: { opacity: 0, x: 11, scale: 0.99 },
    cardExit: { opacity: 0, x: -8, scale: 0.99 },
    textInitial: { opacity: 0, x: 6 },
    textExit: { opacity: 0, x: -4 },
  },
  {
    cardInitial: { opacity: 0, y: -10, scale: 0.99 },
    cardExit: { opacity: 0, y: 7, scale: 0.99 },
    textInitial: { opacity: 0, y: -4 },
    textExit: { opacity: 0, y: 3 },
  },
  {
    cardInitial: { opacity: 0, x: -10, y: 3, scale: 0.99 },
    cardExit: { opacity: 0, x: 8, y: -2, scale: 0.99 },
    textInitial: { opacity: 0, scale: 0.985 },
    textExit: { opacity: 0, scale: 0.99 },
  },
] as const;

export function getPromptMotionVariant(prompt: string, index: number, rotation: number) {
  let hash = Math.imul(rotation + 1, 0x45d9f3b) ^ Math.imul(index + 1, 0x27d4eb2d);
  for (let offset = 0; offset < prompt.length; offset += 1) {
    hash = Math.imul(hash ^ prompt.charCodeAt(offset), 16777619);
  }
  return PROMPT_MOTION_VARIANTS[(hash >>> 0) % PROMPT_MOTION_VARIANTS.length];
}

export function getExecutionErrorHeading(error: NonNullable<DeepSpaceMessage["error"]>): string {
  if (error.category === "request" || error.code === "LLM_REQUEST_REJECTED") {
    return "Request rejected";
  }
  if (error.code === "LLM_RATE_LIMITED") return "Provider rate limit";
  if (error.code === "LLM_PROVIDER_AUTH_REJECTED") return "Provider credentials rejected";
  if (error.code === "LLM_PROVIDER_ACCESS_DENIED") return "Provider access denied";
  if (error.code === "LLM_MODEL_OR_ENDPOINT_NOT_FOUND") return "Model or endpoint not found";
  if (error.code === "LLM_PROVIDER_UNAVAILABLE") return "Provider unavailable";
  if (error.category === "provider" || error.code === "LLM_REQUEST_FAILED") {
    return "Provider error";
  }
  return "System execution error";
}

export function formatUserName(value?: string | null): string {
  const source = (value || "")
    .split("@")[0]
    .replace(/[._-]+/g, " ")
    .trim();
  if (!source) return "there";
  return source
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 3)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
    .join(" ");
}


export function areMessageBubblesEqual(previous: DeepSpaceMessage, next: DeepSpaceMessage): boolean {
  return (
    previous.clientRequestId === next.clientRequestId &&
    previous.id === next.id &&
    previous.role === next.role &&
    previous.content === next.content &&
    previous.rawContent === next.rawContent &&
    previous.createdAt === next.createdAt &&
    previous.status === next.status &&
    previous.thinkingContent === next.thinkingContent &&
    previous.error?.code === next.error?.code &&
    previous.error?.message === next.error?.message &&
    previous.activeVersionId === next.activeVersionId &&
    previous.activeVersionIndex === next.activeVersionIndex &&
    previous.versionCount === next.versionCount &&
    previous.versions === next.versions &&
    previous.isEditing === next.isEditing &&
    previous.draftContent === next.draftContent &&
    previous.metrics === next.metrics &&
    previous.agentSteps === next.agentSteps &&
    previous.timeline === next.timeline &&
    previous.blocks === next.blocks &&
    previous.structured === next.structured &&
    previous.mission === next.mission &&
    previous.compaction === next.compaction &&
    previous.memoryUsed === next.memoryUsed &&
    previous.artifacts === next.artifacts &&
    previous.mediaStatus === next.mediaStatus
  );
}

export function estimateMessageHeight(message: DeepSpaceMessage): number {
  // More accurate height estimation to prevent jumping during virtualization
  const bodyLength =
    (message.content?.length ?? 0) +
    (message.thinkingContent?.length ?? 0) +
    (message.error ? 80 : 0);
  const baseHeight = message.role === "user" ? 100 : 160;
  const lineHeight = message.role === "user" ? 22 : 24;
  const estimatedLines = Math.max(1, Math.ceil(bodyLength / (message.role === "user" ? 95 : 75)));
  const responseMetricsHeight =
    message.metrics?.tokensPerSecond !== undefined ||
    message.metrics?.timeToFirstTokenMs !== undefined
      ? 24
      : 0;
  return baseHeight + estimatedLines * lineHeight + responseMetricsHeight;
}

export function containsVariableHeightMarkup(message: DeepSpaceMessage): boolean {
  const content = `${message.rawContent ?? ""}\n${message.content ?? ""}`;
  return /```|^\s*\|.*\|\s*$|!\[[^\]]*\]\(|<svg\b|<iframe\b/im.test(content);
}

export function buildMessageLayout(messages: DeepSpaceMessage[]): MessageLayout {
  const heights = new Array<number>(messages.length);
  const offsets = new Array<number>(messages.length);
  let runningTop = 0;

  for (let index = 0; index < messages.length; index += 1) {
    const height = estimateMessageHeight(messages[index]);
    heights[index] = height;
    offsets[index] = runningTop;
    runningTop += height;
  }

  return {
    heights,
    offsets,
    totalHeight: runningTop,
  };
}

export function findFirstVisibleIndex(offsets: number[], heights: number[], visibleStart: number): number {
  let low = 0;
  let high = offsets.length - 1;
  let result = offsets.length;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    const messageBottom = offsets[mid] + heights[mid];
    if (messageBottom >= visibleStart) {
      result = mid;
      high = mid - 1;
    } else {
      low = mid + 1;
    }
  }

  return result;
}

export function findFirstInvisibleIndex(
  offsets: number[],
  visibleEnd: number,
  startIndex: number,
): number {
  let low = startIndex;
  let high = offsets.length - 1;
  let result = offsets.length;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    if (offsets[mid] < visibleEnd) {
      low = mid + 1;
    } else {
      result = mid;
      high = mid - 1;
    }
  }

  return result;
}

export function buildWindowedMessages(
  messages: DeepSpaceMessage[],
  scrollMetrics: { scrollTop: number; viewportHeight: number } | null | undefined,
): MessageWindow {
  if (messages.length === 0) {
    return {
      startIndex: 0,
      endIndex: 0,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
      visibleMessages: [],
    };
  }

  if (!scrollMetrics || messages.length <= VIRTUAL_WINDOW_MIN_MESSAGES) {
    return {
      startIndex: 0,
      endIndex: messages.length,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
      visibleMessages: messages,
    };
  }

  const { heights, offsets, totalHeight } = buildMessageLayout(messages);
  const overscan = Math.max(
    VIRTUAL_WINDOW_OVERSCAN_PX,
    Math.round(scrollMetrics.viewportHeight * 1.5),
  );
  const visibleStart = Math.max(0, scrollMetrics.scrollTop - overscan);
  const visibleEnd = Math.min(
    totalHeight,
    scrollMetrics.scrollTop + scrollMetrics.viewportHeight + overscan,
  );

  const startIndex = findFirstVisibleIndex(offsets, heights, visibleStart);
  const endIndex = findFirstInvisibleIndex(offsets, visibleEnd, startIndex);

  if (startIndex >= messages.length) {
    const lastIndex = messages.length - 1;
    return {
      startIndex: lastIndex,
      endIndex: messages.length,
      topSpacerHeight: offsets[lastIndex] ?? 0,
      bottomSpacerHeight: 0,
      visibleMessages: messages.slice(lastIndex),
    };
  }

  if (startIndex === endIndex) {
    const fallbackEnd = Math.min(messages.length, startIndex + 1);
    const lastVisibleIndex = Math.max(0, fallbackEnd - 1);
    return {
      startIndex,
      endIndex: fallbackEnd,
      topSpacerHeight: offsets[startIndex] ?? 0,
      bottomSpacerHeight: Math.max(
        0,
        totalHeight - (offsets[lastVisibleIndex] ?? 0) - (heights[lastVisibleIndex] ?? 0),
      ),
      visibleMessages: messages.slice(startIndex, fallbackEnd),
    };
  }

  const lastVisibleIndex = Math.min(messages.length - 1, endIndex - 1);
  return {
    startIndex,
    endIndex,
    topSpacerHeight: offsets[startIndex] ?? 0,
    bottomSpacerHeight: Math.max(
      0,
      totalHeight - (offsets[lastVisibleIndex] ?? 0) - (heights[lastVisibleIndex] ?? 0),
    ),
    visibleMessages: messages.slice(startIndex, endIndex),
  };
}
