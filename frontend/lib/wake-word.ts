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
  "hello aevora",
  "ok aevora",
  "okay aevora",
  "yo aevora",
  "aevora",
  "hey avora",
  "hi avora",
  "ok avora",
  "okay avora",
  "avora",
  "hey evora",
  "hi evora",
  "evora",
  "hey ayvora",
  "ayvora",
  "hey aivora",
  "aivora",
  "ai vora",
  "a vora",
  "hey avera",
  "avera",
  "hey evera",
  "evera",
] as const;

function normalizeWakeText(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function buildWakePhraseList(customNames?: readonly string[]): string[] {
  const base: string[] = [...WAKE_WORD_PHRASES];
  for (const raw of customNames ?? []) {
    const clean = normalizeWakeText(raw);
    if (!clean || clean.length < 2) continue;
    base.push(`hey ${clean}`, `hi ${clean}`, `ok ${clean}`, `okay ${clean}`, clean);
  }
  // Match longer phrases first so "hey aevora" is stripped before "aevora".
  return Array.from(new Set(base)).sort((a, b) => b.length - a.length);
}

export function matchesAevoraWakeWord(
  transcript: string,
  customNames?: readonly string[],
): boolean {
  const normalized = normalizeWakeText(transcript);
  if (!normalized) return false;
  return buildWakePhraseList(customNames).some(
    (phrase) =>
      normalized === phrase ||
      normalized.startsWith(`${phrase} `) ||
      normalized.endsWith(` ${phrase}`) ||
      normalized.includes(` ${phrase} `),
  );
}

export function extractCommandAfterWakeWord(
  transcript: string,
  customNames?: readonly string[],
): string {
  const normalized = normalizeWakeText(transcript);
  if (!normalized) return "";
  for (const phrase of buildWakePhraseList(customNames)) {
    if (normalized === phrase) return "";
    if (normalized.startsWith(`${phrase} `)) {
      return normalized.slice(phrase.length).trim();
    }
    const marker = ` ${phrase} `;
    const idx = normalized.indexOf(marker);
    if (idx >= 0) {
      return normalized.slice(idx + marker.length).trim();
    }
  }
  return "";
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

export interface WakeWordListenerOptions {
  onWake: (phrase: string, trailingCommand: string) => void;
  onError?: (error: string) => void;
  customNames?: readonly string[];
  cooldownMs?: number;
}

export class AevoraWakeWordListener {
  private recognition: SpeechRecognitionLike | null = null;
  private active = false;
  private lastTriggerAt = 0;
  private restartTimer: ReturnType<typeof setTimeout> | null = null;
  private consecutiveEmptyRestarts = 0;
  private readonly onWakeHandler: (phrase: string, trailingCommand: string) => void;
  private readonly onErrorHandler?: (error: string) => void;
  private readonly customNames: readonly string[];
  private readonly cooldownMs: number;

  constructor(onWakeOrOptions: ((phrase: string) => void) | WakeWordListenerOptions) {
    if (typeof onWakeOrOptions === "function") {
      this.onWakeHandler = (phrase) => onWakeOrOptions(phrase);
      this.customNames = [];
      this.cooldownMs = 1500;
    } else {
      this.onWakeHandler = onWakeOrOptions.onWake;
      this.onErrorHandler = onWakeOrOptions.onError;
      this.customNames = onWakeOrOptions.customNames ?? [];
      this.cooldownMs = onWakeOrOptions.cooldownMs ?? 1500;
    }
  }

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
      rec.lang =
        (typeof navigator !== "undefined" && navigator.language) || "en-US";
      rec.onresult = (event) => {
        this.consecutiveEmptyRestarts = 0;
        const now = Date.now();
        if (now - this.lastTriggerAt < this.cooldownMs) return;
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const transcript = event.results[i]?.[0]?.transcript || "";
          if (matchesAevoraWakeWord(transcript, this.customNames)) {
            this.lastTriggerAt = now;
            const trailing = extractCommandAfterWakeWord(transcript, this.customNames);
            this.onWakeHandler(transcript.trim(), trailing);
            break;
          }
        }
      };
      rec.onerror = (err) => {
        const code = String(err?.error || "");
        if (code) {
          this.onErrorHandler?.(code);
        }
        // Stop immediately on fatal/environment errors so Chromium/Linux does not
        // acquire and release the OS microphone in a tight restart loop.
        if (
          code === "not-allowed" ||
          code === "service-not-allowed" ||
          code === "audio-capture" ||
          code === "network"
        ) {
          this.stop();
        }
      };
      rec.onend = () => {
        if (!this.active) return;
        this.consecutiveEmptyRestarts += 1;
        if (this.consecutiveEmptyRestarts > 5) {
          this.stop();
          return;
        }
        if (this.restartTimer !== null) {
          clearTimeout(this.restartTimer);
        }
        this.restartTimer = setTimeout(() => {
          this.restartTimer = null;
          if (this.active && this.recognition) {
            try {
              this.recognition.start();
            } catch {
              this.stop();
            }
          }
        }, 800);
      };
      this.consecutiveEmptyRestarts = 0;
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
    if (this.restartTimer !== null) {
      clearTimeout(this.restartTimer);
      this.restartTimer = null;
    }
    if (this.recognition) {
      try {
        this.recognition.onerror = null;
        this.recognition.onresult = null;
        this.recognition.onend = null;
        this.recognition.stop();
      } catch {
        // Ignore stop errors
      }
      this.recognition = null;
    }
  }
}
