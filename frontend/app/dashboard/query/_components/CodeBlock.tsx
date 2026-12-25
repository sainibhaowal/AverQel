"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Copy,
  Check,
  Eye,
  AlertTriangle,
  Move,
  ZoomIn,
  ZoomOut,
  LocateFixed,
  Download,
  ChevronDown,
  GitBranch,
} from "lucide-react";

import {
  exportDiagramPdf,
  exportDiagramPng,
  exportDiagramSvg,
  safeExportName,
} from "@/lib/export/client-export";

import { isMermaidErrorSvg } from "../_lib/mermaid";

interface CodeBlockProps {
  language?: string;
  value: string;
  incomplete?: boolean;
  enableRichPreview?: boolean;
  answerStreaming?: boolean;
  defaultPreviewOpen?: boolean;
  title?: string | null;
  description?: string | null;
}


import { renderHighlightedCode } from "@/features/query/code-block/syntax";
import {
  COLLAPSED_BODY_MIN_HEIGHT,
  MERMAID_EXPORT_ITEM_CLASS,
  MERMAID_PREVIEW_MAX_HEIGHT,
  MERMAID_PREVIEW_MIN_HEIGHT,
  createObjectUrl,
  getCodeBlockVariant,
  getCodeFileDescriptor,
  getCollapsedBodyHeightLimit,
  getShellClasses,
} from "@/features/query/code-block/theme-and-files";
import {
  getMermaidFamily,
  getMermaidMinimumHeight,
  hasMeaningfulSvgBounds,
  measureVisibleSvgContent,
  normalizeRenderedSvg,
  readSvgViewBoxBounds,
  sanitizeMermaidSyntax,
} from "@/features/query/code-block/mermaid-utils";

export { renderHighlightedCode, sanitizeMermaidSyntax };

function useStableId(prefix: string): string {
  const id = useId();
  return `${prefix}-${id.replace(/:/g, "")}`;
}

// FIX: Reactive dark mode — watches documentElement class changes via
// MutationObserver so theme switches after mount trigger a re-render.
// The old code read the class once at effect time and never updated.
function useMermaidTheme(): "dark" | "default" {
  const [theme, setTheme] = useState<"dark" | "default">(() => {
    if (typeof document === "undefined") return "default";
    return document.documentElement.classList.contains("dark") ? "dark" : "default";
  });

  useEffect(() => {
    if (typeof document === "undefined") return;

    const observer = new MutationObserver(() => {
      const isDark = document.documentElement.classList.contains("dark");
      setTheme(isDark ? "dark" : "default");
    });

    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });

    return () => observer.disconnect();
  }, []);

  return theme;
}


