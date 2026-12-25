"use client";

import { memo, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { Check, ChevronDown, Copy, Download } from "lucide-react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import {
  extractCalloutPrefix,
  KbdKeycap,
  renderCalloutOrBlockquote,
  renderInlineStatusPill,
} from "@/components/markdown/callouts";
import {
  isInfographicJsonPayload,
  normalizeInfographicPayload,
} from "@/components/markdown/infographic";
import CalendarBlock from "@/components/markdown/CalendarBlock";
import ComponentPreviewBlock from "@/components/markdown/ComponentPreviewBlock";
import EmailComposeBlock from "@/components/markdown/EmailComposeBlock";
import FilePreviewBlock from "@/components/markdown/FilePreviewBlock";
import NestedMenuBlock from "@/components/markdown/NestedMenuBlock";
import NotificationBlock from "@/components/markdown/NotificationBlock";
import ActionButtonsBlock from "@/components/markdown/ActionButtonsBlock";
import RadarChartBlock from "@/components/markdown/RadarChartBlock";
import StatRowBlock from "@/components/markdown/StatRowBlock";
import TwitterCardBlock from "@/components/markdown/TwitterCardBlock";
import WeatherBlock from "@/components/markdown/WeatherBlock";
import GaugeChartBlock from "@/components/markdown/GaugeChartBlock";
import VisualScene from "@/components/markdown/VisualScene";
import GoalCardBlock from "@/components/markdown/GoalCardBlock";
import TodoBlock from "@/components/markdown/TodoBlock";
import WorkflowCardBlock from "@/components/markdown/WorkflowCardBlock";
import { isValidHttpUrl, LinkPreview } from "@/components/ui/link-preview";
import WidgetBlock from "./WidgetBlock";
import HtmlPreview from "./HtmlPreview";

import { normalizeMarkdown, normalizeThinkingDisplay } from "../_lib/markdown";
import { isMermaidErrorSvg } from "../../query/_lib/mermaid";
import { renderHighlightedCode, sanitizeMermaidSyntax } from "../../query/_components/CodeBlock";
import AdaptiveMarkdownTable from "../../_components/AdaptiveMarkdownTable";
import ChartBlock from "../../query/_components/ChartBlock";
import GraphBlock from "../../query/_components/GraphBlock";
import InfographicBlock from "../../query/_components/InfographicBlock";
import { isVisualIconName } from "../../query/_components/VisualIcon";
import GalleryBlock, {
  parseGalleryPayload,
  type GalleryAssetRef,
  type GalleryAssetRetention,
} from "../../query/_components/GalleryBlock";
import VisualBlockExport from "./VisualBlockExport";
import { parseVisualChart } from "../../query/_lib/chart-parser";
import {
  inferVisualFenceKind,
  markCompletedVisualFences,
  normalizeInfographicLayout,
  normalizePersistedRichContent,
  readInfographicItemDescription,
  repairMismatchedVisualFences,
  STREAMING_VISUAL_FENCE_PREFIX,
  unwrapPersistedVisualFence,
} from "../../query/_lib/visual-fences";
import type {
  StreamChartBlock,
  StreamCardBlock,
  StreamDiagramBlock,
  StreamGalleryBlock,
  StreamInfographicBlock,
  StructuredBlock,
} from "../_lib/stream";
import { exportDiagramPdf, exportDiagramPng, exportDiagramSvg } from "@/lib/export/client-export";
import { useTheme } from "@/providers/ThemeContext";

import { RichInfoCard } from "./RichContent";
import { stripDeepSpaceSourcesSection } from "./SourcesDrawer";

const MERMAID_EXPORT_ITEM_CLASS =
  "text-foreground rounded-lg px-3 py-2 text-left text-xs transition-colors duration-150 enabled:hover:bg-primary/10 enabled:hover:text-primary focus-visible:bg-primary/10 focus-visible:text-primary focus-visible:ring-2 focus-visible:ring-primary/30 focus-visible:outline-none motion-reduce:transition-none disabled:cursor-not-allowed disabled:opacity-40";

const MAX_CACHED_MERMAID_RESULTS = 24;

type MermaidRenderCache = {
  svg: Map<string, string>;
  pending: Map<string, Promise<string>>;
};

function createMermaidRenderCache(): MermaidRenderCache {
  return { svg: new Map(), pending: new Map() };
}

function rememberMermaidSvg(cache: MermaidRenderCache, key: string, svg: string): void {
  cache.svg.delete(key);
  cache.svg.set(key, svg);
  while (cache.svg.size > MAX_CACHED_MERMAID_RESULTS) {
    const oldestKey = cache.svg.keys().next().value;
    if (typeof oldestKey !== "string") break;
    cache.svg.delete(oldestKey);
  }
}

function DeepSpaceTableHeader({ children }: { children?: ReactNode }) {
  return (
    <th className="border-b border-white/10 bg-white/5 px-4 py-3 text-xs uppercase">{children}</th>
  );
}
DeepSpaceTableHeader.displayName = "th";

function DeepSpaceTableCell({ children }: { children?: ReactNode }) {
  return (
    <td className="text-foreground/80 border-b border-white/5 px-4 py-3 text-sm">{children}</td>
  );
}
DeepSpaceTableCell.displayName = "td";

