"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, Radar } from "lucide-react";

import { RadarChart, type RadarChartProps } from "@/components/ui/radar-chart";

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

export function parseRadarChartPayload(source: string): RadarChartProps | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return null;
  }

  const record = parsed as Record<string, unknown>;
  if (!Array.isArray(record.data) || record.data.length === 0) {
    return null;
  }

  const rows = record.data.filter(
    (row): row is Record<string, string | number> =>
      Boolean(row) && typeof row === "object" && !Array.isArray(row),
  );
  if (rows.length === 0) return null;

  const firstRow = rows[0];
  const allKeys = Object.keys(firstRow);

  const angleKey =
    asString(record.angleKey) ??
    asString(record.angle_key) ??
    allKeys.find((k) => typeof firstRow[k] === "string") ??
    allKeys[0];

  if (!angleKey) return null;

  let valueKeys: string | string[] | undefined;
  if (typeof record.valueKeys === "string") {
    valueKeys = record.valueKeys;
  } else if (Array.isArray(record.valueKeys)) {
    valueKeys = record.valueKeys.filter((k): k is string => typeof k === "string");
  } else if (Array.isArray(record.value_keys)) {
    valueKeys = record.value_keys.filter((k): k is string => typeof k === "string");
  } else {
    valueKeys = allKeys.filter(
      (k) => k !== angleKey && typeof firstRow[k] === "number",
    );
  }

  if (
    !valueKeys ||
    (Array.isArray(valueKeys) && valueKeys.length === 0)
  ) {
    return null;
  }

  const colors = Array.isArray(record.colors)
    ? record.colors.filter((c): c is string => typeof c === "string")
    : undefined;

  return {
    data: rows,
    angleKey,
    valueKeys,
    title: asString(record.title),
    description: asString(record.description),
    footer: asString(record.footer),
    colors: colors && colors.length > 0 ? colors : undefined,
  };
}

export interface SharedRadarChartBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedRadarChartBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedRadarChartBlockProps) {
  const payload = useMemo(() => parseRadarChartPayload(source), [source]);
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
          Rendering radar chart...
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
      data-radar-chart-block="true"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-900/10 bg-slate-900/[0.03] px-3.5 py-2.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Radar className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Radar Comparison"}</span>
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
            aria-label="Copy radar chart JSON"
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
        <div className="flex justify-center p-3.5">
          <RadarChart
            data={payload.data}
            angleKey={payload.angleKey}
            valueKeys={payload.valueKeys}
            ariaLabel={payload.title}
            description={payload.description}
            footer={payload.footer}
            colors={payload.colors}
            className="border-0 bg-transparent p-0 shadow-none dark:bg-transparent"
          />
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
