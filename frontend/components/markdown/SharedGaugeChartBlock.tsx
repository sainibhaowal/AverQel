"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, Gauge } from "lucide-react";

import { GaugeChart, type GaugeChartProps } from "@/components/ui/gauge-chart";

export interface ParsedGaugePayload {
  title?: string;
  gauges: GaugeChartProps[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function normalizeGauge(raw: unknown): GaugeChartProps | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;
  const value = asNumber(item.value ?? item.score);
  if (value === undefined) return null;

  return {
    value,
    max: asNumber(item.max),
    unit: asString(item.unit),
    label: asString(item.label ?? item.title ?? item.name),
    subtitle: asString(item.subtitle ?? item.description),
  };
}

export function parseGaugePayload(source: string): ParsedGaugePayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const gauges = parsed
      .map((item) => normalizeGauge(item))
      .filter((item): item is GaugeChartProps => item !== null);
    return gauges.length > 0 ? { gauges } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    const rawList = Array.isArray(record.gauges)
      ? record.gauges
      : Array.isArray(record.items)
        ? record.items
        : null;
    if (rawList) {
      const gauges = rawList
        .map((item) => normalizeGauge(item))
        .filter((item): item is GaugeChartProps => item !== null);
      if (gauges.length === 0) return null;
      return {
        title: asString(record.title),
        gauges,
      };
    }

    const single = normalizeGauge(record);
    if (single) {
      return {
        title:
          asString(record.blockTitle) ??
          asString(record.header) ??
          asString(record.title) ??
          single.label,
        gauges: [single],
      };
    }
  }

  return null;
}

export interface SharedGaugeChartBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedGaugeChartBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedGaugeChartBlockProps) {
  const payload = useMemo(() => parseGaugePayload(source), [source]);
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
        <div className="my-4 rounded-2xl border border-slate-900/10 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering gauge meter...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-slate-900/10 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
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
      className="my-4 overflow-hidden rounded-2xl border border-slate-900/12 bg-white/70 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-gauge-block="true"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-900/10 bg-slate-900/[0.03] px-3.5 py-2.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Gauge className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Score Gauge"}</span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex rounded-lg border border-slate-900/10 bg-white/80 p-0.5 dark:border-white/10 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-sky-600 text-white dark:bg-sky-500"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-sky-600 text-white dark:bg-sky-500"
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
            className="inline-flex items-center gap-1 rounded-lg border border-slate-900/10 bg-white/80 px-2.5 py-1 text-[11px] font-medium text-slate-700 transition-colors hover:bg-white dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy gauge JSON"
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
        <div className="flex flex-wrap justify-center gap-3 p-3.5">
          {payload.gauges.map((gauge, idx) => (
            <GaugeChart key={`${gauge.label ?? "gauge"}-${idx}`} {...gauge} />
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