export default function CodeBlock({
  language,
  value,
  incomplete = false,
  enableRichPreview = true,
  answerStreaming = false,
  defaultPreviewOpen = false,
  title = null,
}: CodeBlockProps) {
  const sourceLanguage = (language ?? "code").trim().toLowerCase();
  const normalizedLanguage = ["gantt", "mmd", "mermaid-gantt", "mermaid_gantt"].includes(
    sourceLanguage,
  )
    ? "mermaid"
    : sourceLanguage;
  const normalizedMermaidValue =
    normalizedLanguage === "mermaid" ? sanitizeMermaidSyntax(value) : value;
  const codeValue = normalizedLanguage === "mermaid" ? normalizedMermaidValue : value;
  const shouldInitiallyOpenPreview =
    normalizedLanguage === "mermaid" && defaultPreviewOpen && !incomplete && !answerStreaming;
  const autoOpenIdentity = `${normalizedLanguage}:${defaultPreviewOpen ? "1" : "0"}:${normalizedMermaidValue}`;
  const supportsRichPreview =
    enableRichPreview &&
    normalizedLanguage === "mermaid";
  const mermaidFamily =
    normalizedLanguage === "mermaid" ? getMermaidFamily(normalizedMermaidValue) : "generic";
  const blockVariant = getCodeBlockVariant(normalizedLanguage, supportsRichPreview);
  const shellClasses = getShellClasses(blockVariant);
  const codeFileDescriptor = useMemo(
    () => getCodeFileDescriptor(normalizedLanguage, mermaidFamily),
    [mermaidFamily, normalizedLanguage],
  );

  const [copied, setCopied] = useState(false);
  // FIX: Separate copy error state so failed clipboard writes show feedback.
  const [copyError, setCopyError] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportingDiagram, setExportingDiagram] = useState<"png" | "pdf" | null>(null);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [renderedSvg, setRenderedSvg] = useState<string | null>(null);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [isExpanded, setIsExpanded] = useState(() => shouldInitiallyOpenPreview);
  const [hasAutoOpened, setHasAutoOpened] = useState(() => shouldInitiallyOpenPreview);
  const [isRendering, setIsRendering] = useState(false);
  const [panEnabled, setPanEnabled] = useState(false);
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [bodyHeight, setBodyHeight] = useState(420);
  const mountedRef = useRef(true);
  const codeBodyRef = useRef<HTMLPreElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const svgStageRef = useRef<HTMLDivElement | null>(null);
  const scaleRef = useRef(1);
  const offsetRef = useRef({ x: 0, y: 0 });
  const autoOpenIdentityRef = useRef(autoOpenIdentity);
  const dragStateRef = useRef<{ active: boolean; x: number; y: number }>({
    active: false,
    x: 0,
    y: 0,
  });

  // FIX: Stable ID — never changes after mount.
  const diagramId = useStableId("codeblock-diagram");
  // FIX: Reactive theme — updates on dark/light mode switch.
  const mermaidTheme = useMermaidTheme();
  const usesRelaxedMermaidSecurity = [
    "c4",
    "architecture-beta",
    "sankey",
    "packet",
    "kanban",
    "block-beta",
    "timeline",
    "mindmap",
    "journey",
    "pie",
    "xychart-beta",
  ].includes(mermaidFamily);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    scaleRef.current = scale;
  }, [scale]);

  useEffect(() => {
    offsetRef.current = offset;
  }, [offset]);

  useEffect(() => {
    if (!isExpanded) {
      dragStateRef.current.active = false;
      queueMicrotask(() => {
        setPanEnabled(false);
        setScale(1);
        setOffset({ x: 0, y: 0 });
      });
    }
  }, [isExpanded]);

  useEffect(() => {
    if (autoOpenIdentityRef.current === autoOpenIdentity) {
      return;
    }

    autoOpenIdentityRef.current = autoOpenIdentity;
    setHasAutoOpened(false);
  }, [autoOpenIdentity]);

  useEffect(() => {
    if (answerStreaming && isExpanded && normalizedLanguage !== "mermaid") {
      queueMicrotask(() => setIsExpanded(false));
    }
  }, [answerStreaming, isExpanded, normalizedLanguage]);

  useEffect(() => {
    if (
      defaultPreviewOpen &&
      normalizedLanguage === "mermaid" &&
      !incomplete &&
      !answerStreaming &&
      !isExpanded &&
      !hasAutoOpened
    ) {
      queueMicrotask(() => {
        setIsExpanded(true);
        setHasAutoOpened(true);
      });
    }
  }, [
    answerStreaming,
    defaultPreviewOpen,
    hasAutoOpened,
    incomplete,
    isExpanded,
    normalizedLanguage,
  ]);

  useEffect(() => {
    if (isExpanded) {
      return;
    }

    const element = codeBodyRef.current;
    if (!element) {
      return;
    }

    const updateHeight = () => {
      const minimumHeight =
        normalizedLanguage === "mermaid"
          ? getMermaidMinimumHeight(normalizedMermaidValue)
          : COLLAPSED_BODY_MIN_HEIGHT;
      const maximumHeight = getCollapsedBodyHeightLimit(normalizedLanguage);
      setBodyHeight(
        Math.min(maximumHeight, Math.max(minimumHeight, Math.ceil(element.scrollHeight))),
      );
    };

    updateHeight();

    if (typeof ResizeObserver === "undefined") {
      return;
    }

    const observer = new ResizeObserver(() => {
      updateHeight();
    });
    observer.observe(element);

    return () => observer.disconnect();
  }, [isExpanded, normalizedMermaidValue, normalizedLanguage]);

  useEffect(() => {
    if (!isExpanded || normalizedLanguage !== "mermaid") {
      return;
    }

    const updatePreviewHeight = () => {
      const availableHeight = Math.floor(window.innerHeight * 0.72);
      setBodyHeight(
        Math.max(MERMAID_PREVIEW_MIN_HEIGHT, Math.min(MERMAID_PREVIEW_MAX_HEIGHT, availableHeight)),
      );
    };

    updatePreviewHeight();
    window.addEventListener("resize", updatePreviewHeight);
    return () => window.removeEventListener("resize", updatePreviewHeight);
  }, [isExpanded, normalizedLanguage]);

  const clampScale = (nextScale: number) => Math.min(4.5, Math.max(0.25, nextScale));

  const getSvgBounds = () => {
    const stage = svgStageRef.current;
    const svg = stage?.querySelector("svg");
    if (!stage || !svg) {
      return null;
    }

    if (svg.dataset.averqelViewportNormalized === "true") {
      const normalizedViewBoxBounds = readSvgViewBoxBounds(svg);
      if (normalizedViewBoxBounds) {
        return normalizedViewBoxBounds;
      }
    }

    const measuredBounds = measureVisibleSvgContent(svg);
    if (measuredBounds) {
      return measuredBounds;
    }

    const viewBoxBounds = readSvgViewBoxBounds(svg);
    if (viewBoxBounds) {
      return viewBoxBounds;
    }

    let bbox: {
      x: number;
      y: number;
      width: number;
      height: number;
    } | null = null;
    try {
      const nextBbox = typeof svg.getBBox === "function" ? svg.getBBox() : null;
      if (
        nextBbox &&
        Number.isFinite(nextBbox.width) &&
        nextBbox.width > 0 &&
        Number.isFinite(nextBbox.height) &&
        nextBbox.height > 0
      ) {
        bbox = {
          x: nextBbox.x,
          y: nextBbox.y,
          width: nextBbox.width,
          height: nextBbox.height,
        };
      }
    } catch {
      // Ignore SVGs that cannot provide a bbox yet and fall back to the viewBox.
    }

    return bbox;
  };

  const getVisibleSvgBounds = () => {
    const stage = svgStageRef.current;
    const svg = stage?.querySelector("svg");
    if (!stage || !svg) {
      return null;
    }

    return measureVisibleSvgContent(svg);
  };

  const normalizeSvgViewport = (
    preferredBounds?: {
      x: number;
      y: number;
      width: number;
      height: number;
    } | null,
  ) => {
    const stage = svgStageRef.current;
    const svg = stage?.querySelector("svg");
    if (!stage || !svg || typeof svg.getBBox !== "function") {
      return null;
    }

    try {
      const bbox = preferredBounds ?? measureVisibleSvgContent(svg) ?? svg.getBBox();
      if (!(bbox.width > 0 && bbox.height > 0)) {
        return null;
      }

      const padding = 28;
      const width = Math.ceil(bbox.width + padding * 2);
      const height = Math.ceil(bbox.height + padding * 2);
      svg.setAttribute(
        "viewBox",
        `${Math.floor(bbox.x - padding)} ${Math.floor(bbox.y - padding)} ${width} ${height}`,
      );
      svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
      svg.setAttribute("width", `${width}`);
      svg.setAttribute("height", `${height}`);
      svg.setAttribute("overflow", "visible");
      svg.dataset.averqelViewportNormalized = "true";
      return {
        x: 0,
        y: 0,
        width,
        height,
      };
    } catch {
      // Ignore Mermaid SVGs that are not ready for bbox reads yet.
      return null;
    }
  };

  const computeCenteredOffset = useCallback(
    (
      nextScale: number,
      boundsOverride?: {
        x: number;
        y: number;
        width: number;
        height: number;
      } | null,
    ) => {
      const viewport = viewportRef.current;
      const bounds = boundsOverride ?? getSvgBounds();
      if (!viewport || !bounds) {
        return null;
      }

      return {
        x: (viewport.clientWidth - bounds.width * nextScale) / 2 - bounds.x * nextScale,
        y: (viewport.clientHeight - bounds.height * nextScale) / 2 - bounds.y * nextScale,
      };
    },
    [],
  );

  const centerDiagram = (nextScale: number) => {
    const centeredOffset = computeCenteredOffset(nextScale);
    setScale(nextScale);
    setOffset(centeredOffset ?? { x: 0, y: 0 });
  };

  const fitDiagram = useCallback(
    (
      boundsOverride?: {
        x: number;
        y: number;
        width: number;
        height: number;
      } | null,
    ) => {
      const viewport = viewportRef.current;
      const bounds = boundsOverride ?? getSvgBounds();
      if (!viewport || !bounds) {
        return;
      }

      const padding =
        mermaidFamily === "timeline" || mermaidFamily === "gantt" || mermaidFamily === "journey"
          ? 32
          : mermaidFamily === "classdiagram" || mermaidFamily === "erdiagram"
            ? 16
            : 56;
      let fitScale = clampScale(
        Math.min(
          (viewport.clientWidth - padding) / bounds.width,
          (viewport.clientHeight - padding) / bounds.height,
        ),
      );

      const minimumFitScale =
        mermaidFamily === "classdiagram" || mermaidFamily === "erdiagram"
          ? 0.9
          : mermaidFamily === "timeline" ||
              mermaidFamily === "journey" ||
              mermaidFamily === "gantt" ||
              mermaidFamily === "mindmap"
            ? 0.85
            : mermaidFamily === "flowchart" ||
                mermaidFamily === "graph" ||
                mermaidFamily === "statediagram"
              ? 0.7
              : 0.6;
      fitScale = clampScale(Math.max(minimumFitScale, fitScale));

      setScale(fitScale);
      setOffset(computeCenteredOffset(fitScale, bounds) ?? { x: 0, y: 0 });
    },
    [computeCenteredOffset, mermaidFamily],
  );

  const zoomAtViewportCenter = (multiplier: number) => {
    const viewport = viewportRef.current;
    const currentScale = scaleRef.current;
    const nextScale = clampScale(currentScale * multiplier);
    if (nextScale === currentScale || !viewport) {
      return;
    }

    const centerX = viewport.clientWidth / 2;
    const centerY = viewport.clientHeight / 2;
    const nextOffset = {
      x: centerX - ((centerX - offsetRef.current.x) / currentScale) * nextScale,
      y: centerY - ((centerY - offsetRef.current.y) / currentScale) * nextScale,
    };
    setScale(nextScale);
    setOffset(nextOffset);
  };

  useEffect(() => {
    if (!isExpanded || !renderedSvg || isRendering) {
      return;
    }

    let frame = 0;
    let cancelled = false;
    let rafId = 0;

    queueMicrotask(() => {
      setScale(1);
      setOffset({ x: 0, y: 0 });
    });

    const attemptFit = () => {
      if (cancelled) {
        return;
      }

      const viewport = viewportRef.current;
      const visibleBounds = getVisibleSvgBounds();
      if (
        viewport &&
        viewport.clientWidth > 0 &&
        viewport.clientHeight > 0 &&
        hasMeaningfulSvgBounds(visibleBounds)
      ) {
        const normalizedBounds = normalizeSvgViewport(visibleBounds);
        fitDiagram(normalizedBounds ?? visibleBounds);
        return;
      }

      if (frame < 20) {
        frame += 1;
        rafId = window.requestAnimationFrame(attemptFit);
        return;
      }

      const normalizedBounds = normalizeSvgViewport();
      const fallbackBounds = getSvgBounds();
      if (viewport && viewport.clientWidth > 0 && viewport.clientHeight > 0 && fallbackBounds) {
        fitDiagram(normalizedBounds ?? fallbackBounds);
      }
    };

    rafId = window.requestAnimationFrame(attemptFit);

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(rafId);
    };
  }, [bodyHeight, fitDiagram, isExpanded, renderedSvg, isRendering]);

  // FIX: handleCopy now catches clipboard permission errors and shows feedback.
  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeValue);
      setCopied(true);
      setCopyError(false);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopyError(true);
      window.setTimeout(() => setCopyError(false), 2000);
    }
  };

  const handleSave = () => {
    if (!codeValue.trim()) {
      return;
    }

    const objectUrl = createObjectUrl(codeValue, codeFileDescriptor.mimeType);
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = `${codeFileDescriptor.baseName}.${codeFileDescriptor.extension}`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  };

  const handleDiagramExport = async (format: "svg" | "png" | "pdf") => {
    if (!renderedSvg) return;
    const filename = `${safeExportName(title ?? codeFileDescriptor.baseName, "diagram")}.${format}`;
    setExportError(null);
    try {
      if (format === "svg") {
        exportDiagramSvg(renderedSvg, filename);
        return;
      }
      setExportingDiagram(format);
      if (format === "png") await exportDiagramPng(renderedSvg, filename);
      else await exportDiagramPdf(renderedSvg, filename);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Diagram export failed safely.");
      setCopyError(true);
      window.setTimeout(() => setCopyError(false), 2000);
    } finally {
      setExportingDiagram(null);
    }
  };

  useEffect(() => {
    let cancelled = false;

    async function renderRichPreview() {
      if (!supportsRichPreview) {
        setRenderedSvg(null);
        setRenderError(null);
        setIsRendering(false);
        return;
      }

      if (!isExpanded) {
        setIsRendering(false);
        return;
      }

      // Mermaid renders only on demand once the user opens the preview.
      if (incomplete) {
        setRenderedSvg(null);
        setRenderError(null);
        setIsRendering(false);
        return;
      }

      try {
        if (!cancelled && mountedRef.current) {
          setIsRendering(true);
        }
        if (normalizedLanguage === "mermaid") {
          const mermaidSource = normalizedMermaidValue;
          const mermaidModule = await import("mermaid");
          const mermaid = mermaidModule.default;
          const isDark = mermaidTheme === "dark";
          const isClassDiagram = mermaidFamily === "classdiagram";
          const mermaidThemeVariables: Record<string, unknown> = {
            primaryColor: isDark ? "#12345b" : "#e0f2fe",
            primaryTextColor: isDark ? "#e6f1ff" : "#102a43",
            primaryBorderColor: isDark ? "#60a5fa" : "#0284c7",
            secondaryColor: isDark ? "#102b4a" : "#ecfeff",
            secondaryTextColor: isDark ? "#e6f1ff" : "#102a43",
            tertiaryColor: isDark ? "#153550" : "#f0f9ff",
            tertiaryTextColor: isDark ? "#e6f1ff" : "#102a43",
            nodeTextColor: isDark ? "#e6f1ff" : "#102a43",
            lineColor: isDark ? "#8fb9e8" : "#475569",
            textColor: isDark ? "#e6f1ff" : "#102a43",
            mainBkg: isDark ? "#071a33" : "#f8fafc",
            clusterBkg: isDark ? "#0b2444" : "#e0f2fe",
            clusterBorder: isDark ? "#3b82f6" : "#7dd3fc",
            edgeLabelBackground: isDark ? "#071a33" : "#f8fafc",
            actorTextColor: isDark ? "#e6f1ff" : "#102a43",
            actorBorder: isDark ? "#8fb9e8" : "#334155",
          };

          if (!isClassDiagram) {
            mermaidThemeVariables.fontSize =
              mermaidFamily === "erdiagram"
                ? "14px"
                : mermaidFamily === "timeline" || mermaidFamily === "gantt"
                  ? "17px"
                  : "16px";
          }

          // FIX: Removed @ts-ignore — typed cast instead of broad suppression.
          (mermaid.initialize as (config: Record<string, unknown>) => void)({
            startOnLoad: false,
            securityLevel: usesRelaxedMermaidSecurity ? "loose" : "strict",
            suppressErrorRendering: true,
            theme: mermaidTheme,
            fontFamily: isClassDiagram
              ? undefined
              : '"IBM Plex Sans", "Segoe UI", ui-sans-serif, system-ui, -apple-system, sans-serif',
            flowchart: {
              useMaxWidth: false,
              htmlLabels: false,
              nodeSpacing: 42,
              rankSpacing: 54,
              curve: "basis",
            },
            sequence: { useMaxWidth: false, showSequenceNumbers: true },
            gantt: { useMaxWidth: false },
            themeVariables: mermaidThemeVariables,
          });

          try {
            const parsed = await mermaid.parse(mermaidSource, { suppressErrors: true });
            if (!parsed) {
              if (!cancelled && mountedRef.current) {
                setRenderError("Invalid Mermaid syntax.");
                setIsRendering(false);
              }
              return;
            }
          } catch (error) {
            if (!cancelled && mountedRef.current) {
              setRenderError(error instanceof Error ? error.message : "Invalid Mermaid syntax.");
              setIsRendering(false);
            }
            return;
          }

          // FIX: Uses stable diagramId — no new ID per render, no cache misses,
          // no orphaned SVG elements left in the DOM.
          const { svg } = await mermaid.render(diagramId, mermaidSource);

          if (isMermaidErrorSvg(svg)) {
            if (!cancelled && mountedRef.current) {
              setRenderedSvg(null);
              setRenderError("Mermaid could not render this diagram. Showing the source instead.");
              setIsRendering(false);
            }
            return;
          }

          if (!cancelled && mountedRef.current) {
            setRenderedSvg(normalizeRenderedSvg(svg, mermaidFamily, isDark));
            setRenderError(null);
            setIsRendering(false);
          }
          return;
        }

        setRenderedSvg(null);
        setRenderError(null);
        setIsRendering(false);
      } catch (error) {
        if (!cancelled && mountedRef.current) {
          setRenderedSvg(null);
          setRenderError(error instanceof Error ? error.message : "Unable to render preview.");
          setIsRendering(false);
        }
      }
    }

    void renderRichPreview();

    return () => {
      cancelled = true;
    };
  }, [
    incomplete,
    isExpanded,
    normalizedLanguage,
    supportsRichPreview,
    normalizedMermaidValue,
    mermaidTheme,
    diagramId,
    mermaidFamily,
    value,
    usesRelaxedMermaidSecurity,
  ]);

  return (
    <div className={`${shellClasses.shell} group`}>
      {/* Header bar */}
      {/* Header bar */}
      <div className={shellClasses.header}>
        <div className="flex min-w-0 items-center gap-2">
          <span className={shellClasses.label}>
            {normalizedLanguage === "mermaid" ? "DIAGRAM" : language || "code"}
          </span>
          {title ? (
            <>
              <div className="bg-border h-3 w-[1px]" />
              <h4 className="text-foreground truncate text-[13px] font-semibold tracking-tight">
                {title}
              </h4>
            </>
          ) : null}
        </div>
        <div
          className={`flex items-center gap-2 ${
            normalizedLanguage === "mermaid"
              ? "opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100"
              : ""
          }`}
        >
          {supportsRichPreview && isExpanded && !answerStreaming && renderedSvg && !isRendering ? (
            <div
              className={`flex items-center gap-1 rounded-lg border p-0.5 ${
                mermaidTheme === "dark"
                  ? "border-slate-700 bg-[#0b2444]"
                  : "border-slate-300 bg-white/95 shadow-sm"
              }`}
            >
              <button
                type="button"
                onClick={() => setPanEnabled((current) => !current)}
                className={`rounded-lg px-2 py-1.5 transition ${
                  panEnabled
                    ? "bg-primary/25 text-primary"
                    : mermaidTheme === "dark"
                      ? "text-slate-200/75 hover:bg-white/10 hover:text-white"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`}
                title="Toggle pan"
              >
                <Move size={14} />
              </button>
              <button
                type="button"
                onClick={() => zoomAtViewportCenter(1.2)}
                className={`rounded-lg px-2 py-1.5 transition ${
                  mermaidTheme === "dark"
                    ? "text-slate-200/75 hover:bg-white/10 hover:text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`}
                title="Zoom in"
              >
                <ZoomIn size={14} />
              </button>
              <button
                type="button"
                onClick={() => zoomAtViewportCenter(1 / 1.2)}
                className={`rounded-lg px-2 py-1.5 transition ${
                  mermaidTheme === "dark"
                    ? "text-slate-200/75 hover:bg-white/10 hover:text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`}
                title="Zoom out"
              >
                <ZoomOut size={14} />
              </button>
              <button
                type="button"
                onClick={() => fitDiagram()}
                className={`rounded-lg px-3 py-1.5 text-[11px] font-semibold transition ${
                  mermaidTheme === "dark"
                    ? "text-slate-200/75 hover:bg-white/10 hover:text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`}
                title="Fit diagram"
              >
                Fit
              </button>
              <button
                type="button"
                onClick={() => centerDiagram(scaleRef.current)}
                className={`rounded-lg px-2 py-1.5 transition ${
                  mermaidTheme === "dark"
                    ? "text-slate-200/75 hover:bg-white/10 hover:text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`}
                title="Center diagram"
              >
                <LocateFixed size={14} />
              </button>
            </div>
          ) : null}
          {normalizedLanguage === "mermaid" ? (
            <div className="relative">
              <button
                type="button"
                onClick={() => setExportMenuOpen((current) => !current)}
                className={shellClasses.button}
                aria-label="Export Mermaid diagram"
                aria-expanded={exportMenuOpen}
              >
                <Download size={13} />
                <span className="hidden sm:inline">Export</span>
                <ChevronDown size={13} />
              </button>
              {exportMenuOpen ? (
                <div className="theme-panel-strong border-border bg-card text-foreground absolute top-9 right-0 z-50 grid min-w-36 gap-1 rounded-lg border p-1 shadow-xl">
                  <button type="button" onClick={handleSave} className={MERMAID_EXPORT_ITEM_CLASS}>
                    Mermaid (.mmd)
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiagramExport("svg")}
                    disabled={!renderedSvg || isRendering}
                    className={MERMAID_EXPORT_ITEM_CLASS}
                  >
                    SVG
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiagramExport("png")}
                    disabled={!renderedSvg || isRendering || exportingDiagram !== null}
                    className={MERMAID_EXPORT_ITEM_CLASS}
                  >
                    {exportingDiagram === "png" ? "PNG…" : "PNG"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiagramExport("pdf")}
                    disabled={!renderedSvg || isRendering || exportingDiagram !== null}
                    className={MERMAID_EXPORT_ITEM_CLASS}
                  >
                    {exportingDiagram === "pdf" ? "PDF…" : "PDF"}
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <button
              type="button"
              onClick={handleSave}
              disabled={!codeValue.trim()}
              className={shellClasses.button}
              title={`Export as .${codeFileDescriptor.extension}`}
            >
              <Download size={13} />
              <span className="hidden sm:inline">Export .{codeFileDescriptor.extension}</span>
            </button>
          )}
          <button type="button" onClick={handleCopy} className={shellClasses.button}>
            {copied ? (
              <Check size={13} />
            ) : copyError ? (
              <AlertTriangle size={13} className="text-amber-500" />
            ) : (
              <Copy size={13} />
            )}
            <span className="hidden sm:inline">
              {copied ? "Copied" : copyError ? "Failed" : "Copy"}
            </span>
          </button>
          {supportsRichPreview ? (
            <button
              type="button"
              onClick={() => setIsExpanded((current) => !current)}
              disabled={incomplete || answerStreaming || !value.trim()}
              className={`${shellClasses.button} ${isExpanded ? "border-primary/20 bg-primary/10 text-primary" : ""}`}
              title="View diagram"
              aria-label={isExpanded ? "Hide View" : "View"}
            >
              <Eye size={13} />
              <span>{isExpanded ? "Hide View" : "View"}</span>
            </button>
          ) : null}
        </div>
      </div>
      {supportsRichPreview && isExpanded && !answerStreaming ? (
        isRendering || incomplete ? (
          <div className="px-4 py-4">
            <div className="border-primary/15 bg-primary/5 rounded-[1.5rem] border p-6 backdrop-blur-sm">
              <div className="flex items-center gap-4">
                <div className="bg-primary/10 text-primary border-primary/20 flex h-10 w-10 items-center justify-center rounded-2xl border">
                  <GitBranch size={20} />
                </div>
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="text-primary/90 text-sm font-semibold tracking-tight">
                      Processing Repository
                    </span>
                    <span className="bg-primary h-1.5 w-1.5 animate-ping rounded-full" />
                  </div>
                  <div className="text-primary/40 text-[11px] font-medium tracking-wide uppercase">
                    Analyzing Git Topology
                  </div>
                </div>
              </div>
              <div className="mt-5 space-y-2">
                <div className="bg-primary/5 h-2 w-full animate-pulse rounded-sm" />
                <div className="bg-primary/5 h-2 w-3/4 animate-pulse rounded-sm" />
                <div className="bg-primary/5 h-2 w-5/6 animate-pulse rounded-sm" />
              </div>
            </div>
          </div>
        ) : renderedSvg ? (
          <div
            ref={viewportRef}
            data-testid="diagram-stage"
            className={`relative overflow-hidden ${
              normalizedLanguage === "mermaid"
                ? mermaidTheme === "dark"
                  ? "bg-[#071a33]"
                  : "bg-slate-50"
                : "bg-slate-950/70"
            } ${panEnabled ? "cursor-grab active:cursor-grabbing" : "cursor-default"}`}
            style={{ height: bodyHeight }}
            onPointerDown={(event) => {
              if (!panEnabled) {
                return;
              }
              dragStateRef.current = { active: true, x: event.clientX, y: event.clientY };
              event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={(event) => {
              if (!panEnabled || !dragStateRef.current.active) {
                return;
              }

              const deltaX = event.clientX - dragStateRef.current.x;
              const deltaY = event.clientY - dragStateRef.current.y;
              dragStateRef.current = { active: true, x: event.clientX, y: event.clientY };
              setOffset((current) => ({
                x: current.x + deltaX,
                y: current.y + deltaY,
              }));
            }}
            onPointerUp={(event) => {
              dragStateRef.current.active = false;
              if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                event.currentTarget.releasePointerCapture(event.pointerId);
              }
            }}
            onPointerLeave={() => {
              dragStateRef.current.active = false;
            }}
          >
            <div className="absolute inset-0 overflow-hidden">
              <div
                ref={svgStageRef}
                data-visual-export-source={normalizedLanguage === "mermaid" ? "diagram" : undefined}
                className="absolute top-0 left-0 [&_svg]:block [&_svg]:max-w-none"
                style={{
                  transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
                  transformOrigin: "top left",
                  willChange: "transform",
                }}
                dangerouslySetInnerHTML={{ __html: renderedSvg }}
              />
            </div>
          </div>
        ) : renderError ? (
          <div className="px-4 py-4">
            <div className="rounded-[1.5rem] border border-amber-300/20 bg-amber-500/10 p-6 text-sm text-amber-100/85">
              {renderError}
            </div>
          </div>
        ) : (
          <div className="px-4 py-4">
            <div className="rounded-[1.5rem] border border-white/10 bg-white/5 p-6 text-sm text-white/70">
              Diagram render is not ready yet.
            </div>
          </div>
        )
      ) : (
        <pre
          ref={codeBodyRef}
          data-testid="highlighted-code-block"
          className={shellClasses.codeSurface}
          style={{ height: bodyHeight }}
        >
          <code className="relative block text-[13.5px] font-[var(--font-geist-mono,ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,Liberation_Mono,Courier_New,monospace)] sm:text-[14px]">
            <span className="pointer-events-none absolute whitespace-pre-wrap opacity-0">
              {codeValue}
            </span>
            {renderHighlightedCode(codeValue, normalizedLanguage)}
          </code>
        </pre>
      )}

      {renderError && !(supportsRichPreview && isExpanded && !answerStreaming) ? (
        <div className="border-glass-border/20 border-t px-4 py-3 text-xs text-amber-700 dark:text-amber-200/85">
          {renderError}
        </div>
      ) : null}
      {exportError ? (
        <div
          className="border-glass-border/20 border-t px-4 py-3 text-xs text-amber-700 dark:text-amber-200/85"
          role="alert"
        >
          {exportError}
        </div>
      ) : null}
    </div>
  );
}
