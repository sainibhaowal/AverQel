"use client";

/**
 * On-device wake-word detector for Aevora.
 * Recognizes "Hey Aevora", "Hi Aevora", and "Aevora" (plus common phonetic variants)
 * locally in the browser / Electron renderer without sending audio to external servers.
 */

export const AEVORA_WAKE_WORD_STORAGE_KEY = "averqel.aevora.wakeWordEnabled";
export const AEVORA_WAKE_WORD_EVENT = "averqel:aevora-wake-word";

export const WAKE_WORD_PHRASES = [
  "hey aevora",
  "hi aevora",
  "aevora",
  "hey avora",
  "hi avora",
  "avora",
] as const;

export function matchesAevoraWakeWord(transcript: string): boolean {
  const normalized = transcript
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!normalized) return false;
  return WAKE_WORD_PHRASES.some(
    (phrase) =>
      normalized === phrase ||
      normalized.startsWith(`${phrase} `) ||
      normalized.endsWith(` ${phrase}`) ||
      normalized.includes(` ${phrase} `),
  );
}

export function isWakeWordSupported(): boolean {
  if (typeof window === "undefined") return false;
  const win = window as unknown as Record<string, unknown>;
  return Boolean(win.SpeechRecognition || win.webkitSpeechRecognition);
}

export function loadWakeWordEnabled(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(AEVORA_WAKE_WORD_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function saveWakeWordEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(AEVORA_WAKE_WORD_STORAGE_KEY, enabled ? "true" : "false");
    window.dispatchEvent(new CustomEvent(AEVORA_WAKE_WORD_EVENT, { detail: { enabled } }));
  } catch {
    // Ignore storage quota errors
  }
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
  isFinal: boolean;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export class AevoraWakeWordListener {
  private recognition: SpeechRecognitionLike | null = null;
  private active = false;
  private lastTriggerAt = 0;

  constructor(private readonly onWake: (phrase: string) => void) {}

  start(): boolean {
    if (this.active || !isWakeWordSupported()) return false;
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Ctor) return false;

    try {
      const rec = new Ctor();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = "en-US";
      rec.onresult = (event) => {
        const now = Date.now();
        if (now - this.lastTriggerAt < 2500) return;
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const transcript = event.results[i]?.[0]?.transcript || "";
          if (matchesAevoraWakeWord(transcript)) {
            this.lastTriggerAt = now;
            this.onWake(transcript.trim());
            break;
          }
        }
      };
      rec.onerror = (err) => {
        if (err?.error === "not-allowed" || err?.error === "service-not-allowed") {
          this.stop();
        }
      };
      rec.onend = () => {
        if (this.active) {
          setTimeout(() => {
            if (this.active && this.recognition) {
              try {
                this.recognition.start();
              } catch {
                // Already started or blocked
              }
            }
          }, 400);
        }
      };
      this.recognition = rec;
      this.active = true;
      rec.start();
      return true;
    } catch {
      this.active = false;
      this.recognition = null;
      return false;
    }
  }

  stop(): void {
    this.active = false;
    if (this.recognition) {
      try {
        this.recognition.onend = null;
        this.recognition.stop();
      } catch {
        // Ignore stop errors
      }
      this.recognition = null;
    }
  }
}