const MermaidPreview = memo(function MermaidPreview({
  source,
  blockKey,
  cache,
}: {
  source: string;
  blockKey: string;
  cache: MermaidRenderCache;
}) {
  const id = useId().replace(/:/g, "");
  const sanitizedSource = useMemo(() => sanitizeMermaidSyntax(source), [source]);
  const { theme } = useTheme();
  const cacheKey = `${blockKey}:${theme}:${sanitizedSource}`;
  const [rendered, setRendered] = useState<{ key: string; svg: string } | null>(() => {
    const cachedSvg = cache.svg.get(cacheKey);
    return cachedSvg ? { key: cacheKey, svg: cachedSvg } : null;
  });
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [exporting, setExporting] = useState<"png" | "pdf" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const cachedSvg = cache.svg.get(cacheKey);
  const svg = cachedSvg ?? rendered?.svg ?? null;
  const hasError = errorKey === cacheKey;

  useEffect(() => {
    let cancelled = false;
    if (cachedSvg) {
      return () => {
        cancelled = true;
      };
    }

    let renderPromise = cache.pending.get(cacheKey);
    if (!renderPromise) {
      renderPromise = import("mermaid").then(async ({ default: mermaid }) => {
        const isDark = theme === "dark";
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "strict",
          suppressErrorRendering: true,
          theme: isDark ? "dark" : "default",
          // SVG text labels keep Mermaid exports self-contained and rasterizable.
          // HTML labels use foreignObject nodes that can taint PNG/PDF canvases.
          htmlLabels: false,
          fontFamily: "inherit",
          themeVariables: {
            primaryColor: isDark ? "#1e293b" : "#f8fafc",
            primaryTextColor: isDark ? "#e2e8f0" : "#0f172a",
            primaryBorderColor: isDark ? "#64748b" : "#475569",
            secondaryColor: isDark ? "#0f172a" : "#ffffff",
            tertiaryColor: isDark ? "#111827" : "#f1f5f9",
            lineColor: isDark ? "#94a3b8" : "#475569",
            nodeTextColor: isDark ? "#e2e8f0" : "#0f172a",
            mainBkg: isDark ? "#0f172a" : "#ffffff",
          },
        });
        const parsed = await mermaid.parse(sanitizedSource, { suppressErrors: true });
        if (!parsed) throw new Error("Invalid Mermaid syntax.");
        const result = await mermaid.render(`deepspace-${id}`, sanitizedSource);
        if (isMermaidErrorSvg(result.svg)) throw new Error("Invalid Mermaid syntax.");
        rememberMermaidSvg(cache, cacheKey, result.svg);
        return result.svg;
      });
      cache.pending.set(cacheKey, renderPromise);
      void renderPromise.then(
        () => cache.pending.delete(cacheKey),
        () => cache.pending.delete(cacheKey),
      );
    }

    void renderPromise
      .then((nextSvg) => {
        if (!cancelled) setRendered({ key: cacheKey, svg: nextSvg });
      })
      .catch(() => {
        if (!cancelled) setErrorKey(cacheKey);
      });
    return () => {
      cancelled = true;
    };
  }, [cache, cacheKey, cachedSvg, id, sanitizedSource, theme]);

  const copySource = async () => {
    setCopyError(null);
    try {
      await navigator.clipboard.writeText(sanitizedSource);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch (caught) {
      setCopied(false);
      setCopyError(
        caught instanceof Error ? caught.message : "Mermaid source could not be copied.",
      );
    }
  };

  const downloadSource = () => {
    const url = URL.createObjectURL(
      new Blob([sanitizedSource], { type: "text/plain;charset=utf-8" }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "diagram.mmd";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const exportDiagram = async (format: "svg" | "png" | "pdf") => {
    if (!svg) return;
    setExportError(null);
    try {
      if (format === "svg") {
        exportDiagramSvg(svg, "diagram.svg");
      } else {
        setExporting(format);
        if (format === "png") await exportDiagramPng(svg, "diagram.png");
        else await exportDiagramPdf(svg, "diagram.pdf");
      }
      setExportOpen(false);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Diagram export failed safely.");
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="group border-border bg-surface-1 relative my-4 overflow-visible rounded-xl border p-4">
      <div className="absolute top-3 right-3 z-10 h-8 w-36 opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100">
        <button
          type="button"
          onClick={() => void copySource()}
          className="visual-block-action absolute top-0 left-0 inline-flex h-8 w-8 items-center justify-center rounded-lg"
          aria-label="Copy Mermaid source"
          title={copied ? "Copied" : "Copy Mermaid source"}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
        </button>
        <div className="absolute top-0 right-0">
          <button
            type="button"
            onClick={() => setExportOpen((current) => !current)}
            className="visual-block-action inline-flex h-8 items-center gap-1 rounded-lg px-3 text-xs"
            aria-label="Export Mermaid diagram"
            aria-expanded={exportOpen}
          >
            <Download size={14} /> Export <ChevronDown size={13} />
          </button>
          {exportOpen ? (
            <div className="border-border bg-surface-1 absolute top-10 right-0 z-50 grid min-w-36 gap-1 rounded-xl border p-1 shadow-xl">
              <button type="button" onClick={downloadSource} className={MERMAID_EXPORT_ITEM_CLASS}>
                Mermaid (.mmd)
              </button>
              <button
                type="button"
                onClick={() => void exportDiagram("svg")}
                disabled={!svg}
                className={MERMAID_EXPORT_ITEM_CLASS}
              >
                SVG
              </button>
              <button
                type="button"
                onClick={() => void exportDiagram("png")}
                disabled={!svg || exporting !== null}
                className={MERMAID_EXPORT_ITEM_CLASS}
              >
                {exporting === "png" ? "PNG…" : "PNG"}
              </button>
              <button
                type="button"
                onClick={() => void exportDiagram("pdf")}
                disabled={!svg || exporting !== null}
                className={MERMAID_EXPORT_ITEM_CLASS}
              >
                {exporting === "pdf" ? "PDF…" : "PDF"}
              </button>
            </div>
          ) : null}
        </div>
      </div>
      <div className="overflow-x-auto">
        {svg && !hasError ? (
          <div data-visual-export-source="diagram" dangerouslySetInnerHTML={{ __html: svg }} />
        ) : (
          <pre className="text-xs text-cyan-100">
            <code>{hasError ? sanitizedSource : "Rendering diagram…"}</code>
          </pre>
        )}
      </div>
      {exportError ? (
        <p
          className="mt-3 rounded-lg border border-amber-400/25 bg-amber-400/10 px-3 py-2 text-xs text-amber-100"
          role="alert"
        >
          {exportError}
        </p>
      ) : null}
      {copyError ? (
        <p className="mt-3 text-xs text-rose-600 dark:text-rose-300" role="alert">
          {copyError}
        </p>
      ) : null}
    </div>
  );
});
MermaidPreview.displayName = "MermaidPreview";

function isAsciiDiagram(source: string): boolean {
  const lines = source.split("\n").filter((line) => line.trim());
  if (lines.length < 3) return false;
  const structuralLines = lines.filter(
    (line) => /[│┌┐└┘├┤┬┴─]/.test(line) || /^\s*(?:\+[-=+]{2,}\+|\|[-=|]{2,}\|)\s*$/.test(line),
  ).length;
  const hasFlow = lines.some(
    (line) => /(?:↓|↑|←|→|-->|<-)/.test(line) || /^\s*(?:\||v|\^)\s*$/.test(line),
  );
  return structuralLines >= 2 && hasFlow;
}

const AsciiDiagramPreview = memo(function AsciiDiagramPreview({ source }: { source: string }) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);

  const copySource = async () => {
    setCopyError(null);
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch (caught) {
      setCopied(false);
      setCopyError(
        caught instanceof Error ? caught.message : "Diagram source could not be copied.",
      );
    }
  };

  return (
    <section
      data-testid="ascii-diagram-preview"
      className="group relative my-4 overflow-hidden rounded-xl border border-slate-300 bg-slate-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.8)] dark:border-white/10 dark:bg-black/25 dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.03)]"
    >
      <div className="absolute top-3 right-3 z-10 opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100">
        <button
          type="button"
          onClick={() => void copySource()}
          className="visual-block-action inline-flex h-8 w-8 items-center justify-center rounded-lg"
          aria-label="Copy ASCII diagram"
          title={copied ? "Copied" : "Copy ASCII diagram"}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
        </button>
      </div>
      <div className="overflow-x-auto p-5 sm:p-6">
        <pre className="m-0 w-max min-w-full font-mono text-[11px] leading-6 whitespace-pre text-slate-800 [font-variant-ligatures:none] sm:text-xs dark:text-cyan-100">
          <code>{source}</code>
        </pre>
      </div>
      {copyError ? (
        <p className="px-5 pb-4 text-xs text-rose-600 dark:text-rose-300" role="alert">
          {copyError}
        </p>
      ) : null}
    </section>
  );
});
AsciiDiagramPreview.displayName = "AsciiDiagramPreview";

type MarkdownVisualCallbacks = {
  messageId?: string;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | StructuredBlock | Promise<void | boolean | StructuredBlock>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onSaveHtmlArtifact?: (filename: string, html: string) => Promise<void>;
  onImportGalleryAsset?: (
    messageId: string,
    url: string,
    retention: GalleryAssetRetention,
  ) => Promise<GalleryAssetRef>;
  onRetainGalleryAsset?: (messageId: string, fileId: string) => Promise<GalleryAssetRef>;
};

const DeepSpaceVisualPreview = memo(function DeepSpaceVisualPreview({
  block,
  source,
  callbacks,
}: {
  block: StreamDiagramBlock;
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const [localBlock, setLocalBlock] = useState<{
    sourceKey: string;
    block: StreamDiagramBlock;
  } | null>(null);
  const sourceKey = `${block.id}:${block.revision ?? 0}:${block.syntax}`;
  const activeBlock = localBlock?.sourceKey === sourceKey ? localBlock.block : block;

  const saveSource = async (syntax: string): Promise<boolean> => {
    if (!callbacks.messageId || !callbacks.onVisualBlockChange) return false;
    const nextBlock: StreamDiagramBlock = {
      ...activeBlock,
      syntax,
      source_markdown: `\`\`\`visual\n${syntax}\n\`\`\``,
      revision: (activeBlock.revision ?? 0) + 1,
    };
    const saved = await callbacks.onVisualBlockChange(callbacks.messageId, nextBlock);
    if (saved === false || saved === undefined) return false;
    setLocalBlock({
      sourceKey,
      block:
        saved && typeof saved === "object" && "type" in saved && saved.type === "diagram"
          ? (saved as StreamDiagramBlock)
          : nextBlock,
    });
    return true;
  };

  return (
    <VisualBlockExport block={activeBlock} onSaveArtifact={callbacks.onSaveVisualArtifact} hideExportControls>
      <VisualScene source={source} onSourceChange={saveSource} />
    </VisualBlockExport>
  );
});
DeepSpaceVisualPreview.displayName = "DeepSpaceVisualPreview";

const ChartPreview = memo(function ChartPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const parsed = parseVisualChart(source, "chart");
  if (!parsed || parsed.data.length < 2) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 p-4 text-xs leading-6 text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }

  const block: StreamChartBlock = {
    id: readPersistedBlockId(source) ?? stableBlockId("deepspace-chart", source),
    type: "chart",
    ...readPersistedBlockMetadata(source),
    title: parsed.title,
    chart_type: parsed.type,
    series: parsed.data.map((point) => ({
      ...point,
      label: String(point[parsed.xKey] ?? point.label ?? ""),
      value: Number(point[parsed.yKey] ?? point.value ?? 0),
      ...(parsed.zKey ? { z: Number(point[parsed.zKey]) } : {}),
    })),
    raw_payload: source,
    source_markdown: source,
    parser_source: parsed.metadata.source,
    confidence: parsed.metadata.confidence,
    fields: parsed.metadata.fields,
    x_key: parsed.xKey,
    y_key: parsed.yKey,
    z_key: parsed.zKey,
    x_label: parsed.xLabel,
    y_label: parsed.yLabel,
    equation: readChartEquation(source),
  };

  return (
    <VisualBlockExport block={block}>
      <ChartBlock
        block={block as never}
        onChange={async (next) => {
          if (!callbacks.messageId || !callbacks.onVisualBlockChange) return false;
          const saved = await callbacks.onVisualBlockChange(callbacks.messageId, {
            ...block,
            ...next,
          } as StructuredBlock);
          return saved === false ? false : true;
        }}
        onSaveArtifact={
          callbacks.onSaveVisualArtifact
            ? (next) => callbacks.onSaveVisualArtifact!({ ...block, ...next } as StructuredBlock)
            : undefined
        }
      />
    </VisualBlockExport>
  );
});
ChartPreview.displayName = "ChartPreview";

