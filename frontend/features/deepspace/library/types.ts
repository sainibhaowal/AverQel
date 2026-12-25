import type { StructuredBlock } from "@/app/dashboard/deepspace/_lib/stream";

export type LibraryFile = {
  id: string;
  name: string;
  content_type: string;
  source: string;
  size_bytes: number;
  content?: string | null;
  parent_folder_id?: string | null;
  version?: number;
  is_binary?: boolean;
  extracted_text?: string | null;
  content_truncated?: boolean;
  download_url?: string | null;
  archive_entries?:
    | { name: string; directory: boolean; compressedSize: number; size: number }[]
    | null;
  extraction_status?: { state: string; text_available: boolean } | null;
};

export type LibraryFolder = { id: string; name: string; parent_folder_id?: string | null };
export type ArchiveSelection = { name: string; contentType: string };
export type UploadItem = {
  id: string;
  uploadId?: string;
  name: string;
  size: number;
  loaded: number;
  status: "queued" | "uploading" | "processing" | "complete" | "cancelled" | "error";
  error?: string;
};

export type LibraryUpload = {
  id: string;
  name: string;
  content_type: string;
  expected_size: number;
  chunk_size: number;
  total_chunks: number;
  received_chunks: number[];
  bytes_received: number;
  progress_percent: number;
  status: "pending" | "uploading" | "queued" | "processing" | "completed" | "failed" | "cancelled";
  file_id?: string | null;
  error?: string | null;
};

export type LibraryDrawerProps = {
  open: boolean;
  embedded?: boolean;
  conversationId: string | null;
  onClose: () => void;
  onVisualArtifactChange?: (block: StructuredBlock) => void | Promise<void>;
};

// Version the preference so older builds cannot restore the Files panel as a
// thin 44px strip after the layout has changed. Collapsing remains available
// through the panel control, but the safe default is always the full panel.
export const LIBRARY_FILES_COLLAPSED_KEY = "deepspace.library.files.collapsed.v2";
export const MAX_LIBRARY_EDITABLE_BYTES = 512 * 1024;

export function readApiErrorMessage(payload: unknown): string | null {
  if (!payload || typeof payload !== "object") return null;
  const record = payload as Record<string, unknown>;
  const detail = record.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = (detail as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message;
  }
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        item && typeof item === "object" ? (item as Record<string, unknown>).msg : null,
      )
      .filter((message): message is string => typeof message === "string" && Boolean(message.trim()));
    if (messages.length) return messages.join("; ");
  }
  const error = record.error;
  if (error && typeof error === "object") {
    const message = (error as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message;
  }
  return null;
}
