"use client";

import { useEffect, useRef, useState } from "react";
import { fetchWithAuth, getApiBaseUrl } from "@/lib/api";

export type RealtimePayload = {
  event_id?: string;
  type: string;
  resource: string;
  data?: Record<string, unknown>;
  occurred_at?: string;
};

export type RealtimeConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected";

type Subscriber = {
  onEvent: (event: RealtimePayload) => void;
  getResources: () => string[];
  onState: (state: RealtimeConnectionState) => void;
};

const INITIAL_RETRY_DELAY_MS = 1_000;
const MAX_RETRY_DELAY_MS = 30_000;

function realtimeUrl(ticket: string): URL | null {
  if (typeof window === "undefined" || typeof WebSocket === "undefined") return null;
  const url = new URL(`${getApiBaseUrl().replace(/\/+$/, "")}/realtime/ws`, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("ticket", ticket);
  return url;
}

function resolveCursorKey(): string {
  let storedUserId = "unknown";
  try {
    const storedUser = JSON.parse(window.localStorage.getItem("averqel_user") ?? "null") as {
      id?: unknown;
    } | null;
    if (typeof storedUser?.id === "string" && storedUser.id) storedUserId = storedUser.id;
  } catch {
    // A malformed cached profile must not prevent the realtime connection.
  }
  const tenantId = window.localStorage.getItem("averqel_tenant_id") ?? "unknown";
  return `averqel_realtime_cursor:${tenantId}:${storedUserId}`;
}

/**
 * Shared per-tab WebSocket multiplexer so multiple hooks across the dashboard
 * and DeepSpace (ChatClient, ChatSidebar, AutomationAnnouncer, etc.) share
 * ONE `/realtime/ticket` + ONE `/realtime/ws` connection instead of opening
 * 5+ parallel sockets and storming `/realtime/ticket` on reconnect.
 */
class SharedRealtimeClient {
  private subscribers = new Set<Subscriber>();
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private connectInFlight = false;
  private retryDelay = INITIAL_RETRY_DELAY_MS;
  private state: RealtimeConnectionState = "disconnected";
  private onlineListenerAttached = false;

  private setState(next: RealtimeConnectionState) {
    this.state = next;
    for (const sub of this.subscribers) {
      sub.onState(next);
    }
  }

  private handleOnline = () => {
    if (this.subscribers.size === 0) return;
    if (this.socket && this.socket.readyState === WebSocket.OPEN) return;
    this.retryDelay = INITIAL_RETRY_DELAY_MS;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    void this.connect();
  };

  private ensureOnlineListener() {
    if (this.onlineListenerAttached || typeof window === "undefined") return;
    window.addEventListener("online", this.handleOnline);
    this.onlineListenerAttached = true;
  }

  private removeOnlineListener() {
    if (!this.onlineListenerAttached || typeof window === "undefined") return;
    window.removeEventListener("online", this.handleOnline);
    this.onlineListenerAttached = false;
  }

  private scheduleReconnect() {
    if (this.subscribers.size === 0 || this.reconnectTimer !== null) return;
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      this.setState("reconnecting");
      return;
    }
    this.setState("reconnecting");
    const delay = this.retryDelay;
    this.retryDelay = Math.min(this.retryDelay * 2, MAX_RETRY_DELAY_MS);
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      void this.connect();
    }, delay);
  }

  private async connect() {
    if (this.subscribers.size === 0) return;
    if (this.connectInFlight) return;
    if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
      return;
    }
    if (typeof window === "undefined") return;
    if (!window.localStorage.getItem("averqel_token")) {
      this.setState("disconnected");
      return;
    }
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      this.setState("reconnecting");
      return;
    }

    this.connectInFlight = true;
    this.setState(this.retryDelay > INITIAL_RETRY_DELAY_MS ? "reconnecting" : "connecting");

    try {
      const ticketResponse = await fetchWithAuth("/realtime/ticket", {
        method: "POST",
        silentTimeout: true,
      });
      if (!ticketResponse.ok) throw new Error("Realtime ticket request failed.");
      const ticketPayload = (await ticketResponse.json()) as { ticket?: unknown };
      if (this.subscribers.size === 0) return;
      if (typeof ticketPayload.ticket !== "string") {
        throw new Error("Realtime ticket response was invalid.");
      }

      const url = realtimeUrl(ticketPayload.ticket);
      if (!url) {
        this.setState("disconnected");
        return;
      }
      const cursorKey = resolveCursorKey();
      const cursor = window.localStorage.getItem(cursorKey);
      if (cursor) url.searchParams.set("last_event_id", cursor);

      const currentSocket = new WebSocket(url.toString());
      this.socket = currentSocket;

      currentSocket.onopen = () => {
        if (this.socket !== currentSocket) return;
        this.retryDelay = INITIAL_RETRY_DELAY_MS;
        this.setState("connected");
      };

      currentSocket.onmessage = (message) => {
        try {
          const envelope = JSON.parse(String(message.data)) as {
            event?: string;
            cursor?: string;
            payload?: RealtimePayload;
          };
          if (envelope.cursor) window.localStorage.setItem(resolveCursorKey(), envelope.cursor);
          if (envelope.event === "realtime" && envelope.payload) {
            const payload = envelope.payload;
            for (const sub of this.subscribers) {
              const allowed = sub.getResources();
              if (!allowed.length || allowed.includes(payload.resource)) {
                sub.onEvent(payload);
              }
            }
          }
        } catch {
          // Ignore malformed frames; the next snapshot remains authoritative.
        }
      };

      currentSocket.onclose = () => {
        if (this.socket === currentSocket) this.socket = null;
        if (this.subscribers.size === 0) {
          this.setState("disconnected");
          return;
        }
        this.scheduleReconnect();
      };

      currentSocket.onerror = () => {
        currentSocket.close();
      };
    } catch {
      this.scheduleReconnect();
    } finally {
      this.connectInFlight = false;
    }
  }

  subscribe(sub: Subscriber): () => void {
    this.subscribers.add(sub);
    sub.onState(this.state);
    this.ensureOnlineListener();
    if (!this.socket && this.reconnectTimer === null && !this.connectInFlight) {
      void this.connect();
    }
    return () => {
      this.subscribers.delete(sub);
      if (this.subscribers.size === 0) {
        if (this.reconnectTimer !== null) {
          window.clearTimeout(this.reconnectTimer);
          this.reconnectTimer = null;
        }
        const active = this.socket;
        this.socket = null;
        active?.close();
        this.retryDelay = INITIAL_RETRY_DELAY_MS;
        this.state = "disconnected";
        this.removeOnlineListener();
      }
    };
  }
}

const sharedClient = new SharedRealtimeClient();

export function useRealtimeEvents(
  onEvent: (event: RealtimePayload) => void,
  resources: string[] = [],
) {
  const [connectionState, setConnectionState] = useState<RealtimeConnectionState>("disconnected");
  const callbackRef = useRef(onEvent);
  const resourcesRef = useRef(resources);

  useEffect(() => {
    callbackRef.current = onEvent;
    resourcesRef.current = resources;
  }, [onEvent, resources]);

  const resourceKey = resources.join("|");

  useEffect(() => {
    // Browser E2E uses deterministic HTTP fixtures and a closed API sink. Do
    // not start a reconnect loop for an optional realtime transport that is
    // intentionally absent from that isolated environment.
    if (process.env.NEXT_PUBLIC_E2E_DISABLE_REALTIME === "1") {
      return;
    }
    const unsubscribe = sharedClient.subscribe({
      onEvent: (payload) => callbackRef.current(payload),
      getResources: () => resourcesRef.current,
      onState: setConnectionState,
    });
    return () => {
      unsubscribe();
      setConnectionState("disconnected");
    };
  }, [resourceKey]);

  return connectionState;
}