const CardPreview = memo(function CardPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const block = parseCardPayload(source);
  if (!block) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 p-4 text-xs leading-6 text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }
  return (
    <VisualBlockExport block={block}>
      <RichInfoCard
        block={block}
        onChange={
          callbacks.messageId && callbacks.onVisualBlockChange
            ? async (next) => {
                const saved = await callbacks.onVisualBlockChange!(callbacks.messageId!, next);
                if (saved === false || saved === undefined || typeof saved === "boolean") {
                  return saved;
                }
                return saved.type === "card" ? saved : next;
              }
            : undefined
        }
        onSaveArtifact={
          callbacks.onSaveVisualArtifact
            ? (next) => callbacks.onSaveVisualArtifact!(next)
            : undefined
        }
      />
    </VisualBlockExport>
  );
});
CardPreview.displayName = "CardPreview";

const InfographicPreview = memo(function InfographicPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const block = parseInfographicPayload(source);
  if (!block) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 p-4 text-xs leading-6 text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }
  return (
    <VisualBlockExport block={block}>
      <InfographicBlock
        block={block}
        onChange={async (next) => {
          if (callbacks.messageId && callbacks.onVisualBlockChange) {
            const saved = await callbacks.onVisualBlockChange(callbacks.messageId, next);
            if (saved === false || saved === undefined || typeof saved === "boolean") {
              return saved;
            }
            return saved.type === "infographic" ? saved : next;
          }
          return undefined;
        }}
        onSaveArtifact={
          callbacks.onSaveVisualArtifact
            ? (next) => callbacks.onSaveVisualArtifact!(next)
            : undefined
        }
      />
    </VisualBlockExport>
  );
});
InfographicPreview.displayName = "InfographicPreview";

