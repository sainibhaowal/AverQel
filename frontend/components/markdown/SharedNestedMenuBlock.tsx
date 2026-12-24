"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, Menu } from "lucide-react";

import {
  NestedMenu,
  type NestedMenuItem,
  type NestedMenuSectionProps,
} from "@/components/ui/nested-menu";

export interface ParsedNestedMenuPayload {
  title?: string;
  triggerLabel: string;
  sections: NestedMenuSectionProps[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function normalizeMenuItem(
  raw: unknown,
  index: number,
  onSelectItem: (label: string) => void,
): NestedMenuItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;
  const label = asString(item.label) ?? asString(item.title);
  if (!label) return null;

  const rawSubmenu = Array.isArray(item.submenuItems)
    ? item.submenuItems
    : Array.isArray(item.items)
      ? item.items
      : [];

  const submenuItems = rawSubmenu
    .map((sub, subIdx) => normalizeMenuItem(sub, subIdx, onSelectItem))
    .filter((sub): sub is NestedMenuItem => sub !== null);

  const hasSubmenu =
    typeof item.hasSubmenu === "boolean"
      ? item.hasSubmenu
      : submenuItems.length > 0;

  return {
    key: asString(item.key) ?? `menu-item-${index}-${label}`,
    label,
    hasSubmenu,
    submenuItems: submenuItems.length > 0 ? submenuItems : undefined,
    variant: item.variant === "danger" ? "danger" : "default",
    iconColor: asString(item.iconColor),
    separator: typeof item.separator === "boolean" ? item.separator : undefined,
    onSelect: () => onSelectItem(label),
  };
}

export function parseNestedMenuPayload(
  source: string,
  onSelectItem: (label: string) => void,
): ParsedNestedMenuPayload | null {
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
  if (!Array.isArray(record.sections)) return null;

  const sections: NestedMenuSectionProps[] = record.sections
    .map((rawSection): NestedMenuSectionProps | null => {
      if (!rawSection || typeof rawSection !== "object" || Array.isArray(rawSection)) {
        return null;
      }
      const sec = rawSection as Record<string, unknown>;
      const rawItems = Array.isArray(sec.items) ? sec.items : [];
      const items = rawItems
        .map((item, idx) => normalizeMenuItem(item, idx, onSelectItem))
        .filter((item): item is NestedMenuItem => item !== null);
      if (items.length === 0) return null;

      return {
        title: asString(sec.title),
        items,
        showDivider:
          typeof sec.showDivider === "boolean" ? sec.showDivider : undefined,
      };
    })
    .filter((sec): sec is NestedMenuSectionProps => sec !== null);

  if (sections.length === 0) return null;

  return {
    title: asString(record.title),
    triggerLabel: asString(record.triggerLabel) ?? "Open Menu",
    sections,
  };
}

export interface SharedNestedMenuBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedNestedMenuBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedNestedMenuBlockProps) {
  const [selectedAction, setSelectedAction] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  const payload = useMemo(
    () => parseNestedMenuPayload(source, (label) => setSelectedAction(label)),
    [source],
  );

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
          Rendering interactive menu...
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
      data-nested-menu-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Menu className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Nested Menu"}</span>
          {selectedAction && (
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
              Selected: {selectedAction}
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
            aria-label="Copy nested menu JSON"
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
        <div className="flex items-center justify-start p-4">
          <NestedMenu
            sections={payload.sections}
            side="bottom"
            align="start"
            trigger={
              <button
                type="button"
                className="inline-flex items-center gap-2 rounded-xl border border-border/80 bg-surface-0/95 px-3.5 py-2 text-xs font-semibold text-slate-800 shadow-sm transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-zinc-800/90 dark:text-zinc-100 dark:hover:bg-zinc-700"
              >
                <Menu className="h-3.5 w-3.5" />
                <span>{payload.triggerLabel}</span>
              </button>
            }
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
