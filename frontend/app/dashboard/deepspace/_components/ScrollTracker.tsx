"use client";

import { useEffect, useMemo, useState } from "react";

import type {
  DeepSpaceHistoryVersion,
  DeepSpaceMessage,
  StructuredBlock,
} from "../_lib/stream";

interface ScrollTrackerProps {
  messages: DeepSpaceMessage[];
  scrollContainerRef: React.RefObject<HTMLDivElement | null>;
  onInsertActiveAnswer?: (content: string) => void;
  disabled?: boolean;
}

function getVersionContent(version: DeepSpaceHistoryVersion | null | undefined): string {
  return version?.content || "";
}

function resolveFocusedAssistantMessage(
  messages: DeepSpaceMessage[],
  activeMessageId: string | null,
): DeepSpaceMessage | null {
  if (!activeMessageId) return null;

  let message = messages.find((item) => item.id === activeMessageId) ?? null;
  if (message?.role === "user") {
    const index = messages.findIndex((item) => item.id === message?.id);
    message = index >= 0 && messages[index + 1]?.role === "assistant" ? messages[index + 1] : null;
  }

  return message?.role === "assistant" ? message : null;
}

function appendStructuredBlocks(content: string, blocks: StructuredBlock[] | undefined): string {
  const fence = String.fromCharCode(96).repeat(3);
  let result = content;

  for (const block of blocks ?? []) {
    if (block.type === "chart" && !result.includes(fence + "chart")) {
      result +=
        "\n\n" +
        fence +
        "chart\n" +
        JSON.stringify(
          {
            title: block.title || "Chart Data",
            chart_type: block.chart_type,
            series: block.series,
            x_key: block.x_key,
            y_key: block.y_key,
            z_key: block.z_key,
          },
          null,
          2,
        ) +
        "\n" +
        fence +
        "\n";
    }

    if (block.type === "diagram" && block.syntax && !result.includes(block.syntax.trim())) {
      result += "\n\n" + fence + "mermaid\n" + block.syntax + "\n" + fence + "\n";
    }

    if (block.type === "table" && block.headers?.length && !result.includes(block.headers[0])) {
      result += "\n\n### " + (block.title || "Table Data") + "\n\n";
      result += "| " + block.headers.join(" | ") + " |\n";
      result += "| " + block.headers.map(() => "---").join(" | ") + " |\n";
      result += block.rows.map((row) => "| " + row.join(" | ") + " |").join("\n");
      result += "\n";
    }

    if (
      block.type === "card" &&
      (block.layout === "feature" || block.layout === "place") &&
      !result.includes(fence + "card")
    ) {
      const payload = Object.fromEntries(Object.entries(block).filter(([key]) => key !== "type"));
      result += "\n\n" + fence + "card\n" + JSON.stringify(payload, null, 2) + "\n" + fence + "\n";
      continue;
    }

    if (block.type === "card" && block.content && !result.includes(block.content.trim())) {
      result +=
        "\n\n### " + (block.title || "Information card") + "\n\n" + block.content.trim() + "\n";
    }

    if (block.type === "infographic" && !result.includes(fence + "infographic")) {
      const payload = Object.fromEntries(Object.entries(block).filter(([key]) => key !== "type"));
      result +=
        "\n\n" + fence + "infographic\n" + JSON.stringify(payload, null, 2) + "\n" + fence + "\n";
    }
  }

  return result;
}

function buildActiveAnswerContent(message: DeepSpaceMessage): string {
  const activeVersion = message.versions?.find((version) => version.id === message.activeVersionId);
  return appendStructuredBlocks(
    getVersionContent(activeVersion) || message.rawContent || message.content || "",
    message.blocks,
  );
}