const GraphPreview = memo(function GraphPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const block = parseGraphBlock(source);
  if (!block) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 p-4 text-xs leading-6 text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }
  return (
    <VisualBlockExport block={block}>
      <GraphBlock
        block={block as never}
        onChange={
          callbacks.messageId && callbacks.onVisualBlockChange
            ? async (next) => {
                const saved = await callbacks.onVisualBlockChange!(callbacks.messageId!, {
                  ...block,
                  ...next,
                } as StructuredBlock);
                return saved === false ? false : undefined;
              }
            : () => false
        }
      />
    </VisualBlockExport>
  );
});
GraphPreview.displayName = "GraphPreview";

const GalleryPreview = memo(function GalleryPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const gallery = useMemo(() => parseGalleryPayload(source), [source]);
  const galleryBlock = useMemo(() => {
    if (!gallery) return null;
    return (
      toGalleryBlock(gallery) ?? {
        id: stableBlockId("deepspace-gallery", source),
        block_id: stableBlockId("deepspace-gallery", source),
        type: "gallery" as const,
        title: gallery.title ?? "Gallery",
        items: gallery.items,
      }
    );
  }, [gallery, source]);
  const persistedGallery = useMemo(
    () =>
      gallery && galleryBlock
        ? {
            ...gallery,
            id: gallery.id ?? galleryBlock.id,
            block_id: gallery.block_id ?? galleryBlock.id,
          }
        : null,
    [gallery, galleryBlock],
  );
  const onChange = useMemo(
    () =>
      (next: Parameters<NonNullable<React.ComponentProps<typeof GalleryBlock>["onChange"]>>[0]) => {
        const nextBlock = toGalleryBlock(next);
        if (!callbacks.messageId || !callbacks.onVisualBlockChange || !nextBlock) {
          return undefined;
        }
        return Promise.resolve(callbacks.onVisualBlockChange(callbacks.messageId, nextBlock)).then(
          (saved) => {
            if (saved === false) {
              throw new Error("The gallery update could not be saved to this chat.");
            }
          },
        );
      },
    [callbacks],
  );

  if (!gallery || !galleryBlock || !persistedGallery) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 p-4 text-xs leading-6 text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }

  return (
    <VisualBlockExport block={galleryBlock}>
      <GalleryBlock
        payload={persistedGallery}
        onChange={onChange}
        onImportAsset={
          callbacks.messageId && callbacks.onImportGalleryAsset
            ? (url, retention) =>
                callbacks.onImportGalleryAsset!(callbacks.messageId!, url, retention)
            : undefined
        }
        onRetainAsset={
          callbacks.messageId && callbacks.onRetainGalleryAsset
            ? (fileId) => callbacks.onRetainGalleryAsset!(callbacks.messageId!, fileId)
            : undefined
        }
        onSaveArtifact={
          callbacks.onSaveVisualArtifact
            ? (next) => {
                const nextBlock = toGalleryBlock(next);
                return nextBlock ? callbacks.onSaveVisualArtifact!(nextBlock) : undefined;
              }
            : undefined
        }
      />
    </VisualBlockExport>
  );
});
GalleryPreview.displayName = "GalleryPreview";

function toGalleryBlock(
  payload: ReturnType<typeof parseGalleryPayload>,
): StreamGalleryBlock | null {
  if (!payload) return null;
  const id = payload.block_id ?? payload.id;
  if (!id) return null;
  return {
    id,
    block_id: id,
    type: "gallery",
    title: payload.title ?? "Gallery",
    items: payload.items,
    schema_version: payload.schema_version ?? 1,
    revision: payload.revision ?? 0,
    assets: payload.assets,
    history: payload.history,
    source_markdown: payload.source_markdown ?? null,
    undo: payload.undo,
  };
}

function parseGraphBlock(source: string): StreamDiagramBlock | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    const graph = (
      payload.graph && typeof payload.graph === "object" ? payload.graph : payload
    ) as StreamDiagramBlock["graph"];
    if (!graph || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) return null;
    return {
      id: readPersistedBlockId(source) ?? stableBlockId("deepspace-graph", source),
      type: "diagram",
      ...readPersistedBlockMetadata(source),
      title: typeof payload.title === "string" ? payload.title : "Diagram canvas",
      diagram_type: "graph_canvas",
      source: "graph_json",
      syntax: source,
      graph,
      source_markdown: source,
    };
  } catch {
    return null;
  }
}

function parseCardDetail(value: unknown): { label: string; value: string } | null {
  if (typeof value === "string") {
    const match =
      value.match(/^\s*\*\*([^:*]{1,80}):\*\*\s*(.+?)\s*$/) ??
      value.match(/^\s*([^:*]{1,80}):\s*(.+?)\s*$/);
    return match ? { label: match[1]!.trim(), value: match[2]!.trim() } : null;
  }
  if (!value || typeof value !== "object") return null;
  const detail = value as Record<string, unknown>;
  if (typeof detail.label !== "string" || detail.value == null) return null;
  return { label: detail.label, value: String(detail.value) };
}

function isWebUrl(value: unknown): value is string {
  if (typeof value !== "string") return false;
  try {
    return ["http:", "https:"].includes(new URL(value).protocol);
  } catch {
    return false;
  }
}

