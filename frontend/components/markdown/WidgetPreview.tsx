"use client";

import {
  Check,
  Code2,
  Copy,
  Download,
  Eye,
  FolderPlus,
  Maximize2,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useId, useMemo, useState } from "react";
import { saveAevoraFile } from "@/app/dashboard/aevora/_lib/api";
import { buildRichWidgetHtml } from "@/app/dashboard/_components/RichCodePreviews";
import { renderHighlightedCode } from "@/app/dashboard/query/_components/CodeBlock";

export interface WidgetPreviewProps {
  source: string;
  language?: string;
  streaming?: boolean;
  defaultPreview?: boolean;
  testId?: string;
  heightMessageType?: string;
  downloadPrefix?: string;
  fullscreenLabel?: string;
  iframeTitle?: string;
}

export default function WidgetPreview({
  source,
  language = "widget",
  streaming = false,
  defaultPreview = true,
  testId = "shared-widget-block",
  heightMessageType = "shared-widget-height",
  downloadPrefix = "widget",
  fullscreenLabel = "Expanded Interactive Widget",
  iframeTitle = "Interactive Widget",
}: WidgetPreviewProps) {
  const widgetId = useId();
  const [mode, setMode] = useState<"preview" | "code">(defaultPreview ? "preview" : "code");
  const [height, setHeight] = useState(240);
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [savingWorkspace, setSavingWorkspace] = useState(false);
  const [savedWorkspace, setSavedWorkspace] = useState(false);
  const [workspaceError, setWorkspaceError] = useState(false);

  const srcDoc = useMemo(
    () => buildRichWidgetHtml(source, widgetId, heightMessageType),
    [heightMessageType, source, widgetId],
  );

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const payload = event.data as { type?: string; id?: string; height?: number } | null;
      if (
        payload &&
        payload.type === heightMessageType &&
        payload.id === widgetId &&
        typeof payload.height === "number" &&
        Number.isFinite(payload.height)
      ) {
        setHeight(
          Math.max(language === "svg" ? 220 : 120, Math.min(640, Math.ceil(payload.height) + 4)),
        );
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [heightMessageType, widgetId, language]);

  useEffect(() => {
    if (!expanded) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [expanded]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch {
      // Ignore clipboard failures in restricted contexts.
    }
  };

  const handleDownloadHtml = () => {
    const blob = new Blob([srcDoc], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${downloadPrefix}-${Date.now()}.html`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleSaveToWorkspace = async () => {
    if (savingWorkspace) return;
    setSavingWorkspace(true);
    setWorkspaceError(false);
    setSavedWorkspace(false);
    try {
      const saved = await saveAevoraFile(`widget-${Date.now()}.html`, srcDoc);
      if (!saved) {
        setWorkspaceError(true);
        return;
      }
      setSavedWorkspace(true);
      window.setTimeout(() => setSavedWorkspace(false), 1800);
    } catch {
      setWorkspaceError(true);
    } finally {
      setSavingWorkspace(false);
    }
  };

  if (streaming && defaultPreview) {
    return (
      <div className="my-3 rounded-2xl border border-emerald-500/25 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-800 dark:border-emerald-400/25 dark:bg-emerald-400/5 dark:text-emerald-100/80">
        <div className="flex items-center gap-2 font-medium">
          <Sparkles size={14} className="animate-pulse text-emerald-600 dark:text-emerald-300" />
          <span>Building interactive widget…</span>
        </div>
      </div>
    );
  }

  return (
    <div
      data-testid={testId}
      className="border-glass-border bg-surface-1/80 my-3 overflow-hidden rounded-2xl border dark:bg-black/30"
    >
      <div className="border-glass-border bg-surface-2/60 flex items-center justify-between gap-2 border-b px-3.5 py-2 text-[11px] dark:bg-white/[0.03]">
        <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-700 dark:text-emerald-200">
          <Sparkles size={12} className="text-emerald-600 dark:text-emerald-300" />
          {language === "svg"
            ? "SVG Preview"
            : language === "html"
              ? "HTML Preview"
              : "Interactive Widget"}
        </span>
        <div className="flex items-center gap-1">
          <div
            data-testid={`${testId}-mode-switch`}
            data-mode={mode}
            role="group"
            aria-label="Widget display mode"
            className="border-glass-border bg-background/70 relative isolate flex w-40 items-center rounded-lg border p-0.5 text-[10px] dark:bg-black/30"
          >
            <span
              data-testid={`${testId}-mode-indicator`}
              aria-hidden="true"
              className={`pointer-events-none absolute inset-y-0.5 left-0.5 z-0 w-[calc(50%_-_0.25rem)] rounded-md bg-emerald-700 shadow-sm transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none dark:bg-emerald-600 ${
                mode === "code" ? "translate-x-full" : "translate-x-0"
              }`}
            />
            <button
              type="button"
              aria-pressed={mode === "preview"}
              onClick={() => setMode("preview")}
              className={`relative z-10 inline-flex min-w-0 flex-1 items-center justify-center gap-1 rounded px-2 py-0.5 font-medium transition-colors duration-200 motion-reduce:transition-none ${
                mode === "preview"
                  ? "text-white"
                  : "text-foreground/60 hover:text-foreground"
              }`}
            >
              <Eye size={10} />
              Preview
            </button>
            <button
              type="button"
              aria-pressed={mode === "code"}
              onClick={() => setMode("code")}
              className={`relative z-10 inline-flex min-w-0 flex-1 items-center justify-center gap-1 rounded px-2 py-0.5 font-medium transition-colors duration-200 motion-reduce:transition-none ${
                mode === "code"
                  ? "text-white"
                  : "text-foreground/60 hover:text-foreground"
              }`}
            >
              <Code2 size={10} />
              Code
            </button>
          </div>
          <button
            type="button"
            onClick={handleDownloadHtml}
            aria-label="Download widget (.html)"
            title="Download widget (.html)"
            className="border-glass-border bg-background/70 text-foreground/65 hover:text-foreground rounded-lg border p-1.5 transition dark:bg-black/30"
          >
            <Download size={11} />
          </button>
          <button
            type="button"
            onClick={() => void handleSaveToWorkspace()}
            disabled={savingWorkspace}
            aria-label="Save widget to Aevora Workspace"
            title="Save widget to Aevora Workspace"
            className="border-glass-border bg-background/70 text-foreground/65 hover:text-foreground inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] transition dark:bg-black/30"
          >
            {savedWorkspace ? (
              <Check size={11} className="text-emerald-600 dark:text-emerald-400" />
            ) : (
              <FolderPlus size={11} />
            )}
            <span aria-live="polite">
              {savingWorkspace ? "Saving…" : savedWorkspace ? "Saved" : "Workspace"}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setExpanded(true)}
            aria-label="Expand widget fullscreen"
            title="Expand widget fullscreen"
            className="border-glass-border bg-background/70 text-foreground/65 hover:text-foreground rounded-lg border p-1.5 transition dark:bg-black/30"
          >
            <Maximize2 size={11} />
          </button>
          <button
            type="button"
            onClick={() => void handleCopy()}
            aria-label="Copy widget source"
            title="Copy widget source"
            className="border-glass-border bg-background/70 text-foreground/65 hover:text-foreground rounded-lg border p-1.5 transition dark:bg-black/30"
          >
            {copied ? (
              <Check size={11} className="text-emerald-600 dark:text-emerald-400" />
            ) : (
              <Copy size={11} />
            )}
          </button>
        </div>
      </div>

      {mode === "preview" ? (
        <iframe
          title={iframeTitle}
          sandbox="allow-scripts"
          srcDoc={srcDoc}
          style={{ height }}
          className="block w-full border-0 bg-transparent"
        />
      ) : (
        <pre className="bg-surface-1/90 text-foreground max-h-[min(50vh,35rem)] overflow-auto overscroll-contain p-4 font-mono text-xs leading-6 dark:bg-[#090d16]">
          <code className="block min-w-max font-mono">
            {renderHighlightedCode(source, language)}
          </code>
        </pre>
      )}

      {workspaceError ? (
        <p
          role="alert"
          className="border-t border-rose-500/25 px-3.5 py-2 text-xs text-rose-700 dark:text-rose-200"
        >
          Could not save widget to Aevora Workspace. Try again.
        </p>
      ) : null}

      {expanded ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={fullscreenLabel}
          className="fixed inset-0 z-50 flex flex-col bg-black/80 p-4 backdrop-blur-sm sm:p-8"
        >
          <div className="mb-3 flex items-center justify-between rounded-2xl border border-white/15 bg-zinc-950/90 px-4 py-2.5 text-xs">
            <span className="inline-flex items-center gap-2 font-semibold text-emerald-200">
              <Sparkles size={14} className="text-emerald-300" />
              Interactive Widget
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleDownloadHtml}
                className="inline-flex items-center gap-1 rounded-lg border border-white/15 px-2.5 py-1 text-[11px] text-white/80 hover:text-white"
              >
                <Download size={12} />
                Download .html
              </button>
              <button
                type="button"
                onClick={() => setExpanded(false)}
                title="Close fullscreen"
                className="rounded-lg border border-white/15 p-1.5 text-white/80 hover:text-white"
              >
                <X size={14} />
              </button>
            </div>
          </div>
          <iframe
            title={`${iframeTitle} Fullscreen`}
            sandbox="allow-scripts"
            srcDoc={srcDoc}
            className="min-h-0 w-full flex-1 rounded-2xl border border-white/15 bg-zinc-950"
          />
        </div>
      ) : null}
    </div>
  );
}
