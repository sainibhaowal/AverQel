import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchWithAuthMock = vi.fn();

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
  getApiBaseUrl: () => "/api/v1",
}));

class FakeWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;
  static instances: FakeWebSocket[] = [];

  readyState = FakeWebSocket.OPEN;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(public url: string) {
    FakeWebSocket.instances.push(this);
  }

  close() {
    this.closed = true;
    this.readyState = FakeWebSocket.CLOSED;
  }
}

import { useRealtimeEvents } from "@/lib/realtime";

describe("useRealtimeEvents shared singleton multiplexer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    FakeWebSocket.instances = [];
    window.localStorage.setItem("averqel_token", "tok");
    vi.stubGlobal("WebSocket", FakeWebSocket);
    fetchWithAuthMock.mockResolvedValue({
      ok: true,
      json: async () => ({ ticket: "ticket-1" }),
    });
  });

  afterEach(() => {
    window.localStorage.clear();
    vi.unstubAllGlobals();
  });

  it("opens only one /realtime/ticket and one WebSocket across multiple subscribers", async () => {
    const onAuto = vi.fn();
    const onChat = vi.fn();
    const onAll = vi.fn();

    const h1 = renderHook(() => useRealtimeEvents(onAuto, ["automations"]));
    const h2 = renderHook(() => useRealtimeEvents(onChat, ["deepspace"]));
    const h3 = renderHook(() => useRealtimeEvents(onAll, []));

    await waitFor(() => {
      expect(FakeWebSocket.instances.length).toBe(1);
    });
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(1);

    const ws = FakeWebSocket.instances[0];
    ws.onmessage?.({
      data: JSON.stringify({
        event: "realtime",
        payload: { type: "automation_completed", resource: "automations", data: { ok: true } },
      }),
    });

    expect(onAuto).toHaveBeenCalledTimes(1);
    expect(onChat).toHaveBeenCalledTimes(0);
    expect(onAll).toHaveBeenCalledTimes(1);

    h1.unmount();
    h2.unmount();
    expect(ws.closed).toBe(false);

    h3.unmount();
    expect(ws.closed).toBe(true);
  });
});
