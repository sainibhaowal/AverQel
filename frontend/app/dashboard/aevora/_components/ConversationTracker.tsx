"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Clock3, Wrench } from "lucide-react";
import type { AevoraTranscriptEntry } from "@/app/context/VoiceAssistantContext";

interface ConversationTrackerProps {
  messages: AevoraTranscriptEntry[];
  scrollContainerRef: RefObject<HTMLDivElement | null>;
  renderedMessageCount?: number;
  onRevealMessage?: (messageId: string) => void;
}

export default function ConversationTracker({
  messages,
  scrollContainerRef,
  renderedMessageCount = messages.length,
  onRevealMessage,
}: ConversationTrackerProps) {
  const [activeMessageId, setActiveMessageId] = useState<string | null>(null);
  const [hoveredMessageId, setHoveredMessageId] = useState<string | null>(null);
  const [hoveredPosition, setHoveredPosition] = useState(50);
  const trackerRef = useRef<HTMLDivElement | null>(null);
  const trackerNavRef = useRef<HTMLElement | null>(null);
  const pendingJumpMessageIdRef = useRef<string | null>(null);

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container || messages.length === 0) return;
    const visibleTargets = new Set<Element>();

    const updateActiveMessage = () => {
      const bounds = container.getBoundingClientRect();
      const readingLine = bounds.top + container.clientHeight * 0.32;
      let nearestId: string | null = null;
      let nearestDistance = Number.POSITIVE_INFINITY;

      for (const target of visibleTargets) {
        const id = (target as HTMLElement).dataset.messageId;
        if (!id) continue;
        const rect = target.getBoundingClientRect();
        const distance = Math.abs(rect.top + rect.height / 2 - readingLine);
        if (distance < nearestDistance) {
          nearestDistance = distance;
          nearestId = id;
        }
      }

      if (nearestId) {
        setActiveMessageId((current) => (current === nearestId ? current : nearestId));
      }
    };

    const observer =
      typeof IntersectionObserver === "undefined"
        ? null
        : new IntersectionObserver(
            (entries) => {
              for (const entry of entries) {
                if (entry.isIntersecting) visibleTargets.add(entry.target);
                else visibleTargets.delete(entry.target);
              }
              updateActiveMessage();
            },
            {
              root: container,
              rootMargin: "-24% 0px -62% 0px",
              threshold: [0, 0.25, 0.75, 1],
            },
          );

    const observeMessage = (node: Element) => {
      if (node.matches("[data-message-id]")) {
        observer?.observe(node);
        if (!observer) visibleTargets.add(node);
      }
      node.querySelectorAll("[data-message-id]").forEach((item) => {
        observer?.observe(item);
        if (!observer) visibleTargets.add(item);
      });
    };

    container.querySelectorAll("[data-message-id]").forEach(observeMessage);
    const mutations = new MutationObserver((records) => {
      for (const record of records) {
        record.addedNodes.forEach((node) => {
          if (node instanceof Element) observeMessage(node);
        });
        record.removedNodes.forEach((node) => {
          if (!(node instanceof Element)) return;
          if (node.matches("[data-message-id]")) {
            observer?.unobserve(node);
            visibleTargets.delete(node);
          }
          node.querySelectorAll("[data-message-id]").forEach((item) => {
            observer?.unobserve(item);
            visibleTargets.delete(item);
          });
        });
      }
      updateActiveMessage();
    });
    mutations.observe(container, { childList: true, subtree: true });
    if (!observer) {
      updateActiveMessage();
      container.addEventListener("scroll", updateActiveMessage, { passive: true });
    }

    return () => {
      observer?.disconnect();
      mutations.disconnect();
      if (!observer) container.removeEventListener("scroll", updateActiveMessage);
    };
  }, [messages.length, scrollContainerRef]);

  const activeId =
    activeMessageId && messages.some((message) => message.id === activeMessageId)
      ? activeMessageId
      : messages[messages.length - 1]?.id;
  const messageIndex = useMemo(
    () => new Map(messages.map((message, index) => [message.id, index])),
    [messages],
  );
  const hoveredMessage = messages.find((message) => message.id === hoveredMessageId) ?? null;
  const hoveredIndex = hoveredMessage ? (messageIndex.get(hoveredMessage.id) ?? 0) : 0;
  const hoveredTools = hoveredMessage?.toolTimeline?.length
    ? hoveredMessage.toolTimeline
    : (hoveredMessage?.tools ?? []).map((name) => ({ id: name, name, status: "used" }));

  useEffect(() => {
    const tracker = trackerRef.current;
    const marker = Array.from(
      tracker?.querySelectorAll<HTMLButtonElement>("[data-tracker-message-id]") ?? [],
    ).find((element) => element.dataset.trackerMessageId === activeId);
    if (!tracker || !marker) return;

    const viewport = tracker.getBoundingClientRect();
    const bounds = marker.getBoundingClientRect();
    let nextScrollTop = tracker.scrollTop;
    if (bounds.top < viewport.top) nextScrollTop += bounds.top - viewport.top - 8;
    else if (bounds.bottom > viewport.bottom) nextScrollTop += bounds.bottom - viewport.bottom + 8;
    if (nextScrollTop === tracker.scrollTop) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    tracker.scrollTo({ top: nextScrollTop, behavior: reducedMotion ? "instant" : "smooth" });
  }, [activeId]);

  const setHoveredMarker = (messageId: string, marker: HTMLElement) => {
    const nav = trackerNavRef.current;
    if (nav) {
      const navBounds = nav.getBoundingClientRect();
      const markerBounds = marker.getBoundingClientRect();
      const percent =
        ((markerBounds.top + markerBounds.height / 2 - navBounds.top) / navBounds.height) * 100;
      setHoveredPosition(Math.min(96, Math.max(4, percent)));
    }
    setHoveredMessageId(messageId);
  };

  const jumpToMessage = useCallback(
    (messageId: string) => {
      const container = scrollContainerRef.current;
      const target = Array.from(
        container?.querySelectorAll<HTMLElement>("[data-message-id]") ?? [],
      ).find((element) => element.dataset.messageId === messageId);
      if (!container) return;
      if (!target) {
        pendingJumpMessageIdRef.current = messageId;
        onRevealMessage?.(messageId);
        return;
      }
      pendingJumpMessageIdRef.current = null;

      const containerBounds = container.getBoundingClientRect();
      const targetBounds = target.getBoundingClientRect();
      const nextTop =
        container.scrollTop +
        (targetBounds.top - containerBounds.top) -
        container.clientHeight / 2 +
        targetBounds.height / 2;

      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      container.scrollTo({
        top: Math.max(0, nextTop),
        behavior: reducedMotion ? "instant" : "smooth",
      });
      setActiveMessageId(messageId);
    },
    [onRevealMessage, scrollContainerRef],
  );

  useEffect(() => {
    const pendingMessageId = pendingJumpMessageIdRef.current;
    if (!pendingMessageId) return;
    const target = Array.from(
      scrollContainerRef.current?.querySelectorAll<HTMLElement>("[data-message-id]") ?? [],
    ).find((element) => element.dataset.messageId === pendingMessageId);
    if (target) jumpToMessage(pendingMessageId);
  }, [jumpToMessage, renderedMessageCount, scrollContainerRef]);

  if (messages.length < 2) return null;

  return (
    <nav
      ref={trackerNavRef}
      aria-label="Aevora conversation history"
      className="pointer-events-none absolute inset-y-3 right-1 z-20 w-8 sm:right-2"
    >
      <div
        ref={trackerRef}
        className="pointer-events-auto absolute inset-0 overflow-y-auto overscroll-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        <div className="relative flex min-h-full flex-col items-center gap-0.5 py-1">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-3 bottom-3 left-1/2 -translate-x-1/2 border-l border-dotted border-emerald-500/45"
          />

          {messages.map((message, index) => {
            const isActive = message.id === activeId;
            const isUser = message.role === "user";
            const recency = messages.length <= 1 ? 1 : index / (messages.length - 1);
            const rowHeight = 7 + Math.round(13 * recency * recency);
            const markerSize = recency >= 0.78 ? "recent" : recency >= 0.38 ? "middle" : "old";
            const preview = message.text.trim().replace(/\s+/g, " ") || "Tool activity";
            const accessiblePreview = preview.length > 160 ? `${preview.slice(0, 157)}…` : preview;
            const label = `${isUser ? "You" : "Aevora"}, ${message.timestamp}: ${accessiblePreview}`;

            return (
              <button
                key={message.id}
                type="button"
                data-tracker-message-id={message.id}
                aria-current={isActive ? "location" : undefined}
                aria-label={`Jump to message ${index + 1}: ${label}`}
                onClick={() => jumpToMessage(message.id)}
                onMouseEnter={(event) => setHoveredMarker(message.id, event.currentTarget)}
                onMouseLeave={() => setHoveredMessageId(null)}
                onFocus={(event) => setHoveredMarker(message.id, event.currentTarget)}
                onBlur={() => setHoveredMessageId(null)}
                className="group relative z-10 flex w-full shrink-0 items-center justify-center rounded-full outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/70"
                style={{ height: `${rowHeight}px` }}
              >
                <span
                  className={[
                    "block rounded-full transition-[width,height,background-color,box-shadow,opacity] duration-200",
                    isActive
                      ? "h-3 w-3 bg-emerald-400 opacity-100 shadow-[0_0_12px_rgba(52,211,153,0.8)]"
                      : isUser
                        ? markerSize === "recent"
                          ? "bg-foreground/45 h-2 w-2 opacity-90 hover:bg-emerald-300"
                          : markerSize === "middle"
                            ? "bg-foreground/40 h-1.5 w-1.5 opacity-75 hover:bg-emerald-300"
                            : "bg-foreground/35 h-1 w-1 opacity-65 hover:bg-emerald-300"
                        : markerSize === "recent"
                          ? "h-2.5 w-2.5 bg-emerald-500/65 opacity-90 hover:bg-emerald-300"
                          : markerSize === "middle"
                            ? "h-2 w-2 bg-emerald-500/55 opacity-80 hover:bg-emerald-300"
                            : "h-1.5 w-1.5 bg-emerald-500/45 opacity-70 hover:bg-emerald-300",
                  ].join(" ")}
                />
              </button>
            );
          })}
        </div>
      </div>

      {hoveredMessage ? (
        <div
          role="tooltip"
          className="border-glass-border bg-popover text-popover-foreground pointer-events-none absolute right-full z-30 mr-2 w-[min(20rem,calc(100vw-5rem))] -translate-y-1/2 overflow-hidden rounded-2xl border p-3 shadow-xl backdrop-blur-xl"
          style={{ top: `clamp(4rem, ${hoveredPosition}%, calc(100% - 4rem))` }}
        >
          <div className="mb-2 flex items-center justify-between gap-3">
            <span className="text-foreground text-xs font-semibold">
              {hoveredMessage.role === "user" ? "You" : "Aevora"} · {hoveredIndex + 1}/
              {messages.length}
            </span>
            <span className="text-muted-foreground inline-flex shrink-0 items-center gap-1 font-mono text-[10px]">
              <Clock3 size={11} /> {hoveredMessage.timestamp}
            </span>
          </div>
          <p className="text-foreground/90 custom-scrollbar max-h-36 overflow-y-auto text-xs leading-relaxed break-words whitespace-pre-wrap">
            {hoveredMessage.text || "Aevora tool activity"}
          </p>
          {hoveredTools.length ? (
            <div className="border-border/70 mt-2 space-y-1 border-t pt-2">
              {hoveredTools.map((tool) => (
                <div
                  key={tool.id}
                  className="text-muted-foreground flex items-center gap-1.5 text-[10px]"
                >
                  <Wrench size={10} className="shrink-0" />
                  <span className="truncate">{tool.name.replaceAll("_", " ")}</span>
                  <span className="text-foreground/70 ml-auto shrink-0">{tool.status}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </nav>
  );
}
