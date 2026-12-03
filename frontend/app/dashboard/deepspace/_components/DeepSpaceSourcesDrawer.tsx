"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ExternalLink, Globe2, X } from "lucide-react";
import { createPortal } from "react-dom";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";

import type { AgentStep, TimelineStep } from "../_lib/deepspace-stream";

type SourceRecord = {
  id: string;
  title: string;
  url: string;
  snippet?: string;
  content?: string;
  faviconUrl?: string;
  siteName?: string;
  publishedDate?: string;
  source?: string;
  retrievalStatus?: string;
  retrievalMethod?: string;
  links?: string[];
};

type DeepSpaceSourcesDrawerProps = {
  timeline?: TimelineStep[];
  agentSteps?: AgentStep[];
  content?: string;
  placement?: "standalone" | "footer";
};

const SOURCE_TOOLS = new Set(["web_search", "url_read"]);
const DRAWER_MOTION = { duration: 0.28, ease: [0.22, 1, 0.36, 1] } as const;
const NOOP_SUBSCRIBE = () => () => {};

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function isHttpUrl(value: unknown): value is string {
  return typeof value === "string" && /^https?:\/\//i.test(value.trim());
}

function readJson(value: string): Record<string, unknown> | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const candidates = [trimmed, trimmed.replace(/^\[system\]\s*/i, "")];
  for (const candidate of candidates) {
    try {
      const parsed: unknown = JSON.parse(candidate);
      if (isRecord(parsed)) return parsed;
    } catch {
      // Tool output can be an ordinary progress message; it is not a source.
    }
  }
  return null;
}

function stringValue(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined;
}

function httpUrlValue(...values: unknown[]): string | undefined {
  return values.map(stringValue).find((value) => value && isHttpUrl(value));
}

function sourceFromValue(value: unknown, fallbackId: string): SourceRecord | null {
  if (!isRecord(value) || !isHttpUrl(value.url)) return null;
  const url = value.url.trim();
  const title = stringValue(value.title) ?? url;
  const links = Array.isArray(value.links)
    ? value.links
        .filter(isHttpUrl)
        .map((link) => link.trim())
        .slice(0, 20)
    : undefined;
  return {
    id: `${fallbackId}:${url}`,
    title,
    url,
    snippet: stringValue(value.snippet),
    content: stringValue(value.text) ?? stringValue(value.content),
    faviconUrl: httpUrlValue(
      value.favicon,
      value.favicon_url,
      value.faviconUrl,
      value.icon_url,
      value.iconUrl,
      value.logo_url,
      value.logoUrl,
    ),
    siteName: stringValue(value.site_name) ?? stringValue(value.siteName),
    publishedDate: stringValue(value.published_date) ?? stringValue(value.publishedDate),
    source: stringValue(value.source),
    retrievalStatus: stringValue(value.retrieval_status) ?? stringValue(value.retrievalStatus),
    retrievalMethod: stringValue(value.retrieval_method) ?? stringValue(value.retrievalMethod),
    links,
  };
}

function collectSourceRecords(toolName: string | undefined, toolOutput: string | undefined) {
  if (!toolName || !SOURCE_TOOLS.has(toolName) || !toolOutput) return [];
  const payload = readJson(toolOutput);
  if (!payload) return [];

  const records: SourceRecord[] = [];
  if (toolName === "url_read") {
    const page = sourceFromValue(payload, `${toolName}:page`);
    if (page) records.push(page);
  }
  for (const key of ["citations", "results"]) {
    const values = Array.isArray(payload[key]) ? payload[key] : [];
    values.forEach((value, index) => {
      const source = sourceFromValue(value, `${toolName}:${key}:${index}`);
      if (source) records.push(source);
    });
  }
  return records;
}

function collectMarkdownSources(content: string): SourceRecord[] {
  const lines = content.split("\n");
  const records: SourceRecord[] = [];
  let inFence = false;
  let inSources = false;
  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith("```")) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    if (/^#{2,6}\s+sources\s*$/i.test(trimmed)) {
      inSources = true;
      continue;
    }
    if (inSources && /^#{1,6}\s+/.test(trimmed)) inSources = false;
    if (!inSources) continue;
    const links = Array.from(line.matchAll(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/gi));
    const link = links.at(-1);
    if (!link) continue;
    const url = link[2];
    const title = links.length > 1 ? link[1] : /^R\d+$/i.test(link[1]) ? url : link[1];
    records.push({
      id: `markdown:${url}`,
      title,
      url,
      retrievalStatus: line.match(/—\s*(.+)$/)?.[1]?.trim(),
    });
  }
  return records;
}

