"use client";

import { memo, useMemo } from "react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import {
  extractCalloutPrefix,
  KbdKeycap,
  renderCalloutOrBlockquote,
  renderInlineStatusPill,
} from "@/components/markdown/calloutUtils";
import { isValidHttpUrl, LinkPreview } from "@/components/ui/link-preview";
import { isInfographicJsonPayload } from "@/components/markdown/infographicUtils";
import AdaptiveMarkdownTable from "@/app/dashboard/_components/AdaptiveMarkdownTable";
import {
  AsciiDiagramPreview,
  DiffPreview,
  isAsciiDiagram,
} from "@/app/dashboard/_components/RichCodePreviews";
import { renderHighlightedCode } from "@/app/dashboard/query/_components/CodeBlock";
import MarkdownRenderer from "@/app/dashboard/query/_components/MarkdownRenderer";
import { normalizeMarkdown } from "@/app/dashboard/query/_lib/markdown";
import { normalizeInlineCodeFences } from "@/app/dashboard/query/_lib/visual-fences";
import WidgetBlock from "./WidgetBlock";

const DELEGATED_VISUAL_FENCES = new Set([
  "mermaid",
  "chart",
  "card",
  "infographic",
  "graph",
  "gallery",
  "calendar",
  "component-preview",
  "preview-tooltip",
  "email",
  "email-compose",
  "mail",
  "files",
  "file-preview",
  "attachments",
  "menu",
  "nested-menu",
  "notification",
  "notifications",
  "radar",
  "radar-chart",
  "cta",
  "actions",
  "buttons",
  "kpi",
  "stat-row",
  "stats",
  "tweet",
  "twitter",
  "x-post",
  "social",
  "weather",
  "forecast",
  "workflow",
  "automation",
  "goal",
  "okr",
  "todo",
  "checklist",
  "tasks",
  "gauge",
  "meter",
]);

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
  const normalized = useMemo(
    () => normalizeMarkdown(normalizeInlineCodeFences(content)),
    [content],
  );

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
            return <KbdKeycap label={value.slice(4).trim()} />;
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

        if (
          DELEGATED_VISUAL_FENCES.has(language) ||
          (language === "json" && /"(?:chart_type|series|chart_data|chartData)"\s*:/.test(value))
        ) {
          return (
            <MarkdownRenderer
              content={`\`\`\`${language}\n${value}\n\`\`\``}
              streaming={streaming}
              messageId={messageId}
            />
          );
        }

        if ((language === "json" || language === "") && isInfographicJsonPayload(value)) {
          return (
            <MarkdownRenderer
              content={`\`\`\`infographic\n${value}\n\`\`\``}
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
      blockquote: ({ children }) =>
        renderCalloutOrBlockquote(
          children,
          "border-glass-border my-3 rounded-xl border border-l-4 border-l-emerald-500/60 bg-emerald-500/8 px-4 py-3 not-italic [&_p:first-of-type]:before:content-none [&_p:last-of-type]:after:content-none [&>p:first-child]:mt-0 [&>p:last-child]:mb-0",
        ),
      p: ({ children }) => {
        if (extractCalloutPrefix(children)) {
          return renderCalloutOrBlockquote(
            children,
            "border-glass-border my-3 rounded-xl border border-l-4 border-l-emerald-500/60 bg-emerald-500/8 px-4 py-3 not-italic [&_p:first-of-type]:before:content-none [&_p:last-of-type]:after:content-none [&>p:first-child]:mt-0 [&>p:last-child]:mb-0",
          );
        }
        return <p>{children}</p>;
      },
      table: ({ children }) => <AdaptiveMarkdownTable>{children}</AdaptiveMarkdownTable>,
      a: ({ href, children, ...props }) =>
        typeof href === "string" && isValidHttpUrl(href) ? (
          <LinkPreview
            href={href}
            className="text-emerald-700 underline underline-offset-4 hover:text-emerald-600 dark:text-emerald-400 dark:hover:text-emerald-300"
          >
            {children}
          </LinkPreview>
        ) : (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-emerald-700 underline underline-offset-4 hover:text-emerald-600 dark:text-emerald-400 dark:hover:text-emerald-300"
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