function parseCardSource(value: unknown): { title: string; url: string } | null {
  if (!value || typeof value !== "object") return null;
  const source = value as Record<string, unknown>;
  const title = typeof source.title === "string" ? source.title : source.label;
  const url = typeof source.url === "string" ? source.url : source.href;
  return typeof title === "string" && isWebUrl(url) ? { title, url } : null;
}

function parseCardPayload(source: string): StreamCardBlock | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    if (!payload || typeof payload !== "object" || Array.isArray(payload))
      throw new Error("Invalid card");
    const title =
      typeof payload.title === "string" && payload.title.trim()
        ? payload.title
        : "Information card";
    const content =
      typeof payload.content === "string" ? payload.content : String(payload.body ?? "");
    const layout =
      payload.layout === "feature" ||
      payload.layout === "place" ||
      payload.layout === "evaluation" ||
      payload.layout === "referral"
        ? payload.layout
        : "standard";
    if (!content.trim() && layout !== "evaluation" && layout !== "referral") {
      throw new Error("Card content is empty");
    }
    const scorePayload =
      payload.score && typeof payload.score === "object"
        ? (payload.score as Record<string, unknown>)
        : null;
    const score =
      scorePayload &&
      typeof scorePayload.value === "number" &&
      Number.isFinite(scorePayload.value) &&
      typeof scorePayload.max === "number" &&
      Number.isFinite(scorePayload.max) &&
      scorePayload.max > 0 &&
      scorePayload.value >= 0 &&
      scorePayload.value <= scorePayload.max
        ? {
            value: scorePayload.value,
            max: scorePayload.max,
            tone:
              scorePayload.tone === "info" ||
              scorePayload.tone === "success" ||
              scorePayload.tone === "warning" ||
              scorePayload.tone === "error" ||
              scorePayload.tone === "neutral"
                ? (scorePayload.tone as NonNullable<StreamCardBlock["score"]>["tone"])
                : "warning",
          }
        : null;
    const primaryPayload =
      payload.primary_metric && typeof payload.primary_metric === "object"
        ? (payload.primary_metric as Record<string, unknown>)
        : null;
    const primaryMetric =
      primaryPayload && typeof primaryPayload.label === "string"
        ? {
            label: primaryPayload.label,
            value: String(primaryPayload.value ?? ""),
            detail: typeof primaryPayload.detail === "string" ? primaryPayload.detail : null,
          }
        : null;
    const metrics = Array.isArray(payload.metrics)
      ? payload.metrics.flatMap((item) => {
          if (!item || typeof item !== "object") return [];
          const metric = item as Record<string, unknown>;
          if (typeof metric.label !== "string") return [];
          return [
            {
              label: metric.label,
              value: String(metric.value ?? ""),
              detail: typeof metric.detail === "string" ? metric.detail : null,
            },
          ];
        })
      : [];
    const details = Array.isArray(payload.details)
      ? payload.details.flatMap((item) => {
          const detail = parseCardDetail(item);
          if (!detail) return [];
          const detailRecord =
            item && typeof item === "object" ? (item as Record<string, unknown>) : {};
          return [
            {
              label: detail.label,
              value: detail.value,
              icon: isVisualIconName(detailRecord.icon) ? detailRecord.icon : null,
              href: isWebUrl(detailRecord.href) ? detailRecord.href : null,
            },
          ];
        })
      : [];
    if (layout === "evaluation" && (!score || metrics.length === 0)) {
      throw new Error("Evaluation card data is incomplete");
    }
    if (layout === "referral" && (!primaryMetric || details.length === 0)) {
      throw new Error("Referral card data is incomplete");
    }
    const block: StreamCardBlock = {
      id: readPersistedBlockId(source) ?? stableBlockId("deepspace-card", source),
      type: "card",
      ...readPersistedBlockMetadata(source),
      title,
      content,
      tone: normalizeCardTone(payload.tone),
      layout,
      subtitle: typeof payload.subtitle === "string" ? payload.subtitle : null,
      image_url: typeof payload.image_url === "string" ? payload.image_url : null,
      image_alt: typeof payload.image_alt === "string" ? payload.image_alt : null,
      icon: isVisualIconName(payload.icon) ? payload.icon : null,
      href: typeof payload.href === "string" ? payload.href : null,
      metrics,
      score,
      primary_metric: primaryMetric,
      code: typeof payload.code === "string" ? payload.code : null,
      actions: Array.isArray(payload.actions)
        ? payload.actions.flatMap((item) => {
            if (!item || typeof item !== "object") return [];
            const action = item as Record<string, unknown>;
            if (typeof action.label !== "string") return [];
            return [
              {
                label: action.label,
                href: typeof action.href === "string" ? action.href : null,
                action: isCardAction(action.action) ? action.action : "open",
                content: typeof action.content === "string" ? action.content : null,
              },
            ];
          })
        : [],
      details,
      sources: Array.isArray(payload.sources)
        ? payload.sources.flatMap((item) => {
            const sourceItem = parseCardSource(item);
            return sourceItem ? [sourceItem] : [];
          })
        : [],
      source_markdown: source,
    };
    return block;
  } catch {
    return null;
  }
}

function parseInfographicPayload(source: string): StreamInfographicBlock | null {
  const normalized = normalizeInfographicPayload(
    source,
    readInfographicItemDescription,
    isVisualIconName,
  );
  if (!normalized) return null;
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    const block: StreamInfographicBlock = {
      id: readPersistedBlockId(source) ?? stableBlockId("deepspace-infographic", source),
      type: "infographic",
      ...readPersistedBlockMetadata(source),
      title: normalized.title,
      subtitle: normalized.subtitle,
      layout: normalized.layout,
      direction: normalized.direction,
      items: normalized.items,
      note: normalized.note,
      sources: Array.isArray(payload.sources)
        ? payload.sources.flatMap((entry) => {
            const sourceItem = parseCardSource(entry);
            return sourceItem ? [sourceItem] : [];
          })
        : [],
      source_markdown: source,
    };
    return block;
  } catch {
    return null;
  }
}

