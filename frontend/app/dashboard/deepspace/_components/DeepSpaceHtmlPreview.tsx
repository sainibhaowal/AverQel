"use client";

import {
  Check,
  Code2,
  Download,
  Expand,
  FileImage,
  FileText,
  FolderPlus,
  PanelTop,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { buildRichWidgetHtml } from "../../_components/RichCodePreviews";
import { downloadBlob } from "@/lib/client-export";

type ViewMode = "preview" | "code" | "split";

interface DeepSpaceHtmlPreviewProps {
  source: string;
  streaming?: boolean;
  messageId?: string;
  onSaveArtifact?: (filename: string, html: string) => Promise<void>;
}

const MIN_PREVIEW_HEIGHT = 240;
const MAX_PREVIEW_HEIGHT = 720;
const HTML_ACTION_CLASS =
  "inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/10 bg-black/30 px-2 text-[10px] text-white/75 transition hover:bg-white/10 hover:text-white disabled:cursor-wait disabled:opacity-55";

function safeFilename(value: string): string {
  const cleaned = value
    .trim()
    .replace(/[^a-zA-Z0-9._-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 100);
  return cleaned.toLowerCase().endsWith(".html") ? cleaned : `${cleaned || "deepspace-html"}.html`;
}

async function renderHtmlSnapshot(srcDoc: string): Promise<HTMLCanvasElement> {
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-same-origin");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText =
    "position:fixed;left:-100000px;top:0;width:1280px;height:900px;border:0;visibility:hidden";
  document.body.appendChild(frame);

  try {
    await new Promise<void>((resolve, reject) => {
      const timeout = window.setTimeout(
        () => reject(new Error("The HTML preview took too long to load.")),
        10_000,
      );
      frame.onload = () => {
        window.clearTimeout(timeout);
        resolve();
      };
      frame.onerror = () => {
        window.clearTimeout(timeout);
        reject(new Error("The HTML preview could not be prepared for export."));
      };
      frame.srcdoc = srcDoc;
    });

    const body = frame.contentDocument?.body;
    if (!body) throw new Error("The HTML preview is unavailable for export.");
    await frame.contentDocument?.fonts?.ready;
    const root = frame.contentDocument.documentElement;
    const width = Math.max(320, body.scrollWidth, root.scrollWidth, 1280);
    const height = Math.max(320, body.scrollHeight, root.scrollHeight, 900);
    const scale = Math.min(
      1,
      4096 / width,
      16_000 / height,
      Math.sqrt(24_000_000 / (width * height)),
    );
    const { default: html2canvas } = await import("html2canvas");
    return await html2canvas(body, {
      backgroundColor: "#ffffff",
      logging: false,
      scale,
      width,
      height,
      windowWidth: width,
      windowHeight: height,
      useCORS: false,
    });
  } finally {
    frame.remove();
  }
}

async function exportHtmlPreview(srcDoc: string, name: string, format: "png" | "pdf") {
  const canvas = await renderHtmlSnapshot(srcDoc);
  if (format === "png") {
    const blob = await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(
        (result) => (result ? resolve(result) : reject(new Error("PNG export failed."))),
        "image/png",
      ),
    );
    downloadBlob(blob, `${name}.png`);
    return;
  }

  const { jsPDF } = await import("jspdf");
  const pdf = new jsPDF({ unit: "pt", format: "a4", orientation: "portrait" });
  const margin = 28;
  const pageWidth = pdf.internal.pageSize.getWidth() - margin * 2;
  const pageHeight = pdf.internal.pageSize.getHeight() - margin * 2;
  const scale = pageWidth / canvas.width;
  const sourcePageHeight = Math.max(1, Math.floor(pageHeight / scale));

  for (let offsetY = 0, page = 0; offsetY < canvas.height; offsetY += sourcePageHeight, page += 1) {
    if (page > 0) pdf.addPage();
    const sliceHeight = Math.min(sourcePageHeight, canvas.height - offsetY);
    const slice = document.createElement("canvas");
    slice.width = canvas.width;
    slice.height = sliceHeight;
    const context = slice.getContext("2d");
    if (!context) throw new Error("PDF export could not prepare the HTML preview.");
    context.drawImage(
      canvas,
      0,
      offsetY,
      canvas.width,
      sliceHeight,
      0,
      0,
      canvas.width,
      sliceHeight,
    );
    pdf.addImage(
      slice.toDataURL("image/png"),
      "PNG",
      margin,
      margin,
      pageWidth,
      sliceHeight * scale,
    );
  }

  pdf.save(`${name}.pdf`);
}

function ModeButton({
  active,
  children,
  onClick,
  label,
}: {
  active: boolean;
  children: ReactNode;
  onClick: () => void;
  label: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      aria-label={label}
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition ${
        active ? "bg-cyan-400/20 text-cyan-100" : "text-white/60 hover:bg-white/10 hover:text-white"
      }`}
    >
      {children}
      {label}
    </button>
  );
}

export default function DeepSpaceHtmlPreview({
  source,
  streaming = false,
  messageId = "html-preview",
  onSaveArtifact,
}: DeepSpaceHtmlPreviewProps) {
  const [draftState, setDraftState] = useState({ source, draft: source });
  const draft = draftState.source === source ? draftState.draft : source;
  const [mode, setMode] = useState<ViewMode>("split");
  const [previewHeight, setPreviewHeight] = useState(380);
  const [expanded, setExpanded] = useState(false);
  const [filename, setFilename] = useState(() => safeFilename(`deepspace-html-${messageId}`));
  const [busy, setBusy] = useState<"save" | "png" | "pdf" | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const srcDoc = useMemo(
    () => buildRichWidgetHtml(draft, `${messageId}-html`, "deepspace-widget-height"),
    [draft, messageId],
  );

  useEffect(() => {
    if (!expanded) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [expanded]);

  const runExport = async (format: "png" | "pdf") => {
    if (busy) return;
    setBusy(format);
    setError(null);
    setStatus(null);
    try {
      await exportHtmlPreview(srcDoc, safeFilename(filename).replace(/\.html$/i, ""), format);
      setStatus(`Exported ${format.toUpperCase()}.`);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : `The ${format.toUpperCase()} export failed.`,
      );
    } finally {
      setBusy(null);
    }
  };

  const saveArtifact = async () => {
    if (!onSaveArtifact || busy) return;
    setBusy("save");
    setError(null);
    setStatus(null);
    try {
      await onSaveArtifact(safeFilename(filename), srcDoc);
      setStatus("Saved HTML artifact to DeepSpace Library.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The HTML artifact could not be saved.");
    } finally {
      setBusy(null);
    }
  };

  const downloadHtml = () => {
    downloadBlob(new Blob([srcDoc], { type: "text/html;charset=utf-8" }), safeFilename(filename));
  };

  const renderWorkspace = (expandedView = false) => {
    const height = expandedView ? "min(72vh, 900px)" : `${previewHeight}px`;
    const showPreview = mode !== "code";
    const showCode = mode !== "preview";
    return (
      <div
        className={`grid min-h-0 ${mode === "split" ? "grid-cols-1 xl:grid-cols-2" : "grid-cols-1"}`}
      >
        {showCode ? (
          <label className="flex min-h-0 flex-col border-b border-white/10 xl:border-r">
            <span className="sr-only">HTML source editor</span>
            <textarea
              aria-label="HTML source editor"
              value={draft}
              onChange={(event) => {
                setDraftState({ source, draft: event.target.value });
                setStatus(null);
              }}
              spellCheck={false}
              className="w-full resize-y overflow-auto bg-[#090d13] p-4 font-mono text-xs leading-5 text-cyan-100 outline-none selection:bg-cyan-300/25"
              style={{ height }}
            />
          </label>
        ) : null}
        {showPreview ? (
          <div className="min-w-0 overflow-hidden bg-[#090d13]">
            <iframe
              title={expandedView ? "Expanded DeepSpace HTML preview" : "DeepSpace HTML preview"}
              sandbox="allow-scripts"
              srcDoc={srcDoc}
              style={{ height }}
              className="block w-full border-0 bg-white"
            />
          </div>
        ) : null}
      </div>
    );
  };

  if (streaming) {
    return (
      <div className="my-4 rounded-2xl border border-cyan-400/25 bg-cyan-400/5 px-4 py-3 text-xs text-cyan-100/80">
        Rendering HTML preview when the code block is complete…
      </div>
    );
  }

  return (
    <section
      data-testid="deepspace-html-preview"
      className="my-4 overflow-hidden rounded-2xl border border-white/12 bg-black/30"
    >
      <div className="flex flex-col gap-2 border-b border-white/10 bg-white/[0.03] p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-1 rounded-xl border border-white/10 bg-black/30 p-1">
          <ModeButton
            active={mode === "preview"}
            label="Preview"
            onClick={() => setMode("preview")}
          >
            <PanelTop size={13} />
          </ModeButton>
          <ModeButton active={mode === "code"} label="Code" onClick={() => setMode("code")}>
            <Code2 size={13} />
          </ModeButton>
          <ModeButton active={mode === "split"} label="Split" onClick={() => setMode("split")}>
            <Expand size={13} />
          </ModeButton>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2 text-[10px] text-white/60">
            Preview height
            <input
              aria-label="Preview height"
              type="range"
              min={MIN_PREVIEW_HEIGHT}
              max={MAX_PREVIEW_HEIGHT}
              step={40}
              value={previewHeight}
              onChange={(event) => setPreviewHeight(Number(event.target.value))}
              className="w-24 accent-cyan-300"
            />
            <span className="w-10 tabular-nums">{previewHeight}px</span>
          </label>
          <label className="sr-only" htmlFor={`${messageId}-html-filename`}>
            HTML artifact filename
          </label>
          <input
            id={`${messageId}-html-filename`}
            aria-label="HTML artifact filename"
            value={filename}
            onChange={(event) => setFilename(event.target.value)}
            className="h-8 w-36 rounded-lg border border-white/10 bg-black/30 px-2 text-[10px] text-white/75 outline-none focus:border-cyan-300/50"
          />
          <button
            type="button"
            onClick={downloadHtml}
            className={HTML_ACTION_CLASS}
            aria-label="Download HTML"
          >
            <Download size={13} /> HTML
          </button>
          <button
            type="button"
            onClick={() => void runExport("png")}
            disabled={busy !== null}
            className={HTML_ACTION_CLASS}
            aria-label="Export HTML preview as PNG"
          >
            <FileImage size={13} /> {busy === "png" ? "PNG…" : "PNG"}
          </button>
          <button
            type="button"
            onClick={() => void runExport("pdf")}
            disabled={busy !== null}
            className={HTML_ACTION_CLASS}
            aria-label="Export HTML preview as PDF"
          >
            <FileText size={13} /> {busy === "pdf" ? "PDF…" : "PDF"}
          </button>
          {onSaveArtifact ? (
            <button
              type="button"
              onClick={() => void saveArtifact()}
              disabled={busy !== null}
              className={HTML_ACTION_CLASS}
              aria-label="Save HTML artifact to DeepSpace Library"
            >
              {busy === "save" ? <Check size={13} /> : <FolderPlus size={13} />}
              {busy === "save" ? "Saving…" : "Save artifact"}
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => setExpanded(true)}
            className={HTML_ACTION_CLASS}
            aria-label="Expand HTML preview"
          >
            <Expand size={13} /> Open view
          </button>
        </div>
      </div>
      {renderWorkspace()}
      {status ? (
        <p
          role="status"
          className="border-t border-emerald-400/15 px-3 py-2 text-xs text-emerald-200"
        >
          {status}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="border-t border-rose-400/20 px-3 py-2 text-xs text-rose-200">
          {error}
        </p>
      ) : null}
      {expanded ? (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/75 p-3 backdrop-blur-sm sm:p-8">
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Expanded HTML preview"
            className="flex max-h-[92vh] w-full max-w-[96vw] flex-col overflow-hidden rounded-2xl border border-white/15 bg-zinc-950 shadow-2xl"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-4 py-3">
              <span className="text-sm font-semibold text-cyan-100">
                HTML preview · expanded view
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <ModeButton
                  active={mode === "preview"}
                  label="Preview"
                  onClick={() => setMode("preview")}
                >
                  <PanelTop size={13} />
                </ModeButton>
                <ModeButton active={mode === "code"} label="Code" onClick={() => setMode("code")}>
                  <Code2 size={13} />
                </ModeButton>
                <ModeButton
                  active={mode === "split"}
                  label="Split"
                  onClick={() => setMode("split")}
                >
                  <Expand size={13} />
                </ModeButton>
                <button
                  type="button"
                  onClick={() => setExpanded(false)}
                  className={HTML_ACTION_CLASS}
                  aria-label="Close expanded HTML preview"
                >
                  <X size={14} /> Close
                </button>
              </div>
            </div>
            <div className="min-h-0 flex-1 overflow-auto">{renderWorkspace(true)}</div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