function mergeSource(existing: SourceRecord | undefined, incoming: SourceRecord): SourceRecord {
  if (!existing) return incoming;
  return {
    ...existing,
    ...incoming,
    title: incoming.title !== incoming.url ? incoming.title : existing.title,
    snippet: incoming.snippet || existing.snippet,
    content:
      incoming.content && incoming.content.length >= (existing.content?.length ?? 0)
        ? incoming.content
        : existing.content,
    faviconUrl: incoming.faviconUrl || existing.faviconUrl,
    siteName: incoming.siteName || existing.siteName,
    publishedDate: incoming.publishedDate || existing.publishedDate,
    source: incoming.source || existing.source,
    retrievalStatus: incoming.retrievalStatus || existing.retrievalStatus,
    retrievalMethod: incoming.retrievalMethod || existing.retrievalMethod,
    links: incoming.links?.length ? incoming.links : existing.links,
  };
}

export function extractDeepSpaceSources(
  timeline: TimelineStep[] = [],
  agentSteps: AgentStep[] = [],
  content = "",
): SourceRecord[] {
  const byUrl = new Map<string, SourceRecord>();
  const steps = [
    ...timeline.map((step) => ({ toolName: step.toolName, toolOutput: step.toolOutput })),
    ...agentSteps.map((step) => ({ toolName: step.toolName, toolOutput: step.toolOutput })),
  ];
  for (const step of steps) {
    for (const source of collectSourceRecords(step.toolName, step.toolOutput)) {
      byUrl.set(source.url, mergeSource(byUrl.get(source.url), source));
    }
  }
  for (const source of collectMarkdownSources(content)) {
    byUrl.set(source.url, mergeSource(byUrl.get(source.url), source));
  }
  return Array.from(byUrl.values());
}

export function extractNativeResearchSummary(content: string): string | null {
  for (const line of content.split("\n")) {
    const trimmed = line.trim();
    const match =
      trimmed.match(/^>\s*\*?(Native web research\s*·.*?)(?:\*+)$/i) ??
      trimmed.match(/^>\s*(Native web research\s*·.*)$/i) ??
      trimmed.match(/^\*?(Native web research\s*·.*?)(?:\*+)$/i) ??
      trimmed.match(/^(Native web research\s*·.*)$/i);
    if (match?.[1]) return match[1].trim();
  }
  return null;
}

export function stripDeepSpaceSourcesSection(content: string): string {
  const lines = content.split("\n");
  const kept: string[] = [];
  let inFence = false;
  let skippingSources = false;
  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith("```")) {
      inFence = !inFence;
      if (!skippingSources) kept.push(line);
      continue;
    }
    if (!inFence && /^>?\s*\*?Native web research\s*·/i.test(trimmed)) continue;
    if (!inFence && /^#{2,6}\s+sources\s*$/i.test(trimmed)) {
      skippingSources = true;
      continue;
    }
    if (skippingSources && !inFence && /^#{1,6}\s+/.test(trimmed)) {
      skippingSources = false;
    }
    if (!skippingSources) kept.push(line);
  }
  return kept
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trimEnd();
}

function sourceInitial(source: SourceRecord): string {
  try {
    return (
      new URL(source.url).hostname
        .replace(/^www\./i, "")
        .charAt(0)
        .toUpperCase() || "S"
    );
  } catch {
    return "S";
  }
}

function sourceColor(source: SourceRecord): string {
  const colors = [
    "bg-orange-700/90 text-orange-50",
    "bg-rose-700/90 text-rose-50",
    "bg-purple-700/90 text-purple-50",
    "bg-blue-700/90 text-blue-50",
    "bg-teal-700/90 text-teal-50",
    "bg-emerald-700/90 text-emerald-50",
  ];
  const value = sourceHost(source);
  const hash = Array.from(value).reduce((total, character) => total + character.charCodeAt(0), 0);
  return colors[hash % colors.length];
}

