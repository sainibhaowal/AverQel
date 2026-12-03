"use client";

import {
  Children,
  cloneElement,
  isValidElement,
  memo,
  useMemo,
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
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import AdaptiveMarkdownTable from "@/app/dashboard/_components/AdaptiveMarkdownTable";
import {
  AsciiDiagramPreview,
  DiffPreview,
  isAsciiDiagram,
} from "@/app/dashboard/_components/RichCodePreviews";
import { renderHighlightedCode } from "@/app/dashboard/query/_components/CodeBlock";
import MarkdownRenderer from "@/app/dashboard/query/_components/MarkdownRenderer";
import { normalizeMarkdown } from "@/app/dashboard/query/_lib/markdown";
import WidgetBlock from "./WidgetBlock";

type CalloutKind = "NOTE" | "TIP" | "IMPORTANT" | "WARNING" | "CAUTION";

const CALLOUT_META: Record<
  CalloutKind,
  { label: string; border: string; bg: string; title: string; Icon: typeof Info }
> = {
  NOTE: {
    label: "Note",
    border: "border-sky-400/50",
    bg: "bg-sky-400/10",
    title: "text-sky-300",
    Icon: Info,
  },
  TIP: {
    label: "Tip",
    border: "border-emerald-400/50",
    bg: "bg-emerald-400/10",
    title: "text-emerald-300",
    Icon: Lightbulb,
  },
  IMPORTANT: {
    label: "Important",
    border: "border-violet-400/50",
    bg: "bg-violet-400/10",
    title: "text-violet-300",
    Icon: Sparkles,
  },
  WARNING: {
    label: "Warning",
    border: "border-amber-400/50",
    bg: "bg-amber-400/10",
    title: "text-amber-300",
    Icon: AlertTriangle,
  },
  CAUTION: {
    label: "Caution",
    border: "border-rose-400/50",
    bg: "bg-rose-400/10",
    title: "text-rose-300",
    Icon: ShieldAlert,
  },
};

const PILL_TONES: Record<string, string> = {
  done: "border-emerald-400/40 bg-emerald-400/15 text-emerald-200",
  ok: "border-emerald-400/40 bg-emerald-400/15 text-emerald-200",
  success: "border-emerald-400/40 bg-emerald-400/15 text-emerald-200",
  warn: "border-amber-400/40 bg-amber-400/15 text-amber-200",
  warning: "border-amber-400/40 bg-amber-400/15 text-amber-200",
  error: "border-rose-400/40 bg-rose-400/15 text-rose-200",
  danger: "border-rose-400/40 bg-rose-400/15 text-rose-200",
  info: "border-sky-400/40 bg-sky-400/15 text-sky-200",
};

const DELEGATED_VISUAL_FENCES = new Set([
  "mermaid",
  "chart",
  "card",
  "infographic",
  "graph",
  "gallery",
]);

function extractCalloutPrefix(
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
    const match = node.match(/^\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*/i);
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

function renderCalloutOrBlockquote(children: ReactNode) {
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
            className="border-glass-border bg-surface-1/70 dark:bg-white/[0.03] my-3 rounded-xl border px-4 py-2.5"
          >
            <summary className="text-foreground/90 cursor-pointer list-none text-xs font-semibold select-none">
              <span className="inline-flex items-center gap-1.5">
                <ChevronDown size={13} className="text-emerald-600 dark:text-emerald-300" />
                {parsed.summary || "Details"}
              </span>
            </summary>
            <div className="border-glass-border mt-2.5 border-t pt-2.5 text-sm leading-relaxed [&>p:last-child]:mb-0">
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
          <div className={`mb-1.5 flex items-center gap-2 text-xs font-bold tracking-wide uppercase ${meta.title}`}>
            <CalloutIcon size={14} />
            <span>{meta.label}</span>
          </div>
          <div className="text-sm leading-relaxed [&>p:last-child]:mb-0">{bodyNodes}</div>
        </div>
      );
    }
  }
  return (
    <blockquote className="my-3 border-l-2 border-emerald-400/50 bg-emerald-400/5 px-4 py-3">
      {children}
    </blockquote>
  );
}

