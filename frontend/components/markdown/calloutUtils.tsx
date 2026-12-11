"use client";

import {
  Children,
  cloneElement,
  isValidElement,
  type ReactElement,
  type ReactNode,
} from "react";
import {
  AlertTriangle,
  ChevronDown,
  Info,
  Lightbulb,
  ShieldAlert,
  Sparkles,
} from "lucide-react";

export type CalloutKind = "NOTE" | "TIP" | "IMPORTANT" | "WARNING" | "CAUTION" | "CARD";

export const CALLOUT_META: Record<
  CalloutKind,
  { label: string; border: string; bg: string; title: string; Icon: typeof Info }
> = {
  NOTE: {
    label: "Note",
    border: "border-sky-500/50 dark:border-sky-400/50",
    bg: "bg-sky-500/10 dark:bg-sky-400/10",
    title: "text-sky-700 dark:text-sky-300",
    Icon: Info,
  },
  TIP: {
    label: "Tip",
    border: "border-emerald-500/50 dark:border-emerald-400/50",
    bg: "bg-emerald-500/10 dark:bg-emerald-400/10",
    title: "text-emerald-700 dark:text-emerald-300",
    Icon: Lightbulb,
  },
  IMPORTANT: {
    label: "Important",
    border: "border-violet-500/50 dark:border-violet-400/50",
    bg: "bg-violet-500/10 dark:bg-violet-400/10",
    title: "text-violet-700 dark:text-violet-300",
    Icon: Sparkles,
  },
  WARNING: {
    label: "Warning",
    border: "border-amber-500/50 dark:border-amber-400/50",
    bg: "bg-amber-500/10 dark:bg-amber-400/10",
    title: "text-amber-700 dark:text-amber-300",
    Icon: AlertTriangle,
  },
  CAUTION: {
    label: "Caution",
    border: "border-rose-500/50 dark:border-rose-400/50",
    bg: "bg-rose-500/10 dark:bg-rose-400/10",
    title: "text-rose-700 dark:text-rose-300",
    Icon: ShieldAlert,
  },
  CARD: {
    label: "Highlight",
    border: "border-emerald-500/45",
    bg: "bg-emerald-500/10",
    title: "text-emerald-700 dark:text-emerald-300",
    Icon: Sparkles,
  },
};

export const PILL_TONES: Record<string, string> = {
  done: "border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:border-emerald-400/40 dark:bg-emerald-400/15 dark:text-emerald-200",
  ok: "border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:border-emerald-400/40 dark:bg-emerald-400/15 dark:text-emerald-200",
  success: "border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:border-emerald-400/40 dark:bg-emerald-400/15 dark:text-emerald-200",
  warn: "border-amber-500/40 bg-amber-500/15 text-amber-800 dark:border-amber-400/40 dark:bg-amber-400/15 dark:text-amber-200",
  warning: "border-amber-500/40 bg-amber-500/15 text-amber-800 dark:border-amber-400/40 dark:bg-amber-400/15 dark:text-amber-200",
  error: "border-rose-500/40 bg-rose-500/15 text-rose-800 dark:border-rose-400/40 dark:bg-rose-400/15 dark:text-rose-200",
  danger: "border-rose-500/40 bg-rose-500/15 text-rose-800 dark:border-rose-400/40 dark:bg-rose-400/15 dark:text-rose-200",
  info: "border-sky-500/40 bg-sky-500/15 text-sky-800 dark:border-sky-400/40 dark:bg-sky-400/15 dark:text-sky-200",
};

export function extractCalloutPrefix(
  node: ReactNode,
): { kind: CalloutKind | "DETAILS"; summary?: string; rest: ReactNode } | null {
  if (Array.isArray(node)) {
    const arr = Children.toArray(node);
    if (arr.length === 0) return null;
    const first = extractCalloutPrefix(arr[0]);
    if (!first) return null;
    const restItems = [first.rest, ...arr.slice(1)].filter(
      (item) => item !== "" && item !== null && item !== undefined,
    );
    return {
      kind: first.kind,
      summary: first.summary,
      rest: restItems.length > 0 ? <>{restItems}</> : null,
    };
  }
  if (typeof node === "string") {
    const detailsMatch = node.match(/^\s*\[!(DETAILS|COLLAPSE)\]\s*([^\n]*)\n?/i);
    if (detailsMatch) {
      return {
        kind: "DETAILS",
        summary: detailsMatch[2]?.trim() || "Details",
        rest: node.slice(detailsMatch[0].length),
      };
    }
    const match = node.match(/^\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION|CARD)\]\s*/i);
    if (!match) return null;
    return {
      kind: match[1].toUpperCase() as CalloutKind,
      rest: node.slice(match[0].length),
    };
  }
  if (isValidElement(node)) {
    const el = node as ReactElement<{ children?: ReactNode }>;
    const inner = Children.toArray(el.props.children);
    if (inner.length === 0) return null;
    const first = extractCalloutPrefix(inner[0]);
    if (!first) return null;
    const updatedChildren = [first.rest, ...inner.slice(1)].filter(
      (item) => item !== "" && item !== null && item !== undefined,
    );
    return {
      kind: first.kind,
      summary: first.summary,
      rest: updatedChildren.length > 0 ? cloneElement(el, undefined, ...updatedChildren) : null,
    };
  }
  return null;
}

