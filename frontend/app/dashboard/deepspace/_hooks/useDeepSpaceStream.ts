"use client";

import { useCallback, useEffect, useRef } from "react";

import { fetchWithAuth } from "@/lib/api";
import {
  isRetryableStreamStatus,
  isRetryableStreamTransportError,
  normalizeStreamTransportMessage,
} from "@/lib/streaming/sseTransport";

import { retryAfterDelayMs } from "../_lib/queue-api";
import { parseSseFrames, type DeepSpaceStreamEvent } from "../_lib/deepspace-stream";

interface StartStreamArgs {
  endpoint?: string;
  body: Record<string, unknown>;
}

interface UseDeepSpaceStreamOptions {
  onEvent: (event: DeepSpaceStreamEvent) => void;
  onEvents?: (events: DeepSpaceStreamEvent[]) => void;
  onTransportError: (error: { code: string; message: string }) => void;
  onFinally?: () => void;
  onUserCancel?: () => void;
}

const MAX_INITIAL_STREAM_RETRIES = 1;
const INITIAL_STREAM_RETRY_DELAY_MS = 1_000;

export function compactQueuedEvents(events: DeepSpaceStreamEvent[]): DeepSpaceStreamEvent[] {
  return events;
}

export function useDeepSpaceStream({
  onEvent,
  onEvents,
  onTransportError,
  onFinally,
  onUserCancel,
}: UseDeepSpaceStreamOptions) {
  const abortRef = useRef<AbortController | null>(null);
  const suppressedControllersRef = useRef(new WeakSet<AbortController>());
  const onEventRef = useRef(onEvent);
  const onEventsRef = useRef(onEvents);
  const onTransportErrorRef = useRef(onTransportError);
  const onFinallyRef = useRef(onFinally);
  const onUserCancelRef = useRef(onUserCancel);

  useEffect(() => {
    onEventRef.current = onEvent;
    onEventsRef.current = onEvents;
    onTransportErrorRef.current = onTransportError;
    onFinallyRef.current = onFinally;
    onUserCancelRef.current = onUserCancel;
  }, [onEvent, onEvents, onFinally, onTransportError, onUserCancel]);

  useEffect(() => {
    const suppressedControllers = suppressedControllersRef.current;
    return () => {
      // Unmounting the chat view is not a server-side cancellation. Stop only
      // this browser reader so a later visit can reconnect to the durable run
      // without an old component delivering events into stale state.
      if (!abortRef.current) return;
      const controller = abortRef.current;
      suppressedControllers.add(controller);
      controller.abort();
      abortRef.current = null;
    };
  }, []);

  const cancel = useCallback(() => {
    const controller = abortRef.current;
    if (!controller) return;
    suppressedControllersRef.current.add(controller);
    controller.abort();
    abortRef.current = null;
    onUserCancelRef.current?.();
  }, []);

  const detach = useCallback(() => {
    const controller = abortRef.current;
    if (!controller) return;
    // Detaching only closes this browser reader. The server run remains
    // durable and can be reattached when its conversation is selected again.
    suppressedControllersRef.current.add(controller);
    controller.abort();
    abortRef.current = null;
  }, []);

  const start = useCallback(
    async ({ endpoint = "/deepspace/chats/stream", body }: StartStreamArgs) => {
      // Replacing a browser reader is not the same as cancelling its durable
      // server run. Navigation and reconnects detach the old reader; only the
      // explicit Stop action uses cancel() and reports a user cancellation.
      detach();
      const controller = new AbortController();
      abortRef.current = controller;

      try {
        for (let attempt = 0; attempt <= MAX_INITIAL_STREAM_RETRIES; attempt += 1) {
          let receivedAnyEvent = false;
          let cleanupQueuedEvents: (() => void) | null = null;
          try {
            const response = (await fetchWithAuth(endpoint, {
              method: "POST",
              body: JSON.stringify(body),
              signal: controller.signal,
              headers: { Accept: "text/event-stream", "Cache-Control": "no-cache" },
            })) as Response;

            if (!response.ok) {
              if (abortRef.current !== controller || controller.signal.aborted) return;
              let message = `HTTP ${response.status}`;
              try {
                const payload = await response.clone().json();
                message = payload?.error?.message ?? payload?.detail ?? message;
              } catch {
                // Keep the HTTP fallback.
              }
              if (
                !receivedAnyEvent &&
                attempt < MAX_INITIAL_STREAM_RETRIES &&
                isRetryableStreamStatus(response.status)
              ) {
                await new Promise((resolve) =>
                  window.setTimeout(
                    resolve,
                    retryAfterDelayMs(response, INITIAL_STREAM_RETRY_DELAY_MS),
                  ),
                );
                if (abortRef.current !== controller || controller.signal.aborted) return;
                continue;
              }
              onTransportErrorRef.current({ code: "STREAM_HTTP_ERROR", message });
              return;
            }

            const reader = response.body?.getReader();
            if (!reader) {
              if (abortRef.current !== controller || controller.signal.aborted) return;
              onTransportErrorRef.current({
                code: "STREAM_BODY_MISSING",
                message: "Streaming response body is unavailable.",
              });
              return;
            }

            const decoder = new TextDecoder();
            let buffer = "";
            let terminalEventReceived = false;
            let queuedEvents: DeepSpaceStreamEvent[] = [];
            let flushFrame: number | null = null;
            const isCurrentReader = () =>
              abortRef.current === controller && !controller.signal.aborted;
            const flushEvents = () => {
              flushFrame = null;
              if (!queuedEvents.length || !isCurrentReader()) {
                queuedEvents = [];
                return;
              }
              const eventsToDispatch = compactQueuedEvents(queuedEvents);
              queuedEvents = [];
              if (onEventsRef.current) onEventsRef.current(eventsToDispatch);
              else eventsToDispatch.forEach((event) => onEventRef.current(event));
            };
            const flushImmediately = () => {
              if (flushFrame !== null) {
                window.cancelAnimationFrame(flushFrame);
                flushFrame = null;
              }
              flushEvents();
            };
            cleanupQueuedEvents = () => {
              if (flushFrame !== null) window.cancelAnimationFrame(flushFrame);
              flushFrame = null;
              queuedEvents = [];
            };
            const scheduleFlush = () => {
              if (flushFrame !== null) return;
              flushFrame = window.requestAnimationFrame(flushEvents);
            };
            const dispatchEvents = (events: DeepSpaceStreamEvent[]) => {
              if (controller.signal.aborted || abortRef.current !== controller) return;
              if (events.some((event) => event.event === "done" || event.event === "error")) {
                terminalEventReceived = true;
              }
              queuedEvents.push(...events);
              // Keep the event order intact, but let React reconcile at most
              // once per animation frame. Terminal events are flushed first so
              // completion/error state is never delayed behind a queued frame.
              if (terminalEventReceived) flushImmediately();
              else scheduleFlush();
            };
            while (true) {
              const { done, value } = await reader.read();
              if (done) break;
              if (controller.signal.aborted) return;
              buffer += decoder.decode(value, { stream: true });
              const parsed = parseSseFrames(buffer);
              buffer = parsed.remainder;
              if (parsed.events.length > 0) {
                receivedAnyEvent = true;
                dispatchEvents(parsed.events);
              }
            }

            if (buffer.trim()) {
              const parsed = parseSseFrames(`${buffer}\n\n`);
              if (parsed.events.length > 0) {
                receivedAnyEvent = true;
                dispatchEvents(parsed.events);
              }
            }
            flushImmediately();
            if (!terminalEventReceived && isCurrentReader()) {
              onTransportErrorRef.current({
                code: "STREAM_INCOMPLETE",
                message: receivedAnyEvent
                  ? "The chat provider closed the stream before completing the response."
                  : "The chat provider returned an empty stream.",
              });
            }
            return;
          } catch (error) {
            if (controller.signal.aborted || abortRef.current !== controller) return;
            const retryable = isRetryableStreamTransportError(error);
            const message = normalizeStreamTransportMessage(
              error,
              "The chat stream could not be reached.",
              retryable,
            );
            if (attempt < MAX_INITIAL_STREAM_RETRIES && retryable) {
              await new Promise((resolve) =>
                window.setTimeout(resolve, INITIAL_STREAM_RETRY_DELAY_MS),
              );
              if (controller.signal.aborted || abortRef.current !== controller) return;
              continue;
            }
            if (abortRef.current === controller) {
              onTransportErrorRef.current({ code: "STREAM_TRANSPORT_ERROR", message });
            }
            return;
          } finally {
            // A cancelled/errored reader must not leave a frame holding stale
            // events that could be delivered to a later stream.
            cleanupQueuedEvents?.();
          }
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
        if (!suppressedControllersRef.current.has(controller)) onFinallyRef.current?.();
      }
    },
    [detach],
  );

  return { start, cancel, detach };
}