function renderInlineStatusPill(raw: string): ReactNode | null {
  const match = raw.match(/^(?:pill|badge):([a-z0-9_-]+)(?::(.+))?$/i);
  if (!match) return null;
  const toneKey = match[1].toLowerCase();
  const label = (match[2] ?? match[1]).trim();
  const toneClass = PILL_TONES[toneKey] ?? "border-glass-border bg-surface-2/70 dark:bg-white/10 text-foreground/90";
  return (
    <span
      data-status-pill={toneKey}
      className={`mx-0.5 inline-flex items-center rounded-full border px-2 py-0.5 align-middle text-[11px] font-semibold ${toneClass}`}
    >
      {label}
    </span>
  );
}

interface AevoraMarkdownProps {
  content: string;
  streaming?: boolean;
  messageId?: string;
}

const AevoraMarkdown = memo(function AevoraMarkdown({
  content,
  streaming = false,
  messageId,
}: AevoraMarkdownProps) {
  const normalized = useMemo(() => normalizeMarkdown(content), [content]);

  const components = useMemo<Components>(
    () => ({
      pre: ({ children }) => <>{children}</>,
      code: ({ children, className, ...props }) => {
        const language = className?.match(/language-([^\s]+)/i)?.[1]?.toLowerCase() ?? "";
        const value = String(children).replace(/\n$/, "");
        const inline = !className && !String(children).includes("\n");
        if (inline) {
          const pill = renderInlineStatusPill(value);
          if (pill) return pill;
          if (/^kbd:.+/i.test(value)) {
            return (
              <kbd className="border-glass-border bg-surface-2/80 dark:bg-white/10 text-foreground mx-0.5 inline-flex items-center rounded-md border px-1.5 py-0.5 font-mono text-[11px] font-semibold shadow-xs">
                {value.slice(4).trim()}
              </kbd>
            );
          }
          return (
            <code
              className={`${className ?? ""} bg-surface-2/80 dark:bg-white/10 rounded px-1.5 py-0.5 font-mono text-[12px]`}
              {...props}
            >
              {children}
            </code>
          );
        }

        if (
          language === "widget" ||
          language === "ui" ||
          language === "generative-ui" ||
          language === "svg" ||
          (language === "xml" && value.trimStart().startsWith("<svg"))
        ) {
          return (
            <WidgetBlock
              source={value}
              language={language === "svg" ? "svg" : language}
              streaming={streaming}
              defaultPreview
            />
          );
        }

        if (DELEGATED_VISUAL_FENCES.has(language)) {
          return (
            <MarkdownRenderer
              content={`\`\`\`${language}\n${value}\n\`\`\``}
              streaming={streaming}
              messageId={messageId}
            />
          );
        }

        if (!streaming && isAsciiDiagram(value)) return <AsciiDiagramPreview source={value} />;
        if (language === "diff" || language === "patch") return <DiffPreview source={value} />;

        return (
          <pre className="border-glass-border bg-surface-1/90 text-foreground dark:bg-black/35 dark:text-emerald-100 my-3 max-h-[min(50vh,35rem)] overflow-auto overscroll-contain rounded-xl border p-4 text-xs leading-6">
            <code
              className={`${className ?? ""} block min-w-max font-mono [font-variant-ligatures:none]`}
              data-code-language={language || "text"}
              {...props}
            >
              {value ? renderHighlightedCode(value, language) : streaming ? " " : null}
            </code>
          </pre>
        );
      },
      blockquote: ({ children }) => renderCalloutOrBlockquote(children),
      p: ({ children }) => {
        if (extractCalloutPrefix(children)) {
          return renderCalloutOrBlockquote(children);
        }
        return <p>{children}</p>;
      },
      table: ({ children }) => <AdaptiveMarkdownTable>{children}</AdaptiveMarkdownTable>,
      a: ({ href, children, ...props }) => (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="text-emerald-400 underline underline-offset-4 hover:text-emerald-300"
          {...props}
        >
          {children}
        </a>
      ),
    }),
    [messageId, streaming],
  );

  return (
    <div className="aevora-markdown min-w-0 space-y-2.5 text-sm leading-relaxed [&>ul]:list-disc [&>ul]:pl-5 [&>ol]:list-decimal [&>ol]:pl-5 [&>h1]:text-lg [&>h1]:font-bold [&>h2]:text-base [&>h2]:font-bold [&>h3]:text-sm [&>h3]:font-bold">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {normalized}
      </ReactMarkdown>
    </div>
  );
});

export default AevoraMarkdown;