const DiffPreview = memo(function DiffPreview({ source }: { source: string }) {
  return (
    <pre
      data-testid="diff-preview"
      className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 py-3 text-xs leading-6"
    >
      <code className="block min-w-max font-mono">
        {source.split("\n").map((line, index) => {
          const tone =
            line.startsWith("+++") ||
            line.startsWith("---") ||
            line.startsWith("diff ") ||
            line.startsWith("index ")
              ? "text-violet-200"
              : line.startsWith("@@")
                ? "bg-cyan-300/10 text-cyan-100"
                : line.startsWith("+")
                  ? "bg-emerald-300/10 text-emerald-100"
                  : line.startsWith("-")
                    ? "bg-rose-300/10 text-rose-100"
                    : "text-cyan-100";
          return (
            <span key={`${index}-${line}`} className={`block min-h-6 px-4 ${tone}`}>
              {line || " "}
            </span>
          );
        })}
      </code>
    </pre>
  );
});
DiffPreview.displayName = "DiffPreview";

const DEEPSPACE_BLOCKQUOTE_CLASS =
  "deepspace-markdown-blockquote border-glass-border my-3 rounded-xl border border-l-4 border-l-cyan-500/60 bg-cyan-500/8 px-4 py-3 not-italic [&_p:first-of-type]:before:content-none [&_p:last-of-type]:after:content-none [&>p:first-child]:mt-0 [&>p:last-child]:mb-0";

