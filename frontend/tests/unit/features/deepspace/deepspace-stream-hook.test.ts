import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { fetchWithAuth } from "@/lib/api";
import { useDeepSpaceStream } from "@/app/dashboard/deepspace/_hooks/useDeepSpaceStream";

vi.mock("@/lib/api", () => ({
  fetchWithAuth: vi.fn(),
}));

const fetchWithAuthMock = vi.mocked(fetchWithAuth);

function responseFor(body: string): Response {
  return new Response(
    new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(body));
        controller.close();
      },
    }),
    { status: 200, headers: { "Content-Type": "text/event-stream" } },
  );
}

describe("useDeepSpaceStream", () => {
  it("reports an incomplete successful HTTP stream instead of silently finishing", async () => {
    fetchWithAuthMock.mockResolvedValueOnce(
      responseFor('event: start\ndata: {"message_id":"m1"}\n\n'),
    );
    const onEvent = vi.fn();
    const onTransportError = vi.fn();

    const { result } = renderHook(() => useDeepSpaceStream({ onEvent, onTransportError }));

    await act(async () => {
      await result.current.start({ body: { message: "hello" } });
    });

    expect(onTransportError).toHaveBeenCalledWith({
      code: "STREAM_INCOMPLETE",
      message: "The chat provider closed the stream before completing the response.",
    });
  });

  it("accepts a terminal done event without reporting a transport failure", async () => {
    fetchWithAuthMock.mockResolvedValueOnce(
      responseFor('event: done\ndata: {"status":"ready"}\n\n'),
    );
    const onEvent = vi.fn();
    const onTransportError = vi.fn();

    const { result } = renderHook(() => useDeepSpaceStream({ onEvent, onTransportError }));

    await act(async () => {
      await result.current.start({ body: { message: "hello" } });
    });

    expect(onEvent).toHaveBeenCalledWith({
      event: "done",
      data: { status: "ready" },
    });
    expect(onTransportError).not.toHaveBeenCalled();
  });

  it("retries an initial 503 once with the same request ID, then reports failure", async () => {
    fetchWithAuthMock.mockClear();
    const errorResponse = () =>
      new Response(JSON.stringify({ error: { message: "Temporary service interruption." } }), {
        status: 503,
        headers: { "Content-Type": "application/json", "Retry-After": "0" },
      });
    fetchWithAuthMock.mockResolvedValueOnce(errorResponse()).mockResolvedValueOnce(errorResponse());
    const onTransportError = vi.fn();
    const onFinally = vi.fn();
    const body = { message: "hello", client_request_id: "stable-request-id" };

    const { result } = renderHook(() =>
      useDeepSpaceStream({ onEvent: vi.fn(), onTransportError, onFinally }),
    );

    await act(async () => {
      await result.current.start({ body });
    });

    expect(fetchWithAuthMock).toHaveBeenCalledTimes(2);
    expect(fetchWithAuthMock.mock.calls.map(([endpoint, init]) => [endpoint, init?.body])).toEqual([
      ["/deepspace/chats/stream", JSON.stringify(body)],
      ["/deepspace/chats/stream", JSON.stringify(body)],
    ]);
    expect(onTransportError).toHaveBeenCalledWith({
      code: "STREAM_HTTP_ERROR",
      message: "Temporary service interruption.",
    });
    expect(onFinally).toHaveBeenCalledTimes(1);
  });

  it("detaches a prior reader without cancelling or finishing the durable run", async () => {
    let signal: AbortSignal | null = null;
    fetchWithAuthMock.mockImplementationOnce(async (_endpoint, options) => {
      signal = options?.signal as AbortSignal;
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(
            new TextEncoder().encode('event: start\ndata: {"message_id":"m1"}\n\n'),
          );
          signal?.addEventListener(
            "abort",
            () => controller.error(new DOMException("The request was aborted", "AbortError")),
            { once: true },
          );
        },
      });
      return new Response(body, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    });
    fetchWithAuthMock.mockResolvedValueOnce(
      responseFor('event: done\ndata: {"status":"ready"}\n\n'),
    );
    const onUserCancel = vi.fn();
    const onFinally = vi.fn();
    const { result } = renderHook(() =>
      useDeepSpaceStream({
        onEvent: vi.fn(),
        onTransportError: vi.fn(),
        onUserCancel,
        onFinally,
      }),
    );

    let priorRun: Promise<void> | undefined;
    act(() => {
      priorRun = result.current.start({ body: { conversation_id: "conv-1" } });
    });
    await waitFor(() => expect(signal).toBeInstanceOf(AbortSignal));
    act(() => result.current.detach());
    await act(async () => priorRun);

    expect(onUserCancel).not.toHaveBeenCalled();
    expect(onFinally).not.toHaveBeenCalled();

    await act(async () => {
      await result.current.start({ body: { conversation_id: "conv-2" } });
    });
    expect(onFinally).toHaveBeenCalledTimes(1);
  });

  it("does not flush a prior reader's queued frame into the replacement stream", async () => {
    let firstController: ReadableStreamDefaultController<Uint8Array> | null = null;
    let firstSignal: AbortSignal | null = null;
    fetchWithAuthMock.mockImplementationOnce(async (_endpoint, options) => {
      firstSignal = options?.signal as AbortSignal;
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          firstController = controller;
          firstSignal?.addEventListener(
            "abort",
            () => controller.error(new DOMException("The request was aborted", "AbortError")),
            { once: true },
          );
        },
      });
      return new Response(body, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    });
    fetchWithAuthMock.mockResolvedValueOnce(
      responseFor('event: done\ndata: {"status":"ready"}\n\n'),
    );
    const pendingFrames: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      pendingFrames.push(callback);
      return pendingFrames.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
    const onEvent = vi.fn();
    const { result } = renderHook(() =>
      useDeepSpaceStream({ onEvent, onTransportError: vi.fn() }),
    );

    let priorRun: Promise<void> | undefined;
    act(() => {
      priorRun = result.current.start({ body: { client_request_id: "old-request" } });
    });
    await waitFor(() => expect(firstController).not.toBeNull());

    await act(async () => {
      firstController?.enqueue(
        new TextEncoder().encode('event: start\ndata: {"message_id":"old-message"}\n\n'),
      );
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(pendingFrames).toHaveLength(1);

    await act(async () => {
      await result.current.start({ body: { client_request_id: "new-request" } });
    });
    act(() => pendingFrames[0]?.(0));

    expect(onEvent).toHaveBeenCalledWith({
      event: "done",
      data: { status: "ready" },
    });
    expect(onEvent).not.toHaveBeenCalledWith({
      event: "start",
      data: { message_id: "old-message" },
    });
    await act(async () => {
      await priorRun;
    });
  });
});
