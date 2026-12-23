"use client";

import { useCallback, useEffect, useRef } from "react";

import { useVoiceAssistant } from "@/app/context/VoiceAssistantContext";
import { useRealtimeEvents } from "@/lib/realtime";

type AutomationAnnouncement = {
  text: string;
  receivedAt: number;
};

const MAX_ANNOUNCEMENT_AGE_MS = 120_000;

/**
 * Speaks automation outcomes through Aevora when she is active.
 *
 * Automation runs publish a realtime event on completion/failure. When
 * Aevora's voice mode is on (overlay open, minimized, or live mic), the
 * announcement is queued behind anything she is currently saying and then
 * spoken with her normal voice. When she is off, nothing is spoken — the
 * durable notification centre entry and its popup remain the delivery path.
 */
export function AutomationAnnouncer() {
  const ctx = useVoiceAssistant();
  const queueRef = useRef<AutomationAnnouncement[]>([]);
  const seenRef = useRef<Set<string>>(new Set());
  const speakingRef = useRef(false);
  const voiceActiveRef = useRef(false);
  const orbStateRef = useRef<string | undefined>(undefined);
  const speakTextRef = useRef<((text: string) => Promise<void>) | null>(null);

  useEffect(() => {
    voiceActiveRef.current = Boolean(ctx?.voiceModeActive);
    orbStateRef.current = ctx?.orbState;
    speakTextRef.current = ctx?.speakText ?? null;
  }, [ctx]);

  const processQueue = useCallback(async () => {
    if (speakingRef.current) return;
    if (!voiceActiveRef.current) return;
    if (orbStateRef.current === "speaking") return;

    const now = Date.now();
    while (
      queueRef.current.length > 0 &&
      now - queueRef.current[0].receivedAt > MAX_ANNOUNCEMENT_AGE_MS
    ) {
      queueRef.current.shift();
    }
    const next = queueRef.current.shift();
    if (!next || !speakTextRef.current) return;

    speakingRef.current = true;
    try {
      await speakTextRef.current(next.text);
    } catch {
      // Speech is best-effort; the notification centre entry still exists.
    } finally {
      speakingRef.current = false;
    }
    // The orb-state effect re-runs when speech ends and processes the next
    // queued announcement.
  }, []);

  useRealtimeEvents(
    useCallback(
      (event) => {
        if (event.resource !== "automations") return;
        if (
          !event.type.startsWith("automation_") &&
          !event.type.startsWith("proactive_")
        ) {
          return;
        }
        const data = event.data ?? {};
        const speechText =
          typeof data.speech_text === "string" ? data.speech_text.trim() : "";
        if (!speechText) return;
        const dedupeKey =
          event.event_id ??
          `${String(data.run_id ?? "")}:${event.type}:${String(data.automation_id ?? "")}`;
        if (seenRef.current.has(dedupeKey)) return;
        seenRef.current.add(dedupeKey);
        queueRef.current.push({ text: speechText, receivedAt: Date.now() });
        void processQueue();
      },
      [processQueue],
    ),
    ["automations"],
  );

  const voiceModeActive = Boolean(ctx?.voiceModeActive);
  const orbState = ctx?.orbState;
  useEffect(() => {
    void processQueue();
  }, [voiceModeActive, orbState, processQueue]);

  return null;
}