const VisualMarkdownRenderer = memo(function VisualMarkdownRenderer({
  content,
  streaming = false,
  compact = false,
  messageId,
  onVisualBlockChange,
  onSaveVisualArtifact,
  onSaveHtmlArtifact,
  onImportGalleryAsset,
  onRetainGalleryAsset,
}: {
  content: string;
  streaming?: boolean;
  compact?: boolean;
  messageId?: string;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | StructuredBlock | Promise<void | boolean | StructuredBlock>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onSaveHtmlArtifact?: (filename: string, html: string) => Promise<void>;
  onImportGalleryAsset?: (
    messageId: string,
    url: string,
    retention: GalleryAssetRetention,
  ) => Promise<GalleryAssetRef>;
  onRetainGalleryAsset?: (messageId: string, fileId: string) => Promise<GalleryAssetRef>;
}) {
  const callbacks = useMemo<MarkdownVisualCallbacks>(
    () => ({
      messageId,
      onVisualBlockChange,
      onSaveVisualArtifact,
      onSaveHtmlArtifact,
      onImportGalleryAsset,
      onRetainGalleryAsset,
    }),
    [
      messageId,
      onImportGalleryAsset,
      onRetainGalleryAsset,
      onSaveVisualArtifact,
      onSaveHtmlArtifact,
      onVisualBlockChange,
    ],
  );
  const [visualCache] = useState(createMermaidRenderCache);
  const components = useMemo<Components>(
    () => ({
      pre: ({ children }) => <>{children}</>,
      code: ({ children, className, node, ...props }) => {
        const language = className?.match(/language-([^\s]+)/i)?.[1]?.toLowerCase() ?? "";
        const streamingVisual = language.startsWith(STREAMING_VISUAL_FENCE_PREFIX);
        const fenceLanguage = streamingVisual
          ? language.slice(STREAMING_VISUAL_FENCE_PREFIX.length)
          : language;
        const value = String(children).replace(/\n$/, "");
        const visualBlockKey = `${fenceLanguage}:${node?.position?.start.line ?? "unknown"}:${node?.position?.start.column ?? "unknown"}`;
        const inline = !className && !String(children).includes("\n");
        if (inline) {
          const pill = renderInlineStatusPill(value);
          if (pill) return pill;
          if (/^kbd:.+/i.test(value)) {
            return <KbdKeycap label={value.slice(4).trim()} />;
          }
          return (
            <code className={className} {...props}>
              {children}
            </code>
          );
        }
        const persistedFence = unwrapPersistedVisualFence(value);
        const visualKind = persistedFence?.kind ?? inferVisualFenceKind(fenceLanguage, value);
        const visualValue = persistedFence?.source ?? value;
        const visualLanguage = visualKind ?? language;
        // A complete visual fence can render while later prose is still
        // streaming. Keep unfinished fences as code so partial JSON/Mermaid
        // never mounts a broken or flashing visual.
        const visualReady = !streaming || streamingVisual;
        if (visualReady && visualLanguage === "mermaid" && visualValue.trim()) {
          const diagramId =
            readPersistedBlockId(visualValue) ?? stableBlockId("deepspace-mermaid", visualValue);
          const diagram: StreamDiagramBlock = {
            id: diagramId,
            block_id: diagramId,
            type: "diagram",
            title: "Diagram",
            diagram_type: "mermaid_flowchart",
            source: "mermaid",
            syntax: visualValue,
            source_mermaid: visualValue,
            source_markdown: `\`\`\`mermaid\n${visualValue}\n\`\`\``,
            schema_version: 1,
            revision: 0,
          };
          return (
            <VisualBlockExport block={diagram} onSaveArtifact={callbacks.onSaveVisualArtifact}>
              <MermaidPreview source={visualValue} blockKey={visualBlockKey} cache={visualCache} />
            </VisualBlockExport>
          );
        }
        if (visualReady && isAsciiDiagram(value)) return <AsciiDiagramPreview source={value} />;
        if (language === "diff" || language === "patch") return <DiffPreview source={value} />;
        if (visualReady && visualLanguage === "visual") {
          const blockId = readPersistedBlockId(value) ?? stableBlockId("deepspace-native-visual", value);
          const block: StreamDiagramBlock = {
            id: blockId,
            block_id: blockId,
            ...readPersistedBlockMetadata(value),
            type: "diagram",
            title: "Model-designed visual",
            diagram_type: "native_visual",
            source: "deepvisual_json",
            syntax: value,
            source_markdown: `\`\`\`visual\n${value}\n\`\`\``,
            schema_version: 1,
            revision: 0,
          };
          return (
            <DeepSpaceVisualPreview
              block={block}
              source={value}
              callbacks={callbacks}
            />
          );
        }
        if (visualReady && visualLanguage === "chart") {
          return <ChartPreview source={visualValue} callbacks={callbacks} />;
        }
        if (visualReady && visualLanguage === "card") {
          return <CardPreview source={visualValue} callbacks={callbacks} />;
        }
        if (
          visualReady &&
          (visualLanguage === "infographic" ||
            (visualLanguage === "json" && isInfographicJsonPayload(visualValue)))
        ) {
          return <InfographicPreview source={visualValue} callbacks={callbacks} />;
        }
        if (visualReady && visualLanguage === "graph") {
          return <GraphPreview source={visualValue} callbacks={callbacks} />;
        }
        if (visualReady && visualLanguage === "gallery") {
          return <GalleryPreview source={visualValue} callbacks={callbacks} />;
        }
        if (fenceLanguage === "calendar") {
          return <CalendarBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "component-preview" || fenceLanguage === "preview-tooltip") {
          return (
            <ComponentPreviewBlock source={value} streaming={!visualReady} defaultPreview />
          );
        }
        if (
          fenceLanguage === "email" ||
          fenceLanguage === "email-compose" ||
          fenceLanguage === "mail"
        ) {
          return <EmailComposeBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (
          fenceLanguage === "files" ||
          fenceLanguage === "file-preview" ||
          fenceLanguage === "attachments"
        ) {
          return <FilePreviewBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "menu" || fenceLanguage === "nested-menu") {
          return <NestedMenuBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "notification" || fenceLanguage === "notifications") {
          return <NotificationBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "radar" || fenceLanguage === "radar-chart") {
          return <RadarChartBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "cta" || fenceLanguage === "actions" || fenceLanguage === "buttons") {
          return (
            <ActionButtonsBlock source={value} streaming={!visualReady} defaultPreview />
          );
        }
        if (fenceLanguage === "kpi" || fenceLanguage === "stat-row" || fenceLanguage === "stats") {
          return <StatRowBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (
          fenceLanguage === "tweet" ||
          fenceLanguage === "twitter" ||
          fenceLanguage === "x-post" ||
          fenceLanguage === "social"
        ) {
          return <TwitterCardBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "weather" || fenceLanguage === "forecast") {
          return <WeatherBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "workflow" || fenceLanguage === "automation") {
          return <WorkflowCardBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "goal" || fenceLanguage === "okr") {
          return <GoalCardBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (
          fenceLanguage === "todo" ||
          fenceLanguage === "checklist" ||
          fenceLanguage === "tasks"
        ) {
          return <TodoBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (fenceLanguage === "gauge" || fenceLanguage === "meter") {
          return <GaugeChartBlock source={value} streaming={!visualReady} defaultPreview />;
        }
        if (visualReady && fenceLanguage === "html") {
          return (
            <HtmlPreview
              source={value}
              messageId={messageId ?? visualBlockKey}
              onSaveArtifact={callbacks.onSaveHtmlArtifact}
            />
          );
        }
        if (
          fenceLanguage === "widget" ||
          fenceLanguage === "ui" ||
          fenceLanguage === "generative-ui" ||
          fenceLanguage === "svg" ||
          (fenceLanguage === "xml" && value.trimStart().startsWith("<svg"))
        ) {
          return (
            <WidgetBlock
              source={value}
              language={fenceLanguage === "svg" ? "svg" : fenceLanguage}
              streaming={!visualReady}
              defaultPreview
            />
          );
        }
        return (
          <pre className="my-4 max-h-[min(50vh,35rem)] overflow-auto overscroll-contain rounded-xl border border-white/10 bg-black/30 p-4 text-xs leading-5 text-cyan-100">
            <code
              className={`${className ?? ""} block min-w-max font-mono [font-variant-ligatures:none]`}
              data-code-language={fenceLanguage || "text"}
              {...props}
            >
              {value ? renderHighlightedCode(value, fenceLanguage) : streaming ? " " : null}
            </code>
          </pre>
        );
      },
      table: ({ children }) => (
        <AdaptiveMarkdownTable
          onSaveToLibrary={
            callbacks.onSaveVisualArtifact
              ? (tableRows, tableId) => {
                  const [headers = [], ...rows] = tableRows;
                  const messagePart = (callbacks.messageId ?? "message").replace(
                    /[^a-zA-Z0-9_-]/g,
                    "-",
                  );
                  return callbacks.onSaveVisualArtifact?.({
                    id: `deepspace-table-${messagePart}-${tableId}`,
                    type: "table",
                    title: "Markdown table",
                    headers,
                    rows,
                  });
                }
              : undefined
          }
        >
          {children}
        </AdaptiveMarkdownTable>
      ),
      h1: ({ children }) => (
        <h1
          className={`${compact ? "mt-3 mb-2 pb-1 text-lg" : "mt-8 mb-4 pb-3 text-3xl"} border-b border-cyan-300/20 font-bold tracking-tight text-cyan-50`}
        >
          {children}
        </h1>
      ),
      h2: ({ children }) => (
        <h2
          className={`${compact ? "mt-3 mb-1 text-base" : "mt-7 mb-3 text-2xl"} font-semibold tracking-tight text-cyan-100`}
        >
          {children}
        </h2>
      ),
      h3: ({ children }) => (
        <h3
          className={`text-foreground ${compact ? "mt-2 mb-1 text-sm" : "mt-6 mb-2 text-xl"} font-semibold`}
        >
          {children}
        </h3>
      ),
      h4: ({ children }) => (
        <h4 className="text-foreground mt-5 mb-2 text-base font-semibold">{children}</h4>
      ),
      h5: ({ children }) => (
        <h5 className="text-foreground mt-4 mb-2 text-sm font-semibold">{children}</h5>
      ),
      h6: ({ children }) => (
        <h6 className="text-foreground/75 mt-4 mb-2 text-xs font-semibold tracking-wider uppercase">
          {children}
        </h6>
      ),
      th: DeepSpaceTableHeader,
      td: DeepSpaceTableCell,
      p: ({ children }) => {
        if (extractCalloutPrefix(children)) {
          return renderCalloutOrBlockquote(children, DEEPSPACE_BLOCKQUOTE_CLASS);
        }
        return (
          <p className={`text-foreground/90 ${compact ? "my-1 leading-5" : "my-3 leading-8"}`}>
            {children}
          </p>
        );
      },
      a: ({ href, children }) =>
        typeof href === "string" && isValidHttpUrl(href) ? (
          <LinkPreview
            href={href}
            className="font-medium text-cyan-300 underline decoration-cyan-300/40 underline-offset-4 hover:text-cyan-100"
          >
            {children}
          </LinkPreview>
        ) : (
          <a
            href={href}
            target="_blank"
            rel="noreferrer noopener"
            className="font-medium text-cyan-300 underline decoration-cyan-300/40 underline-offset-4 hover:text-cyan-100"
          >
            {children}
          </a>
        ),
      strong: ({ children }) => <strong className="font-semibold text-cyan-50">{children}</strong>,
      em: ({ children }) => <em className="text-foreground/90">{children}</em>,
      del: ({ children }) => <del className="text-foreground/50">{children}</del>,
      hr: () => <hr className="my-7 border-white/10" />,
      ul: ({ children }) => (
        <ul className={`${compact ? "my-1 space-y-0.5" : "my-2 space-y-2"} list-disc pl-5`}>
          {children}
        </ul>
      ),
      ol: ({ children }) => (
        <ol className={`${compact ? "my-1 space-y-0.5" : "my-2 space-y-2"} list-decimal pl-5`}>
          {children}
        </ol>
      ),
      li: ({ children }) => (
        <li
          className={`text-foreground/85 ${compact ? "leading-5" : ""} pl-1 marker:text-cyan-300`}
        >
          {children}
        </li>
      ),
      input: ({ checked, ...props }) =>
        typeof checked === "boolean" ? (
          <input
            {...props}
            type="checkbox"
            checked={checked}
            readOnly
            className="mr-2 accent-cyan-400"
          />
        ) : (
          <input {...props} />
        ),
      blockquote: ({ children }) => renderCalloutOrBlockquote(children, DEEPSPACE_BLOCKQUOTE_CLASS),
      img: ({ src, alt }) => (
        <span className="my-4 block max-w-full" data-markdown-image>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={src}
            alt={alt || "Markdown image"}
            loading="lazy"
            className="max-h-[34rem] max-w-full rounded-xl border border-white/10 bg-black/20 object-contain"
            onError={(event) => {
              event.currentTarget.hidden = true;
              event.currentTarget.nextElementSibling?.removeAttribute("hidden");
            }}
          />
          <span
            hidden
            className="text-foreground/55 rounded-xl border border-dashed border-white/15 px-3 py-2 text-xs"
          >
            Image unavailable at this URL.
          </span>
        </span>
      ),
    }),
    [
      callbacks,
      compact,
      messageId,
      streaming,
      visualCache,
    ],
  );
  // Stream events are already batched once per animation frame by
  // useDeepSpaceStream. Deferring a second time here caused each new delta to
  // cancel the renderer's pending frame, leaving paragraph-shaped stale text
  // onscreen until the provider paused or completed. Render the current live
  // value directly so Markdown structure appears as soon as its marker is
  // complete.
  const normalizedContent = useMemo(() => {
    const normalized = normalizeMarkdown(
      repairMismatchedVisualFences(
        normalizePersistedRichContent(
          compact ? normalizeThinkingDisplay(content) : stripDeepSpaceSourcesSection(content),
        ),
      ),
    );
    return streaming ? markCompletedVisualFences(normalized) : normalized;
  }, [compact, content, streaming]);

  return (
    <div
      className={`text-foreground/90 prose prose-invert my-3 max-w-none break-words ${compact ? "text-xs leading-5" : "leading-8"} ${streaming ? "is-streaming" : ""}`}
      aria-live={streaming ? "polite" : undefined}
    >
      <ReactMarkdown
        // Model output is untrusted and routinely includes dollar prices,
        // shell syntax, and copied LaTeX fragments. Do not run a LaTeX parser
        // in the chat surface: it can turn ordinary text into pathological
        // parser input. Mathematical notation remains readable as Markdown
        // text rather than risking a page-wide rendering failure.
        remarkPlugins={[remarkGfm]}
        components={components}
      >
        {normalizedContent || (streaming ? "\u00a0" : "")}
      </ReactMarkdown>
    </div>
  );
});

export default VisualMarkdownRenderer;

function isCardTone(value: unknown): value is NonNullable<StreamCardBlock["tone"]> {
  return (
    value === "info" ||
    value === "success" ||
    value === "warning" ||
    value === "error" ||
    value === "neutral"
  );
}

function normalizeCardTone(value: unknown): NonNullable<StreamCardBlock["tone"]> {
  const normalized = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (isCardTone(normalized)) return normalized;
  if (normalized === "positive") return "success";
  if (normalized === "caution") return "warning";
  if (normalized === "negative" || normalized === "critical") return "error";
  if (normalized === "informational") return "info";
  return "neutral";
}

function isCardAction(
  value: unknown,
): value is NonNullable<StreamCardBlock["actions"]>[number]["action"] {
  return value === "open" || value === "copy" || value === "download";
}

function readChartEquation(source: string): string | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    return typeof payload.equation === "string" && payload.equation.trim()
      ? payload.equation.trim()
      : null;
  } catch {
    return null;
  }
}

function readPersistedBlockId(source: string): string | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    const deepSpace = payload._deepSpace as Record<string, unknown> | undefined;
    const id = typeof deepSpace?.id === "string" ? deepSpace.id : payload.id;
    return typeof id === "string" && id.trim() ? id : null;
  } catch {
    return null;
  }
}

