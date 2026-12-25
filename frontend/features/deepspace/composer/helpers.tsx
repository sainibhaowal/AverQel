import { Play, Square } from "lucide-react";

export type ComposerExtractionStatus = {
  state: "processing" | "extracted" | "no_text" | "unavailable" | "not_attempted";
  ocr_used: boolean;
};

export type ComposerAttachment = {
  id: string;
  name: string;
  type: string;
  size: number;
  previewUrl?: string;
  status: "uploading" | "processing" | "ready" | "error";
  error?: string;
  loaded?: number;
  file?: File;
  uploadId?: string;
  extractionStatus?: ComposerExtractionStatus | null;
};

export function attachmentExtractionLabel(
  status: ComposerExtractionStatus | null | undefined,
): string | null {
  if (!status || status.state === "not_attempted") return null;
  if (status.state === "processing") return "Uploaded · reading text";
  if (status.state === "extracted")
    return status.ocr_used ? "Text extracted · OCR used" : "Text extracted";
  if (status.state === "no_text") return "No readable text found";
  return "Text extraction unavailable";
}

export type AttachmentTooltipKind = "files" | "camera" | "library";

export type ActiveAttachmentTooltip = {
  kind: AttachmentTooltipKind;
  id: string;
  label: string;
  anchor: HTMLButtonElement;
  left: number;
  top: number;
};

export type DeepSpaceRuntimePhase =
  | "idle"
  | "typing"
  | "submitting"
  | "thinking"
  | "tool_calling"
  | "receiving"
  | "completed"
  | "error";

export const COMPOSER_INPUT_HISTORY_LIMIT = 50;

export const attachmentTooltipClassName =
  "averqel-tooltip-surface pointer-events-none fixed z-[10000] max-w-[min(18rem,calc(100vw-1.5rem))] -translate-y-full rounded-xl border px-3 py-2 text-left text-[11px] leading-4 font-semibold whitespace-normal shadow-xl";

export function getAttachmentTooltipPosition(anchor: HTMLButtonElement) {
  const bounds = anchor.getBoundingClientRect();
  const maxWidth = Math.min(288, Math.max(0, window.innerWidth - 24));
  const maxLeft = Math.max(12, window.innerWidth - maxWidth - 12);

  return {
    left: Math.min(Math.max(bounds.left, 12), maxLeft),
    top: Math.max(12, bounds.top - 8),
  };
}

export function SendIcon() {
  return <Play className="h-[18px] w-[18px] translate-x-px fill-current" strokeWidth={2.5} />;
}

export function resizeComposerTextarea(textarea: HTMLTextAreaElement) {
  const computedStyle = window.getComputedStyle(textarea);
  const px = (value: string) => Number.parseFloat(value) || 0;
  const lineHeight = px(computedStyle.lineHeight) || 24;
  const verticalPadding = px(computedStyle.paddingTop) + px(computedStyle.paddingBottom);
  const verticalBorder = px(computedStyle.borderTopWidth) + px(computedStyle.borderBottomWidth);
  const maxHeight = lineHeight * 5 + verticalPadding + verticalBorder;

  textarea.style.height = "auto";
  const contentHeight = textarea.scrollHeight + verticalBorder;
  textarea.style.height = `${Math.min(contentHeight, maxHeight)}px`;
  textarea.style.overflowY = contentHeight > maxHeight ? "auto" : "hidden";
}

export function StopIcon() {
  return <Square className="h-4 w-4 fill-current" strokeWidth={2.5} />;
}

export function formatDictationElapsed(seconds: number) {
  const boundedSeconds = Math.max(0, Math.min(600, Math.floor(seconds)));
  const minutes = Math.floor(boundedSeconds / 60);
  const remainingSeconds = boundedSeconds % 60;
  return `${minutes}:${String(remainingSeconds).padStart(2, "0")}`;
}
