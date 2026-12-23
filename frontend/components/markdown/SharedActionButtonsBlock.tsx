"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, MousePointerClick } from "lucide-react";

import {
  RaisedButton,
  type RaisedButtonSize,
} from "@/components/ui/raised-button";

export interface ParsedActionButtonItem {
  id: string;
  label: string;
  color?: string;
  size: RaisedButtonSize;
  href?: string;
}

export interface ParsedActionButtonsPayload {
  title?: string;
  buttons: ParsedActionButtonItem[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asSize(value: unknown): RaisedButtonSize {
  return value === "sm" || value === "lg" || value === "icon" ? value : "default";
}

function normalizeButton(
  raw: unknown,
  index: number,
): ParsedActionButtonItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;
  const label = asString(item.label) ?? asString(item.title) ?? asString(item.text);
  if (!label) return null;

  return {
    id: asString(item.id) ?? `cta-${index}`,
    label,
    color: asString(item.color),
    size: asSize(item.size),
    href: asString(item.href ?? item.url),
  };
}

export function parseActionButtonsPayload(
  source: string,
): ParsedActionButtonsPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const buttons = parsed
      .map((item, idx) => normalizeButton(item, idx))
      .filter((item): item is ParsedActionButtonItem => item !== null);
    return buttons.length > 0 ? { buttons } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    const rawList = Array.isArray(record.buttons)
      ? record.buttons
      : Array.isArray(record.actions)
        ? record.actions
        : null;
    if (rawList) {
      const buttons = rawList
        .map((item, idx) => normalizeButton(item, idx))
        .filter((item): item is ParsedActionButtonItem => item !== null);
      if (buttons.length === 0) return null;
      return {
        title: asString(record.title),
        buttons,
      };
    }

    const single = normalizeButton(record, 0);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        buttons: [single],
      };
    }
  }

  return null;
}

export interface SharedActionButtonsBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedActionButtonsBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedActionButtonsBlockProps) {
  const payload = useMemo(() => parseActionButtonsPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const [clickedLabel, setClickedLabel] = useState<string | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering action buttons...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-action-buttons-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <MousePointerClick className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Actions"}</span>
          {clickedLabel && (
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
              Triggered: {clickedLabel}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-border/80 bg-surface-1/75 p-0.5 dark:border-white/12 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Code2 className="h-3 w-3" />
              <span>Code</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-border/80 bg-surface-1/75 px-2 py-0 text-[11px] leading-none font-medium text-slate-700 transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy action buttons JSON"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {viewMode === "preview" ? (
        <div className="flex flex-wrap items-center gap-2.5 p-4">
          {payload.buttons.map((btn) => (
            <RaisedButton
              key={btn.id}
              color={btn.color}
              size={btn.size}
              onClick={() => {
                setClickedLabel(btn.label);
                if (btn.href && typeof window !== "undefined") {
                  window.open(btn.href, "_blank", "noopener,noreferrer");
                }
              }}
            >
              {btn.label}
            </RaisedButton>
          ))}
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