export function renderCalloutOrBlockquote(
  children: ReactNode,
  blockquoteClassName = "border-glass-border border-l-primary/55 bg-primary/5 my-3 rounded-xl border border-l-4 px-4 py-3 not-italic [&_p:first-of-type]:before:content-none [&_p:last-of-type]:after:content-none [&>p:first-child]:mt-0 [&>p:last-child]:mb-0",
) {
  const nodes = Children.toArray(children);
  const firstIdx = nodes.findIndex((item) => typeof item !== "string" || item.trim().length > 0);
  if (firstIdx >= 0) {
    const parsed = extractCalloutPrefix(nodes[firstIdx]);
    if (parsed) {
      const bodyNodes = [
        ...nodes.slice(0, firstIdx),
        ...(parsed.rest ? [parsed.rest] : []),
        ...nodes.slice(firstIdx + 1),
      ];
      if (parsed.kind === "DETAILS") {
        return (
          <details
            data-callout-kind="DETAILS"
            className="border-glass-border bg-surface-1/70 dark:border-white/12 dark:bg-white/[0.03] my-3 rounded-xl border px-4 py-2.5"
          >
            <summary className="text-foreground/90 cursor-pointer list-none text-xs font-semibold select-none">
              <span className="inline-flex items-center gap-1.5">
                <ChevronDown size={13} className="text-emerald-600 dark:text-cyan-300" />
                {parsed.summary || "Details"}
              </span>
            </summary>
            <div className="border-glass-border mt-2.5 border-t pt-2.5 text-sm leading-relaxed dark:border-white/8 [&>p:last-child]:mb-0">
              {bodyNodes}
            </div>
          </details>
        );
      }
      const meta = CALLOUT_META[parsed.kind];
      const CalloutIcon = meta.Icon;
      return (
        <div
          data-callout-kind={parsed.kind}
          className={`border-glass-border my-3 rounded-xl border border-l-4 ${meta.border} ${meta.bg} px-4 py-3`}
        >
          <div
            className={`mb-1.5 flex items-center gap-2 text-xs font-bold tracking-wide uppercase ${meta.title}`}
          >
            <CalloutIcon size={14} />
            <span>{meta.label}</span>
          </div>
          <div className="not-italic text-sm leading-relaxed [&_p:first-of-type]:before:content-none [&_p:last-of-type]:after:content-none [&>p:last-child]:mb-0">
            {bodyNodes}
          </div>
        </div>
      );
    }
  }
  return <blockquote className={blockquoteClassName}>{children}</blockquote>;
}

export function renderInlineStatusPill(raw: string): ReactNode | null {
  const match = raw.match(/^(?:pill|badge):([a-z0-9_-]+)(?::(.+))?$/i);
  if (!match) return null;
  const toneKey = match[1].toLowerCase();
  const label = (match[2] ?? match[1]).trim();
  const toneClass =
    PILL_TONES[toneKey] ??
    "border-glass-border bg-surface-2/70 text-foreground/90 dark:border-white/20 dark:bg-white/10";
  return (
    <span
      data-status-pill={toneKey}
      className={`mx-0.5 inline-flex items-center rounded-full border px-2 py-0.5 align-middle text-[11px] font-semibold ${toneClass}`}
    >
      {label}
    </span>
  );
}

export function KbdKeycap({ label }: { label: string }) {
  return (
    <kbd className="border-glass-border bg-surface-2/80 text-foreground mx-0.5 inline-flex items-center rounded-md border px-1.5 py-0.5 font-mono text-[11px] font-semibold shadow-xs dark:bg-white/10">
      {label}
    </kbd>
  );
}
