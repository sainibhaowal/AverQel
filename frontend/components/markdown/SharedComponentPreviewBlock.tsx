"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, Sparkles } from "lucide-react";

import {
  ComponentPreviewTooltip,
  type PreviewTooltipSide,
} from "@/components/ui/component-preview-tooltip";

export interface ParsedPreviewTooltipItem {
  id: string;
  componentName: string;
  label: string;
  side: PreviewTooltipSide;
  width?: number;
  height?: number;
  scale?: number;
}

export interface ParsedPreviewTooltipPayload {
  title?: string;
  items: ParsedPreviewTooltipItem[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function asSide(value: unknown): PreviewTooltipSide {
  return value === "top" || value === "right" || value === "bottom" || value === "left"
    ? value
    : "top";
}

function normalizeItem(raw: unknown, index: number): ParsedPreviewTooltipItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;

  const componentName =
    asString(item.componentName) ??
    asString(item.component_name) ??
    asString(item.component);

  if (!componentName) return null;

  const label =
    asString(item.label) ??
    asString(item.title) ??
    `Hover me: ${componentName}`;

  return {
    id: asString(item.id) ?? `preview-tooltip-${index}`,
    componentName,
    label,
    side: asSide(item.side),
    width: asNumber(item.width),
    height: asNumber(item.height),
    scale: asNumber(item.scale),
  };
}

export function parseComponentPreviewPayload(
  source: string,
): ParsedPreviewTooltipPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const items = parsed
      .map((item, idx) => normalizeItem(item, idx))
      .filter((item): item is ParsedPreviewTooltipItem => item !== null);
    return items.length > 0 ? { items } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    if (Array.isArray(record.items)) {
      const items = record.items
        .map((item, idx) => normalizeItem(item, idx))
        .filter((item): item is ParsedPreviewTooltipItem => item !== null);
      if (items.length === 0) return null;
      return {
        title: asString(record.title),
        items,
      };
    }

    const single = normalizeItem(record, 0);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        items: [single],
      };
    }
  }

  return null;
}

export interface SharedComponentPreviewBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedComponentPreviewBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedComponentPreviewBlockProps) {
  const payload = useMemo(() => parseComponentPreviewPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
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
          Rendering component previews...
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
      data-component-preview-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Sparkles className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Component Previews"}</span>
          <span className="rounded-full border border-border/70 bg-surface-1/75 px-2 py-0.5 text-[10px] font-medium text-slate-600 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-400">
            {payload.items.length} {payload.items.length === 1 ? "item" : "items"}
          </span>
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
            aria-label="Copy component preview JSON"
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
        <div className="flex flex-wrap gap-3 p-4">
          {payload.items.map((item) => (
            <ComponentPreviewTooltip
              key={item.id}
              componentName={item.componentName}
              side={item.side}
              width={item.width}
              height={item.height}
              scale={item.scale}
            >
              <button
                type="button"
                className="rounded-lg border border-border/70 bg-slate-100/90 px-4 py-2 text-sm font-medium text-slate-800 transition-colors hover:bg-slate-200/90 dark:border-white/10 dark:bg-zinc-800/90 dark:text-zinc-100 dark:hover:bg-zinc-700"
              >
                {item.label}
              </button>
            </ComponentPreviewTooltip>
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
