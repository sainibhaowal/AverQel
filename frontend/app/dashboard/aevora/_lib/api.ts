import { fetchWithAuth } from "@/lib/api";
import type { AevoraTranscriptEntry } from "@/app/context/VoiceAssistantContext";

export interface AevoraSession {
  session_id: string;
  conversation_id?: string;
  title: string;
  pinned: boolean;
  provider_id: string | null;
  model: string | null;
  created_at: string;
  updated_at: string;
  messages: AevoraTranscriptEntry[];
}

export interface AevoraWorkspaceFileSummary {
  filename: string;
  name?: string;
  kind?: "file" | "folder";
  parent?: string;
  size_bytes: number;
  updated_at: string;
  extension: string;
}

export interface AevoraWorkspaceFile extends AevoraWorkspaceFileSummary {
  content: string;
}

export interface AevoraFilePreview {
  filename: string;
  extension: string;
  kind: "image" | "pdf" | "markdown" | "libre_pdf" | "text";
  ocr_available?: boolean;
  libre_pdf_available?: boolean;
  text: string;
}

function encodeRelPath(path: string): string {
  return path
    .split("/")
    .filter(Boolean)
    .map((seg) => encodeURIComponent(seg))
    .join("/");
}

export async function listAevoraSessions(): Promise<AevoraSession[]> {
  const res = await fetchWithAuth("/voice/aevora/sessions");
  if (!res.ok) return [];
  const data = (await res.json()) as { items?: AevoraSession[] };
  return Array.isArray(data.items) ? data.items : [];
}

export async function createAevoraSession(payload: {
  title?: string;
  provider_id?: string | null;
  model?: string | null;
}): Promise<AevoraSession | null> {
  const res = await fetchWithAuth("/voice/aevora/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) return null;
  return (await res.json()) as AevoraSession;
}

export async function updateAevoraSession(
  sessionId: string,
  payload: {
    title?: string;
    pinned?: boolean;
    provider_id?: string | null;
    model?: string | null;
    messages?: AevoraTranscriptEntry[];
  },
): Promise<AevoraSession | null> {
  const res = await fetchWithAuth(`/voice/aevora/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.status === 404) return null;
  if (!res.ok) {
    throw new Error(`Could not save Aevora session (HTTP ${res.status}).`);
  }
  return (await res.json()) as AevoraSession;
}

export async function deleteAevoraSession(sessionId: string): Promise<boolean> {
  const res = await fetchWithAuth(`/voice/aevora/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
  return res.ok;
}

export async function listAevoraFiles(): Promise<AevoraWorkspaceFileSummary[]> {
  const res = await fetchWithAuth("/voice/aevora/files");
  if (!res.ok) return [];
  const data = (await res.json()) as { items?: AevoraWorkspaceFileSummary[] };
  return Array.isArray(data.items) ? data.items : [];
}

export async function readAevoraFile(filename: string): Promise<AevoraWorkspaceFile | null> {
  const res = await fetchWithAuth(`/voice/aevora/files/${encodeRelPath(filename)}`);
  if (!res.ok) return null;
  return (await res.json()) as AevoraWorkspaceFile;
}

export async function saveAevoraFile(
  filename: string,
  content: string,
): Promise<AevoraWorkspaceFile | null> {
  const res = await fetchWithAuth(`/voice/aevora/files/${encodeRelPath(filename)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });
  if (!res.ok) return null;
  return (await res.json()) as AevoraWorkspaceFile;
}

export async function deleteAevoraFile(filename: string): Promise<boolean> {
  const res = await fetchWithAuth(`/voice/aevora/files/${encodeRelPath(filename)}`, {
    method: "DELETE",
  });
  return res.ok;
}

export async function createAevoraFolder(path: string): Promise<AevoraWorkspaceFileSummary | null> {
  const res = await fetchWithAuth("/voice/aevora/folders", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
  if (!res.ok) return null;
  return (await res.json()) as AevoraWorkspaceFileSummary;
}

export async function renameAevoraPath(
  src: string,
  dst: string,
): Promise<AevoraWorkspaceFileSummary | null> {
  const res = await fetchWithAuth("/voice/aevora/files/rename", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ src, dst }),
  });
  if (!res.ok) return null;
  return (await res.json()) as AevoraWorkspaceFileSummary;
}

export async function copyAevoraPath(
  src: string,
  dst: string,
): Promise<AevoraWorkspaceFileSummary | null> {
  const res = await fetchWithAuth("/voice/aevora/files/copy", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ src, dst }),
  });
  if (!res.ok) return null;
  return (await res.json()) as AevoraWorkspaceFileSummary;
}

export async function fetchAevoraFileBlobUrl(filename: string): Promise<string | null> {
  const res = await fetchWithAuth(`/voice/aevora/files/${encodeRelPath(filename)}/raw`);
  if (!res.ok) return null;
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function fetchAevoraFilePreview(
  filename: string,
  ocr = false,
): Promise<AevoraFilePreview | null> {
  const query = ocr ? "?ocr=true" : "";
  const res = await fetchWithAuth(`/voice/aevora/files/${encodeRelPath(filename)}/preview${query}`);
  if (!res.ok) return null;
  return (await res.json()) as AevoraFilePreview;
}

export async function fetchAevoraPdfPreviewBlobUrl(filename: string): Promise<string | null> {
  const res = await fetchWithAuth(
    `/voice/aevora/files/${encodeRelPath(filename)}/preview?output=pdf`,
  );
  if (!res.ok) return null;
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function uploadAevoraFile(
  file: File,
  folder = "",
): Promise<AevoraWorkspaceFileSummary | null> {
  const form = new FormData();
  form.append("file", file);
  const query = folder ? `?folder=${encodeURIComponent(folder)}` : "";
  const res = await fetchWithAuth(`/voice/aevora/files/upload${query}`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) return null;
  return (await res.json()) as AevoraWorkspaceFileSummary;
}
