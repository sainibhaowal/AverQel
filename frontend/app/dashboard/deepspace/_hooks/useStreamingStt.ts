"use client";

import { useCallback, useEffect, useRef } from "react";
import { fetchWithAuth, getApiBaseUrl } from "@/lib/api";

export type StreamingSttCallbacks = {
  onReady?: () => void;
  onInterim: (text: string) => void;
  onFinal: (text: string) => void;
  onLevel?: (level: number) => void;
  onError: (message: string) => void;
  onClose?: () => void;
};

function buildSttWebSocketUrl(ticket: string): string | null {
  if (typeof window === "undefined" || typeof WebSocket === "undefined") return null;
  const url = new URL(`${getApiBaseUrl().replace(/\/+$/, "")}/deepspace/stt/stream`, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("ticket", ticket);
  return url.toString();
}

export function useStreamingStt(callbacks: StreamingSttCallbacks) {
  const callbacksRef = useRef(callbacks);
  useEffect(() => {
    callbacksRef.current = callbacks;
  }, [callbacks]);

  const socketRef = useRef<WebSocket | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const pausedRef = useRef(false);
  const activeRef = useRef(false);

  const cleanupResources = useCallback(async (sendStop: boolean) => {
    activeRef.current = false;
    pausedRef.current = false;

    const worklet = workletNodeRef.current;
    workletNodeRef.current = null;
    if (worklet) {
      worklet.port.onmessage = null;
      try {
        worklet.disconnect();
      } catch {
        // Ignore disconnect errors during teardown.
      }
    }

    const ctx = audioContextRef.current;
    audioContextRef.current = null;
    if (ctx) {
      try {
        await ctx.close();
      } catch {
        // Ignore close errors during teardown.
      }
    }

    const stream = mediaStreamRef.current;
    mediaStreamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors.
        }
      }
    }

    const socket = socketRef.current;
    socketRef.current = null;
    if (socket) {
      if (sendStop && socket.readyState === WebSocket.OPEN) {
        try {
          socket.send(JSON.stringify({ type: "stop" }));
        } catch {
          // Ignore send errors during teardown.
        }
      }
      try {
        socket.close(1000);
      } catch {
        // Ignore close errors.
      }
    }

    callbacksRef.current.onLevel?.(0);
  }, []);

  useEffect(() => {
    return () => {
      void cleanupResources(false);
    };
  }, [cleanupResources]);

  const start = useCallback(async (): Promise<boolean> => {
    if (activeRef.current) return true;
    if (typeof window === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      callbacksRef.current.onError("Microphone capture is not available in this browser.");
      return false;
    }

    let stream: MediaStream | null = null;
    let audioContext: AudioContext | null = null;
    let socket: WebSocket | null = null;

    try {
      // Start ticket authorization and mic/AudioWorklet capture in parallel so
      // zero opening words are lost while the WebSocket handshake completes.
      const ticketPromise = (async () => {
        const ticketRes = await fetchWithAuth("/deepspace/stt/ticket", { method: "POST" });
        if (!ticketRes.ok) {
          throw new Error("Could not authorize voice dictation session.");
        }
        const ticketData = (await ticketRes.json()) as { ticket?: unknown };
        if (typeof ticketData.ticket !== "string" || !ticketData.ticket) {
          throw new Error("Invalid STT ticket response.");
        }
        const wsUrl = buildSttWebSocketUrl(ticketData.ticket);
        if (!wsUrl) {
          throw new Error("WebSocket is not supported in this browser.");
        }
        return wsUrl;
      })();

      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;

      const micPromise = (async () => {
        const micStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            channelCount: 1,
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        mediaStreamRef.current = micStream;

        let ctx: AudioContext;
        try {
          ctx = new AudioCtx({ sampleRate: 16000 });
        } catch {
          ctx = new AudioCtx();
        }
        audioContextRef.current = ctx;
        if (ctx.state === "suspended") {
          await ctx.resume();
        }
        if (!ctx.audioWorklet) {
          throw new Error("AudioWorklet is not supported in this browser.");
        }
        await ctx.audioWorklet.addModule("/worklets/stt-pcm-processor.js");
        return { micStream, ctx };
      })();

      const { micStream, ctx } = await micPromise;
      stream = micStream;
      audioContext = ctx;

      const source = audioContext.createMediaStreamSource(stream);
      const workletNode = new AudioWorkletNode(audioContext, "stt-pcm-processor", {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        channelCount: 1,
      });
      const silentGain = audioContext.createGain();
      silentGain.gain.value = 0;
      workletNodeRef.current = workletNode;
      pausedRef.current = false;
      activeRef.current = true;

      let socketReady = false;
      const preReadyChunks: ArrayBuffer[] = [];

      workletNode.port.onmessage = (event) => {
        const payload = event.data as { pcmBuffer?: ArrayBuffer; level?: number } | undefined;
        if (!payload || pausedRef.current || !activeRef.current) return;
        if (typeof payload.level === "number") {
          callbacksRef.current.onLevel?.(payload.level);
        }
        if (payload.pcmBuffer) {
          if (socketReady && socketRef.current?.readyState === WebSocket.OPEN) {
            socketRef.current.send(payload.pcmBuffer);
          } else if (preReadyChunks.length < 100) {
            preReadyChunks.push(payload.pcmBuffer);
          }
        }
      };

      source.connect(workletNode);
      workletNode.connect(silentGain);
      silentGain.connect(audioContext.destination);

      const wsUrl = await ticketPromise;
      socket = new WebSocket(wsUrl);
      socket.binaryType = "arraybuffer";
      socketRef.current = socket;

      await new Promise<void>((resolve, reject) => {
        let settled = false;
        const timeout = window.setTimeout(() => {
          if (!settled) {
            settled = true;
            reject(new Error("Timed out connecting to offline STT service."));
          }
        }, 12_000);

        socket!.onmessage = (event) => {
          try {
            const msg = JSON.parse(String(event.data)) as {
              type?: string;
              text?: string;
              message?: string;
            };
            if (msg.type === "ready") {
              socketReady = true;
              while (preReadyChunks.length > 0 && socket?.readyState === WebSocket.OPEN) {
                const buffered = preReadyChunks.shift();
                if (buffered) socket.send(buffered);
              }
              if (!settled) {
                settled = true;
                window.clearTimeout(timeout);
                callbacksRef.current.onReady?.();
                resolve();
              }
              return;
            }
            if (msg.type === "interim" && typeof msg.text === "string") {
              callbacksRef.current.onInterim(msg.text);
              return;
            }
            if (msg.type === "final" && typeof msg.text === "string") {
              callbacksRef.current.onFinal(msg.text);
              return;
            }
            if (msg.type === "error") {
              const errMsg = msg.message || "Offline STT error.";
              if (!settled) {
                settled = true;
                window.clearTimeout(timeout);
                reject(new Error(errMsg));
              } else {
                callbacksRef.current.onError(errMsg);
              }
            }
          } catch {
            // Ignore malformed JSON frames.
          }
        };

        socket!.onerror = () => {
          if (!settled) {
            settled = true;
            window.clearTimeout(timeout);
            reject(new Error("Failed to connect to offline STT WebSocket."));
          }
        };

        socket!.onclose = () => {
          if (!settled) {
            settled = true;
            window.clearTimeout(timeout);
            reject(new Error("Offline STT connection closed before ready."));
          } else if (activeRef.current) {
            void cleanupResources(false);
            callbacksRef.current.onClose?.();
          }
        };
      });

      return true;
    } catch (err) {
      await cleanupResources(false);
      const message = err instanceof Error ? err.message : "Could not start offline STT.";
      callbacksRef.current.onError(message);
      return false;
    }
  }, [cleanupResources]);

  const setPaused = useCallback((paused: boolean) => {
    pausedRef.current = paused;
    workletNodeRef.current?.port.postMessage({ paused });
    if (paused && socketRef.current?.readyState === WebSocket.OPEN) {
      try {
        socketRef.current.send(JSON.stringify({ type: "flush" }));
      } catch {
        // Ignore flush send failure.
      }
      callbacksRef.current.onLevel?.(0);
    }
  }, []);

  const stop = useCallback(async () => {
    await cleanupResources(true);
  }, [cleanupResources]);

  return { start, setPaused, stop };
}