function sourceHost(source: SourceRecord): string {
  try {
    return new URL(source.url).hostname.replace(/^www\./i, "");
  } catch {
    return source.url;
  }
}

function SourceSiteIcon({ source, compact = false }: { source: SourceRecord; compact?: boolean }) {
  const imageUrl = source.faviconUrl ?? null;
  const [imageFailed, setImageFailed] = useState(!source.faviconUrl);

  const sizeClass = compact ? "size-5 text-[9px]" : "size-7 text-[11px]";
  const siteName = source.siteName || sourceHost(source);
  if (imageFailed || !imageUrl) {
    return (
      <span
        className={`flex shrink-0 items-center justify-center rounded-full font-semibold ${sizeClass} ${sourceColor(source)}`}
        role="img"
        aria-label={`${siteName} icon`}
        data-testid="deepspace-source-icon-fallback"
      >
        {sourceInitial(source)}
      </span>
    );
  }

  return (
    <span
      className={`bg-surface-1 flex shrink-0 items-center justify-center overflow-hidden rounded-full ${sizeClass}`}
      title={`${siteName} icon`}
    >
      <img
        src={imageUrl}
        alt={`${siteName} logo`}
        className="size-full object-contain"
        loading="lazy"
        referrerPolicy="no-referrer"
        data-testid="deepspace-source-icon"
        onError={() => {
          setImageFailed(true);
        }}
      />
    </span>
  );
}