export default function ScrollTracker({
  messages,
  scrollContainerRef,
  onInsertActiveAnswer,
  disabled = false,
}: ScrollTrackerProps) {
  const [activeMessageId, setActiveMessageId] = useState<string | null>(null);
  const [tooltipMessageId, setTooltipMessageId] = useState<string | null>(null);
  const [mountedMessageIds, setMountedMessageIds] = useState<Set<string>>(() => new Set());

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;

    const observer =
      typeof IntersectionObserver === "undefined"
        ? null
        : new IntersectionObserver(
            (entries) => {
              const rootRect = container.getBoundingClientRect();
              const readingLine = rootRect.top + (container.clientHeight || rootRect.height) * 0.3;
              let bestId: string | null = null;
              let bestDistance = Number.POSITIVE_INFINITY;
              for (const entry of entries) {
                if (!entry.isIntersecting) continue;
                const id = entry.target.getAttribute("data-message-id");
                if (!id) continue;
                const distance = Math.abs(
                  entry.boundingClientRect.top + entry.boundingClientRect.height / 2 - readingLine,
                );
                if (distance < bestDistance) {
                  bestDistance = distance;
                  bestId = id;
                }
              }
              if (bestId) {
                setActiveMessageId((current) => (current === bestId ? current : bestId));
              }
            },
            {
              root: container,
              rootMargin: "-28% 0px -64% 0px",
              threshold: [0, 0.25, 0.75, 1],
            },
          );

    const syncMountedMessageIds = () => {
      const next = new Set<string>();
      container.querySelectorAll("[data-message-id]").forEach((element) => {
        const id = element.getAttribute("data-message-id");
        if (id) next.add(id);
      });
      setMountedMessageIds((prev) => {
        if (prev.size === next.size && Array.from(prev).every((id) => next.has(id))) {
          return prev;
        }
        return next;
      });
    };

    const observeMessageNodes = (node: Node) => {
      if (!(node instanceof Element)) return;
      if (node.matches("[data-message-id]")) observer?.observe(node);
      node.querySelectorAll("[data-message-id]").forEach((element) => observer?.observe(element));
    };
    syncMountedMessageIds();
    container
      .querySelectorAll("[data-message-id]")
      .forEach((element) => observer?.observe(element));
    const mutationObserver = new MutationObserver((records) => {
      let changed = false;
      for (const record of records) {
        if (record.addedNodes.length > 0 || record.removedNodes.length > 0) {
          changed = true;
        }
        record.addedNodes.forEach(observeMessageNodes);
        record.removedNodes.forEach((node) => {
          if (!(node instanceof Element)) return;
          if (node.matches("[data-message-id]")) observer?.unobserve(node);
          node
            .querySelectorAll("[data-message-id]")
            .forEach((element) => observer?.unobserve(element));
        });
      }
      if (changed) {
        syncMountedMessageIds();
      }
    });
    mutationObserver.observe(container, { childList: true, subtree: true });

    return () => {
      observer?.disconnect();
      mutationObserver.disconnect();
    };
  }, [scrollContainerRef]);

  const { collapsedOlderCount, trackerMessages, trackerStartIndex } = useMemo(() => {
    if (mountedMessageIds.size === 0) {
      return {
        collapsedOlderCount: 0,
        trackerMessages: messages,
        trackerStartIndex: 0,
      };
    }

    const firstMountedIndex = messages.findIndex((message) => mountedMessageIds.has(message.id));
    if (firstMountedIndex <= 0) {
      return {
        collapsedOlderCount: 0,
        trackerMessages: messages,
        trackerStartIndex: 0,
      };
    }

    return {
      collapsedOlderCount: firstMountedIndex,
      trackerMessages: messages.slice(firstMountedIndex),
      trackerStartIndex: firstMountedIndex,
    };
  }, [messages, mountedMessageIds]);

  const effectiveActiveId =
    activeMessageId && trackerMessages.some((message) => message.id === activeMessageId)
      ? activeMessageId
      : (trackerMessages[trackerMessages.length - 1]?.id ?? null);
  const activeTrackerIndex = trackerMessages.findIndex(
    (message) => message.id === effectiveActiveId,
  );
  const olderMessagesBeforeActive = Math.max(0, activeTrackerIndex - 6);
  const trackerMessageGroups = useMemo(() => {
    const groups: Array<{ startIndex: number; messages: DeepSpaceMessage[] }> = [];
    for (let startIndex = 0; startIndex < trackerMessages.length; startIndex += 8) {
      groups.push({
        startIndex,
        messages: trackerMessages.slice(startIndex, startIndex + 8),
      });
    }
    return groups;
  }, [trackerMessages]);
  const focusedAssistantMessage = useMemo(
    () => resolveFocusedAssistantMessage(messages, effectiveActiveId),
    [effectiveActiveId, messages],
  );

  useEffect(() => {
    if (!tooltipMessageId) return;
    const timeout = window.setTimeout(() => setTooltipMessageId(null), 1400);
    return () => window.clearTimeout(timeout);
  }, [tooltipMessageId]);

  if (messages.length === 0) return null;

  const jumpToMessage = (messageId: string) => {
    const container = scrollContainerRef.current;
    const target = container?.querySelector<HTMLElement>('[data-message-id="' + messageId + '"]');
    if (!target) return false;

    target.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    setActiveMessageId(messageId);
    setTooltipMessageId(messageId);
    return true;
  };

  const revealMessageGroup = (group: (typeof trackerMessageGroups)[number]) => {
    const target = group.messages[Math.floor(group.messages.length / 2)];
    if (!target) return;

    if (!jumpToMessage(target.id)) {
      scrollContainerRef.current?.scrollTo({ top: 0, behavior: "smooth" });
      setActiveMessageId(target.id);
      setTooltipMessageId(target.id);
    }
  };

  return (
    <div
      aria-hidden={disabled}
      inert={disabled}
      className={`deepspace-scroll-tracker absolute top-20 right-2 bottom-48 z-20 flex min-h-0 flex-col items-center gap-2.5 p-0 transition-opacity duration-200 ${disabled ? "pointer-events-none opacity-45" : "pointer-events-auto opacity-100"}`}
    >
      <div
        aria-label="DeepSpace message navigation"
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-1 py-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        <div className="relative flex min-h-full flex-col items-center gap-0 py-0.5">
          {collapsedOlderCount > 0 ? (
            <div className="group relative z-10 flex items-center justify-end">
              <button
                type="button"
                onClick={() => {
                  scrollContainerRef.current?.scrollTo({ top: 0, behavior: "smooth" });
                  setTooltipMessageId("__collapsed_older__");
                }}
                onMouseEnter={() => setTooltipMessageId("__collapsed_older__")}
                onFocus={() => setTooltipMessageId("__collapsed_older__")}
                aria-label={`${collapsedOlderCount} older messages collapsed; click to show`}
                className="flex h-6 w-6 cursor-pointer items-center justify-center rounded-full focus:ring-2 focus:ring-cyan-300/55 focus:outline-none"
              >
                <span className="deepspace-message-capsule block h-2.5 w-1 rounded-full transition-colors duration-200 group-hover:bg-emerald-400" />
              </button>
              <div
                className={[
                  "deepspace-message-tooltip pointer-events-none absolute right-full mr-3 max-w-[14rem] truncate rounded-xl border px-3 py-1 text-[11px] leading-4 font-medium text-white shadow-[0_14px_30px_rgba(0,0,0,0.4)] backdrop-blur-xl transition-all duration-200",
                  tooltipMessageId === "__collapsed_older__"
                    ? "translate-x-0 border-white/15 bg-[#121722]/95 opacity-100"
                    : "translate-x-1 border-white/8 bg-[#121722]/85 opacity-0",
                ].join(" ")}
              >
                {collapsedOlderCount} older {collapsedOlderCount === 1 ? "message" : "messages"}{" "}
                collapsed
              </div>
            </div>
          ) : null}
          {trackerMessageGroups.map((group) => {
            const groupEndIndex = group.startIndex + group.messages.length;
            const groupIsOlder = groupEndIndex <= olderMessagesBeforeActive;
            const groupContainsActive =
              activeTrackerIndex >= group.startIndex && activeTrackerIndex < groupEndIndex;

            if (groupIsOlder && !groupContainsActive) {
              const startNumber = trackerStartIndex + group.startIndex + 1;
              const endNumber = trackerStartIndex + groupEndIndex;
              const label = `${group.messages.length} older messages, show messages ${startNumber} to ${endNumber}`;

              return (
                <div
                  key={`group-${startNumber}`}
                  className="group relative z-10 flex items-center justify-end"
                >
                  <button
                    type="button"
                    onClick={() => revealMessageGroup(group)}
                    onMouseEnter={() => setTooltipMessageId(`group-${startNumber}`)}
                    onFocus={() => setTooltipMessageId(`group-${startNumber}`)}
                    aria-label={label}
                    className="flex h-6 w-6 cursor-pointer items-center justify-center rounded-full focus:ring-2 focus:ring-cyan-300/55 focus:outline-none"
                  >
                    <span className="deepspace-message-capsule block h-2.5 w-1 rounded-full transition-colors duration-200 group-hover:bg-emerald-400" />
                  </button>
                  <div
                    className={[
                      "deepspace-message-tooltip pointer-events-none absolute right-full mr-3 max-w-[14rem] truncate rounded-xl border px-3 py-1 text-[11px] leading-4 font-medium text-white shadow-[0_14px_30px_rgba(0,0,0,0.4)] backdrop-blur-xl transition-all duration-200",
                      tooltipMessageId === `group-${startNumber}`
                        ? "translate-x-0 border-white/15 bg-[#121722]/95 opacity-100"
                        : "translate-x-1 border-white/8 bg-[#121722]/85 opacity-0",
                    ].join(" ")}
                  >
                    {group.messages.length} older messages · {startNumber}–{endNumber}
                  </div>
                </div>
              );
            }

            return group.messages.map((message, groupOffset) => {
              const index = group.startIndex + groupOffset;
              const isActive = message.id === effectiveActiveId;
              const isUser = message.role === "user";
              const preview = message.content.trim().slice(0, 28);
              const label =
                (isUser ? "Prompt" : "Answer") +
                " " +
                (trackerStartIndex + index + 1) +
                (preview ? ": " + preview : "");

              return (
                <div key={message.id} className="group relative z-10 flex items-center justify-end">
                  <button
                    type="button"
                    onClick={() => jumpToMessage(message.id)}
                    onMouseEnter={() => setTooltipMessageId(message.id)}
                    onFocus={() => setTooltipMessageId(message.id)}
                    aria-label={label}
                    className="flex h-6 w-6 cursor-pointer items-center justify-center rounded-full focus:ring-2 focus:ring-cyan-300/55 focus:outline-none"
                  >
                    <span
                      className={[
                        "deepspace-message-marker block rounded-full transition-all duration-200",
                        isActive
                          ? "deepspace-message-marker-active h-1.5 w-1.5 bg-emerald-400"
                          : "h-1 w-1 bg-white/35 group-hover:scale-150 group-hover:bg-white/75",
                      ].join(" ")}
                    />
                  </button>
                  <div
                    className={[
                      "deepspace-message-tooltip pointer-events-none absolute right-full mr-3 max-w-[14rem] truncate rounded-xl border px-3 py-1 text-[11px] leading-4 font-medium text-white shadow-[0_14px_30px_rgba(0,0,0,0.4)] backdrop-blur-xl transition-all duration-200",
                      tooltipMessageId === message.id
                        ? "translate-x-0 border-white/15 bg-[#121722]/95 opacity-100"
                        : "translate-x-1 border-white/8 bg-[#121722]/85 opacity-0",
                    ].join(" ")}
                  >
                    {label}
                  </div>
                </div>
              );
            });
          })}
        </div>
      </div>

      <button
        type="button"
        aria-label="Insert focused output"
        title="Insert focused output"
        onClick={() => {
          if (focusedAssistantMessage) {
            onInsertActiveAnswer?.(buildActiveAnswerContent(focusedAssistantMessage));
          }
        }}
        disabled={!focusedAssistantMessage}
        className="deepspace-message-insert group flex h-6 w-6 shrink-0 items-center justify-center rounded-full transition-colors focus:ring-2 focus:ring-cyan-300/55 focus:outline-none disabled:cursor-not-allowed"
      >
        <span
          aria-hidden="true"
          className="deepspace-message-insert-dot block h-1 w-1 rounded-full transition-transform group-hover:scale-150"
        />
      </button>
    </div>
  );
}