function readPersistedBlockMetadata(
  source: string,
): Pick<StreamChartBlock, "block_id" | "revision" | "schema_version"> {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    const deepSpace = payload._deepSpace as Record<string, unknown> | undefined;
    return {
      block_id:
        typeof deepSpace?.block_id === "string"
          ? deepSpace.block_id
          : typeof payload.block_id === "string"
          ? payload.block_id
          : typeof payload.id === "string"
            ? payload.id
            : undefined,
      revision:
        typeof deepSpace?.revision === "number" && Number.isInteger(deepSpace.revision)
          ? Math.max(0, deepSpace.revision)
          : typeof payload.revision === "number" && Number.isInteger(payload.revision)
          ? Math.max(0, payload.revision)
          : undefined,
      schema_version:
        typeof deepSpace?.schema_version === "number" && Number.isInteger(deepSpace.schema_version)
          ? Math.max(1, deepSpace.schema_version)
          : typeof payload.schema_version === "number" && Number.isInteger(payload.schema_version)
          ? Math.max(1, payload.schema_version)
          : undefined,
    };
  } catch {
    return {};
  }
}

function stableBlockId(prefix: string, source: string): string {
  let hash = 0;
  for (let index = 0; index < source.length; index += 1) {
    hash = (hash * 31 + source.charCodeAt(index)) | 0;
  }
  return `${prefix}-${Math.abs(hash).toString(36)}`;
}