function SourceDrawer({
  sources,
  researchSummary,
  onClose,
}: {
  sources: SourceRecord[];
  researchSummary: string | null;
  onClose: () => void;
}) {
  const prefersReducedMotion = useReducedMotion();

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [onClose]);

  const motionProps = prefersReducedMotion
    ? { initial: false, animate: { x: 0 }, exit: { x: 0 } }
    : { initial: { x: "100%" }, animate: { x: 0 }, exit: { x: "100%" } };

  return createPortal(
    <div className="fixed inset-0 z-[120]" data-testid="deepspace-sources-overlay">
      <motion.button
        type="button"
        aria-label="Close sources backdrop"
        className="absolute inset-0 h-full w-full cursor-default bg-black/50 backdrop-blur-[2px]"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: prefersReducedMotion ? 0 : 0.2 }}
        onClick={onClose}
      />
      <motion.aside
        {...motionProps}
        role="dialog"
        aria-modal="true"
        aria-labelledby="deepspace-sources-title"
        className="border-border bg-background text-foreground absolute top-0 right-0 bottom-0 flex w-[min(100%,30rem)] flex-col overflow-hidden rounded-l-2xl border-l shadow-2xl"
        transition={DRAWER_MOTION}
        data-testid="deepspace-sources-drawer"
      >
        <header className="border-border bg-background/95 flex shrink-0 items-center gap-3 border-b px-5 py-4 backdrop-blur-xl">
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 items-center gap-3">
              <h2 id="deepspace-sources-title" className="shrink-0 text-base font-semibold">
                Sources
              </h2>
              {researchSummary ? (
                <span
                  className="text-foreground/45 min-w-0 truncate text-[10px] font-medium"
                  title={researchSummary}
                  aria-label={researchSummary}
                >
                  {researchSummary}
                </span>
              ) : null}
            </div>
            <p className="text-foreground/45 mt-1 text-[11px]">
              {sources.length} fetched {sources.length === 1 ? "source" : "sources"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close sources"
            className="text-foreground/60 hover:bg-surface-1 hover:text-foreground rounded-lg p-2 transition focus-visible:ring-2 focus-visible:ring-cyan-300/60 focus-visible:outline-none"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="custom-scrollbar min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
          {sources.map((source, index) => (
            <article
              key={source.url}
              className="border-border bg-surface-1/70 rounded-xl border p-4 shadow-sm"
            >
              <div className="flex items-start gap-3">
                <SourceSiteIcon key={`${source.url}:${source.faviconUrl ?? ""}`} source={source} />
                <div className="min-w-0 flex-1">
                  <p className="text-foreground/55 truncate text-xs">{sourceHost(source)}</p>
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="text-foreground mt-2 inline-flex items-start gap-1 text-sm font-semibold underline decoration-white/30 underline-offset-4 hover:decoration-cyan-300"
                  >
                    <span>{source.title}</span>
                    <ExternalLink size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
                  </a>
                </div>
              </div>
              {source.snippet ? (
                <p className="text-foreground/60 mt-3 text-sm leading-6">{source.snippet}</p>
              ) : null}
              {source.content ? (
                <div className="border-border/70 mt-4 border-t pt-4">
                  <p className="text-foreground/45 mb-2 text-[10px] font-semibold tracking-[0.16em] uppercase">
                    Fetched details
                  </p>
                  <p className="text-foreground/65 max-h-[28rem] overflow-y-auto text-sm leading-6 whitespace-pre-wrap">
                    {source.content}
                  </p>
                </div>
              ) : null}
              <dl className="text-foreground/45 mt-4 flex flex-wrap gap-x-3 gap-y-1 text-[10px]">
                {source.publishedDate ? (
                  <div>
                    <dt className="sr-only">Published</dt>
                    <dd>Published {source.publishedDate}</dd>
                  </div>
                ) : null}
                {source.retrievalStatus ? (
                  <div>
                    <dt className="sr-only">Retrieval status</dt>
                    <dd>{source.retrievalStatus.replaceAll("_", " ")}</dd>
                  </div>
                ) : null}
                {source.retrievalMethod ? (
                  <div>
                    <dt className="sr-only">Retrieval method</dt>
                    <dd>{source.retrievalMethod.replaceAll("_", " ")}</dd>
                  </div>
                ) : null}
              </dl>
              {source.links?.length ? (
                <details className="mt-4 border-t border-white/5 pt-3 text-xs">
                  <summary className="text-foreground/55 cursor-pointer">Related links</summary>
                  <ul className="mt-2 space-y-1.5 pl-4">
                    {source.links.map((link) => (
                      <li key={link}>
                        <a
                          href={link}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="text-cyan-300 underline decoration-cyan-300/30 underline-offset-2"
                        >
                          {link}
                        </a>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
              <span className="sr-only">Source {index + 1}</span>
            </article>
          ))}
        </div>
      </motion.aside>
    </div>,
    document.body,
  );
}

export default function DeepSpaceSourcesDrawer({
  timeline = [],
  agentSteps = [],
  content = "",
  placement = "standalone",
}: DeepSpaceSourcesDrawerProps) {
  const [open, setOpen] = useState(false);
  const mounted = useSyncExternalStore(
    NOOP_SUBSCRIBE,
    () => true,
    () => false,
  );
  const sources = useMemo(
    () => extractDeepSpaceSources(timeline, agentSteps, content),
    [timeline, agentSteps, content],
  );
  const researchSummary = useMemo(() => extractNativeResearchSummary(content), [content]);

  if (!sources.length) return null;

  return (
    <>
      <div className={placement === "footer" ? "shrink-0" : "mt-5 flex justify-start"}>
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label={`Open ${sources.length} ${sources.length === 1 ? "source" : "sources"}`}
          aria-haspopup="dialog"
          aria-expanded={open}
          className="border-border bg-surface-1/90 text-foreground/80 hover:text-foreground inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold shadow-sm transition hover:-translate-y-0.5 hover:border-cyan-300/40 focus-visible:ring-2 focus-visible:ring-cyan-300/60 focus-visible:outline-none"
        >
          <span className="flex -space-x-1.5" aria-hidden="true">
            {sources.slice(0, 4).map((source) => (
              <span
                key={`${source.url}:${source.faviconUrl ?? ""}`}
                className="border-surface-1 flex rounded-full border"
              >
                <SourceSiteIcon source={source} compact />
              </span>
            ))}
          </span>
          <Globe2 size={13} className="text-cyan-300" aria-hidden="true" />
          Sources
        </button>
      </div>
      {mounted ? (
        <AnimatePresence>
          {open ? (
            <SourceDrawer
              sources={sources}
              researchSummary={researchSummary}
              onClose={() => setOpen(false)}
            />
          ) : null}
        </AnimatePresence>
      ) : null}
    </>
  );
}
