"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowUp } from "lucide-react";

import type {
  DeepSpaceHistoryVersion,
  DeepSpaceMessage,
  StructuredBlock,
} from "../_lib/deepspace-stream";

interface DeepSpaceScrollTrackerProps {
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

export default function DeepSpaceScrollTracker({
  messages,
  scrollContainerRef,
  onInsertActiveAnswer,
  disabled = false,
}: DeepSpaceScrollTrackerProps) {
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
    if (!target) return;

    target.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    setActiveMessageId(messageId);
    setTooltipMessageId(messageId);
  };

  return (
    <div
      aria-hidden={disabled}
      inert={disabled}
      className={`deepspace-scroll-tracker absolute top-20 right-2 bottom-48 z-20 flex min-h-0 flex-col items-center gap-2.5 p-0 transition-opacity duration-200 ${disabled ? "pointer-events-none opacity-45" : "pointer-events-auto opacity-100"}`}
    >
      <div
        aria-label="DeepSpace message navigation"
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain rounded-full border border-white/8 bg-black/30 px-1 py-2 shadow-[0_12px_32px_rgba(0,0,0,0.4)] backdrop-blur-xl [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        <div className="relative flex min-h-full flex-col items-center gap-1 py-0.5">
          <div
            aria-hidden="true"
            className="deepspace-message-rail pointer-events-none absolute top-2 bottom-2 left-1/2 w-px -translate-x-1/2 bg-gradient-to-b from-transparent via-white/15 to-transparent"
          />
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
                aria-label={`${collapsedOlderCount} older messages collapsed`}
                className="flex w-6 cursor-pointer flex-col items-center justify-center gap-[3px] rounded-full py-1 transition-all duration-200 focus:ring-2 focus:ring-cyan-300/55 focus:outline-none"
              >
                {Array.from({ length: Math.min(3, collapsedOlderCount) }).map((_, dotIndex) => (
                  <span
                    key={dotIndex}
                    className="block h-[3px] w-[3px] rounded-full bg-white/30 transition-all duration-200 group-hover:bg-cyan-300/70"
                  />
                ))}
              </button>
              <div
                className={[
                  "deepspace-message-tooltip pointer-events-none absolute right-full mr-3 max-w-[14rem] truncate rounded-full border px-3 py-1 text-[11px] leading-4 font-medium text-white shadow-[0_14px_30px_rgba(0,0,0,0.4)] backdrop-blur-xl transition-all duration-200",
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
          {trackerMessages.map((message, index) => {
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
                      isUser
                        ? isActive
                          ? "deepspace-message-marker-user-active h-2 w-2 bg-cyan-300 shadow-[0_0_10px_rgba(34,211,238,0.65)]"
                          : "deepspace-message-marker-user h-1.5 w-1.5 bg-white/30 group-hover:bg-white/60"
                        : isActive
                          ? "deepspace-message-marker-assistant-active h-5 w-1.5 bg-gradient-to-b from-cyan-300 to-violet-400 shadow-[0_0_14px_rgba(167,139,250,0.65)]"
                          : "deepspace-message-marker-assistant h-3 w-1 bg-white/25 group-hover:h-4 group-hover:bg-cyan-300/60",
                    ].join(" ")}
                  />
                </button>
                <div
                  className={[
                    "deepspace-message-tooltip pointer-events-none absolute right-full mr-3 max-w-[14rem] truncate rounded-full border px-3 py-1 text-[11px] leading-4 font-medium text-white shadow-[0_14px_30px_rgba(0,0,0,0.4)] backdrop-blur-xl transition-all duration-200",
                    tooltipMessageId === message.id
                      ? "translate-x-0 border-white/15 bg-[#121722]/95 opacity-100"
                      : "translate-x-1 border-white/8 bg-[#121722]/85 opacity-0",
                  ].join(" ")}
                >
                  {label}
                </div>
              </div>
            );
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
        className="deepspace-message-insert disabled:text-foreground/35 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-cyan-300/20 bg-cyan-400/10 text-cyan-200 shadow-[0_8px_20px_rgba(34,211,238,0.18)] backdrop-blur-xl transition-all hover:scale-105 hover:bg-cyan-400/20 hover:text-white disabled:cursor-not-allowed disabled:border-white/10 disabled:bg-white/5 disabled:shadow-none"
      >
        <ArrowUp size={15} strokeWidth={2.5} />
      </button>
    </div>
  );
}
