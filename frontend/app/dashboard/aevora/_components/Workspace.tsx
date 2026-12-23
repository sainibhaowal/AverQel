"use client";

import {
  Activity,
  Check,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  ClipboardPaste,
  Code2,
  Copy,
  Download,
  Eye,
  FileCode2,
  FileImage,
  FilePlus,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderOpen,
  FolderPlus,
  Globe2,
  Info,
  LayoutGrid,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  ScanText,
  Scissors,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useVoiceAssistant } from "@/app/context/VoiceAssistantContext";
import { closeBrowserSession } from "@/lib/browser-api";
import AevoraMarkdown from "./Markdown";
import {
  copyAevoraPath,
  createAevoraFolder,
  deleteAevoraFile,
  fetchAevoraFileBlobUrl,
  fetchAevoraFilePreview,
  fetchAevoraPdfPreviewBlobUrl,
  listAevoraFiles,
  readAevoraFile,
  renameAevoraPath,
  saveAevoraFile,
  uploadAevoraFile,
  type AevoraWorkspaceFile,
  type AevoraWorkspaceFileSummary,
} from "../_lib/api";
import { listBrowserSites, revokeBrowserSite } from "@/lib/browser-api";
import SandboxBrowserPanel from "@/app/dashboard/deepspace/_components/SandboxBrowserPanel";
import {
  DEFAULT_VOICE_ORB_SETTINGS,
  loadVoiceOrbSettings,
  resolveEffectiveAssistantName,
  resolveOrbThemeBands,
  saveVoiceOrbSettings,
  VOICE_ORB_STATE_LEGEND,
  VOICE_ORB_THEMES,
  type VoiceOrbSettings,
  type VoiceOrbThemeId,
} from "../_lib/settings";
import SourcesPanel from "./SourcesPanel";
import DiagnosticsPanel from "./DiagnosticsPanel";
import PipelinePicker from "./PipelinePicker";
import VoicePersonaDropdown from "./VoicePersonaDropdown";
import RoundedSelect from "@/components/ui/RoundedSelect";
import VoiceOrbView, { type VoiceOrbState } from "./OrbView";
import type { AevoraSourceCollection } from "../_lib/sources";

export type AevoraRightTab =
  | "start"
  | "files"
  | "browser"
  | "info"
  | "diagnostics"
  | "settings"
  | "sources"
  | "browser-sites";

function AevoraSwitch({
  checked,
  onChange,
  ariaLabel,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  ariaLabel: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60 ${
        checked
          ? "border-emerald-600 bg-emerald-600 shadow-[0_0_12px_rgba(16,185,129,0.3)] dark:border-emerald-500 dark:bg-emerald-500"
          : "border-emerald-950/20 bg-emerald-950/15 dark:border-white/15 dark:bg-white/10"
      }`}
    >
      <span
        className={`pointer-events-none inline-block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform duration-200 ${
          checked ? "translate-x-4" : "translate-x-0.5"
        }`}
      />
    </button>
  );
}

function AevoraRangeSlider({
  min,
  max,
  step,
  value,
  onChange,
  ariaLabel,
}: {
  min: number;
  max: number;
  step: number;
  value: number;
  onChange: (next: number) => void;
  ariaLabel?: string;
}) {
  const pct = max > min ? Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100)) : 0;
  return (
    <input
      type="range"
      aria-label={ariaLabel}
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      style={{
        background: `linear-gradient(to right, #10b981 0%, #06b6d4 ${pct}%, rgba(16, 83, 55, 0.16) ${pct}%, rgba(16, 83, 55, 0.16) 100%)`,
      }}
      className="h-1.5 w-full cursor-pointer appearance-none rounded-full accent-emerald-500 [&::-moz-range-thumb]:h-3.5 [&::-moz-range-thumb]:w-3.5 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-emerald-500 [&::-moz-range-thumb]:bg-white [&::-moz-range-thumb]:shadow-sm [&::-webkit-slider-thumb]:h-3.5 [&::-webkit-slider-thumb]:w-3.5 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-emerald-500 [&::-webkit-slider-thumb]:bg-white [&::-webkit-slider-thumb]:shadow-sm"
    />
  );
}

const AEVORA_TAB_META: Record<
  AevoraRightTab,
  { label: string; description: string; icon: typeof FolderOpen; accentClass: string }
> = {
  start: {
    label: "Start",
    description: "Choose a workspace surface to begin.",
    icon: LayoutGrid,
    accentClass: "text-emerald-500 dark:text-emerald-300",
  },
  files: {
    label: "Workspace files",
    description: "Browse, edit, and preview files in this session",
    icon: FolderOpen,
    accentClass: "text-amber-500 dark:text-amber-300",
  },
  sources: {
    label: "Sources",
    description: "Inspect web research citations from this conversation",
    icon: Globe2,
    accentClass: "text-cyan-500 dark:text-cyan-300",
  },
  browser: {
    label: "Browser",
    description: "Full-page isolated sandbox browser for this conversation",
    icon: Globe2,
    accentClass: "text-cyan-500 dark:text-cyan-300",
  },
  info: {
    label: "States",
    description: "Live voice orb states and tool activity legend",
    icon: Info,
    accentClass: "text-violet-500 dark:text-violet-300",
  },
  diagnostics: {
    label: "Diagnostics & Logs",
    description: "End-to-end turn trajectory, stage latency, failovers, and voice logs",
    icon: Activity,
    accentClass: "text-sky-500 dark:text-sky-300",
  },
  settings: {
    label: "Settings",
    description: "Customize voice orb theme, sensitivity, and behavior",
    icon: SlidersHorizontal,
    accentClass: "text-emerald-500 dark:text-emerald-300",
  },
  "browser-sites": {
    label: "Browser sites",
    description: "Manage approved isolated-browser sites and revocations",
    icon: ShieldCheck,
    accentClass: "text-amber-500 dark:text-amber-300",
  },
};

const AEVORA_SHORT_TAB_LABELS: Record<AevoraRightTab, string> = {
  start: "Start",
  files: "Files",
  browser: "Browser",
  sources: "Sources",
  info: "States",
  diagnostics: "Logs",
  settings: "Settings",
  "browser-sites": "Browser sites",
};

interface AevoraRightWorkspacePaneProps {
  activeTab: AevoraRightTab;
  width: number;
  onTabChange: (tab: AevoraRightTab) => void;
  onClose: () => void;
  sources: AevoraSourceCollection | null;
  selectedSourceId: string | null;
}

type PreviewKind = "image" | "pdf" | "office" | "html" | "markdown" | "csv" | "code" | "text";

const IMAGE_EXTS = new Set([
  "png",
  "jpg",
  "jpeg",
  "gif",
  "webp",
  "svg",
  "bmp",
  "ico",
  "tiff",
  "tif",
]);
const OFFICE_EXTS = new Set([
  "docx",
  "doc",
  "odt",
  "rtf",
  "xlsx",
  "xlsm",
  "xls",
  "ods",
  "pptx",
  "ppt",
  "odp",
]);
const MARKDOWN_EXTS = new Set(["md", "mdx", "markdown"]);
const CODE_EXTS = new Set([
  "ts",
  "tsx",
  "js",
  "jsx",
  "py",
  "json",
  "yaml",
  "yml",
  "css",
  "scss",
  "sql",
  "sh",
  "bash",
  "rs",
  "go",
  "toml",
  "xml",
  "c",
  "cpp",
  "java",
  "rb",
  "php",
]);

function resolvePreviewKind(extension: string): PreviewKind {
  const ext = extension.toLowerCase();
  if (IMAGE_EXTS.has(ext)) return "image";
  if (ext === "pdf") return "pdf";
  if (OFFICE_EXTS.has(ext)) return "office";
  if (ext === "html" || ext === "htm") return "html";
  if (MARKDOWN_EXTS.has(ext)) return "markdown";
  if (ext === "csv" || ext === "tsv") return "csv";
  if (CODE_EXTS.has(ext)) return "code";
  return "text";
}

function renderFileIcon(extension: string) {
  const kind = resolvePreviewKind(extension);
  if (kind === "image") return <FileImage size={13} className="shrink-0 text-amber-400" />;
  if (kind === "csv") return <FileSpreadsheet size={13} className="shrink-0 text-emerald-500" />;
  if (kind === "code" || kind === "html")
    return <FileCode2 size={13} className="shrink-0 text-violet-400" />;
  if (kind === "pdf" || kind === "office")
    return <FileText size={13} className="shrink-0 text-rose-400" />;
  return <FileText size={13} className="shrink-0 text-cyan-500" />;
}

function parseCsvRows(text: string): string[][] {
  return text
    .split(/\r?\n/)
    .filter((line) => line.trim().length > 0)
    .slice(0, 100)
    .map((line) => line.split(",").map((cell) => cell.trim().replace(/^"|"$/g, "")));
}

export default function AevoraRightWorkspacePane({
  activeTab,
  width,
  onTabChange,
  onClose,
  sources,
  selectedSourceId,
}: AevoraRightWorkspacePaneProps) {
  const ctx = useVoiceAssistant();
  const reduceMotion = useReducedMotion();
  const contentTransition = reduceMotion
    ? { duration: 0 }
    : { duration: 0.18, ease: [0.22, 1, 0.36, 1] as const };
  const [files, setFiles] = useState<AevoraWorkspaceFileSummary[]>([]);
  const [expandedFolders, setExpandedFolders] = useState<Set<string>>(() => new Set());
  const [activeFolder, setActiveFolder] = useState("");
  const [clipboard, setClipboard] = useState<{ path: string; mode: "copy" | "cut" } | null>(null);
  const [renamingPath, setRenamingPath] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [openTabs, setOpenTabs] = useState<string[]>([]);
  const [previewOrbState, setPreviewOrbState] = useState<VoiceOrbState | null>(null);
  const [previewAudioPhase, setPreviewAudioPhase] = useState(0);
  const [openSurfaceTabs, setOpenSurfaceTabs] = useState<AevoraRightTab[]>(() => [activeTab]);
  const [surfaceCloseError, setSurfaceCloseError] = useState<string | null>(null);
  const effectiveOpenSurfaceTabs = useMemo(
    () => (openSurfaceTabs.includes(activeTab) ? openSurfaceTabs : [...openSurfaceTabs, activeTab]),
    [activeTab, openSurfaceTabs],
  );

  useEffect(() => {
    if (
      activeTab !== "info" ||
      (previewOrbState !== "listening" &&
        previewOrbState !== "speaking" &&
        previewOrbState !== "duplex")
    ) {
      return;
    }
    const timer = window.setInterval(() => {
      setPreviewAudioPhase((p) => p + 0.28);
    }, 60);
    return () => window.clearInterval(timer);
  }, [activeTab, previewOrbState]);

  const handleOpenSurfaceTab = (tab: AevoraRightTab) => {
    setOpenSurfaceTabs((prev) => (prev.includes(tab) ? prev : [...prev, tab]));
    onTabChange(tab);
  };

  const handleCloseSurfaceTab = (tab: AevoraRightTab) => {
    setSurfaceCloseError(null);
    if (tab === "browser") {
      void closeBrowserSession({ product: "aevora", conversationId: ctx?.activeSessionId ?? null }).catch(
        (error: unknown) =>
          setSurfaceCloseError(
            error instanceof Error ? error.message : "Unable to close the Aevora browser session.",
          ),
      );
    }
    const remaining = effectiveOpenSurfaceTabs.filter((item) => item !== tab);
    if (remaining.length === 0) {
      if (tab === "start") {
        onClose();
        return;
      }
      setOpenSurfaceTabs(["start"]);
      onTabChange("start");
      return;
    }
    setOpenSurfaceTabs(remaining);
    if (activeTab === tab) {
      const closedIndex = effectiveOpenSurfaceTabs.indexOf(tab);
      const nextTab = remaining[Math.max(0, closedIndex - 1)] ?? remaining[0]!;
      onTabChange(nextTab);
    }
  };

  const handleClosePane = () => {
    setSurfaceCloseError(null);
    if (effectiveOpenSurfaceTabs.includes("browser")) {
      void closeBrowserSession({ product: "aevora", conversationId: ctx?.activeSessionId ?? null }).catch(
        () => {
          // Hiding the pane must stay responsive even when the browser service is unavailable.
        },
      );
    }
    onClose();
  };
  const [selectedFile, setSelectedFile] = useState<AevoraWorkspaceFile | null>(null);
  const [binaryPreviewUrl, setBinaryPreviewUrl] = useState<string | null>(null);
  const [extractedText, setExtractedText] = useState<string | null>(null);
  const [loadingOcr, setLoadingOcr] = useState(false);
  const [draftContent, setDraftContent] = useState("");
  const [viewMode, setViewMode] = useState<"preview" | "raw">("preview");
  const [newEntryName, setNewEntryName] = useState("");
  const [creatingKind, setCreatingKind] = useState<"file" | "folder" | null>(null);
  const [savingFile, setSavingFile] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const draftContentByFileRef = useRef(new Map<string, string>());
  const viewModeByFileRef = useRef(new Map<string, "preview" | "raw">());

  const loadFiles = useCallback(async () => {
    const items = await listAevoraFiles();
    setFiles(items);
  }, []);

  useEffect(() => {
    queueMicrotask(() => {
      void loadFiles();
    });
  }, [ctx?.workspaceRefreshNonce, loadFiles]);

  useEffect(() => {
    return () => {
      if (binaryPreviewUrl) URL.revokeObjectURL(binaryPreviewUrl);
    };
  }, [binaryPreviewUrl]);

  const clearBinaryUrl = () => {
    setBinaryPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
  };

  const handleOpenFile = async (filename: string, preserveCurrentDraft = true) => {
    if (preserveCurrentDraft && selectedFile) {
      draftContentByFileRef.current.set(selectedFile.filename, draftContent);
      viewModeByFileRef.current.set(selectedFile.filename, viewMode);
    }
    setOpenTabs((prev) => (prev.includes(filename) ? prev : [...prev, filename]));
    const summary = files.find((f) => f.filename === filename);
    const ext = summary?.extension || filename.split(".").pop() || "";
    const kind = resolvePreviewKind(ext);
    setExtractedText(null);

    if (kind === "image" || kind === "pdf") {
      const url = await fetchAevoraFileBlobUrl(filename);
      clearBinaryUrl();
      setBinaryPreviewUrl(url);
      setSelectedFile({
        filename,
        size_bytes: summary?.size_bytes ?? 0,
        updated_at: summary?.updated_at ?? "",
        extension: ext,
        content: "",
      });
      setDraftContent("");
      draftContentByFileRef.current.set(filename, "");
      setViewMode("preview");
      viewModeByFileRef.current.set(filename, "preview");
      return;
    }

    if (kind === "office") {
      clearBinaryUrl();
      const [pdfUrl, preview] = await Promise.all([
        fetchAevoraPdfPreviewBlobUrl(filename),
        fetchAevoraFilePreview(filename, false),
      ]);
      if (pdfUrl) setBinaryPreviewUrl(pdfUrl);
      if (preview?.text) setExtractedText(preview.text);
      setSelectedFile({
        filename,
        size_bytes: summary?.size_bytes ?? 0,
        updated_at: summary?.updated_at ?? "",
        extension: ext,
        content: preview?.text ?? "",
      });
      const officeDraft = draftContentByFileRef.current.has(filename)
        ? (draftContentByFileRef.current.get(filename) ?? "")
        : (preview?.text ?? "");
      draftContentByFileRef.current.set(filename, officeDraft);
      setDraftContent(officeDraft);
      const officeViewMode = viewModeByFileRef.current.get(filename) ?? "preview";
      viewModeByFileRef.current.set(filename, officeViewMode);
      setViewMode(officeViewMode);
      return;
    }

    clearBinaryUrl();
    const file = await readAevoraFile(filename);
    if (file) {
      setSelectedFile(file);
      const fileDraft = draftContentByFileRef.current.has(filename)
        ? (draftContentByFileRef.current.get(filename) ?? "")
        : file.content;
      draftContentByFileRef.current.set(filename, fileDraft);
      setDraftContent(fileDraft);
      const defaultViewMode =
        kind === "markdown" || kind === "csv" || kind === "code" || kind === "html"
          ? "preview"
          : "raw";
      const fileViewMode = viewModeByFileRef.current.get(filename) ?? defaultViewMode;
      viewModeByFileRef.current.set(filename, fileViewMode);
      setViewMode(fileViewMode);
    }
  };

  const handleRunOcr = async () => {
    if (!selectedFile) return;
    setLoadingOcr(true);
    const preview = await fetchAevoraFilePreview(selectedFile.filename, true);
    setLoadingOcr(false);
    setExtractedText(preview?.text?.trim() || "(No text detected in this file.)");
  };

  const handleCloseTab = (filename: string) => {
    draftContentByFileRef.current.delete(filename);
    viewModeByFileRef.current.delete(filename);
    setOpenTabs((prev) => {
      const next = prev.filter((item) => item !== filename);
      if (selectedFile?.filename === filename) {
        const fallback = next[next.length - 1];
        if (fallback) {
          void handleOpenFile(fallback, false);
        } else {
          setSelectedFile(null);
          setDraftContent("");
          setExtractedText(null);
          clearBinaryUrl();
        }
      }
      return next;
    });
  };

  const handleCreateEntry = async (event: React.FormEvent) => {
    event.preventDefault();
    const cleaned = newEntryName.trim().replace(/^\/+/, "");
    if (!cleaned || !creatingKind) return;
    const relPath = activeFolder && !cleaned.includes("/") ? `${activeFolder}/${cleaned}` : cleaned;
    setSavingFile(true);
    if (creatingKind === "folder") {
      const created = await createAevoraFolder(relPath);
      setSavingFile(false);
      if (created) {
        setExpandedFolders((prev) => new Set(prev).add(created.filename));
        setActiveFolder(created.filename);
        setCreatingKind(null);
        setNewEntryName("");
        await loadFiles();
      }
      return;
    }
    const created = await saveAevoraFile(relPath, "");
    setSavingFile(false);
    if (created) {
      if (activeFolder) {
        setExpandedFolders((prev) => new Set(prev).add(activeFolder));
      }
      setCreatingKind(null);
      setNewEntryName("");
      setOpenTabs((prev) => (prev.includes(created.filename) ? prev : [...prev, created.filename]));
      setSelectedFile(created);
      setDraftContent(created.content);
      draftContentByFileRef.current.set(created.filename, created.content);
      setViewMode("raw");
      viewModeByFileRef.current.set(created.filename, "raw");
      await loadFiles();
    }
  };

  const handleUploadFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const uploaded = await uploadAevoraFile(file, activeFolder);
    if (uploaded) {
      await loadFiles();
      await handleOpenFile(uploaded.filename);
    }
  };

  const handleRenameSubmit = async (srcPath: string) => {
    const cleaned = renameDraft.trim().replace(/^\/+/, "");
    setRenamingPath(null);
    if (!cleaned || cleaned === srcPath) return;
    const parent = srcPath.includes("/") ? srcPath.slice(0, srcPath.lastIndexOf("/")) : "";
    const dst = cleaned.includes("/") || !parent ? cleaned : `${parent}/${cleaned}`;
    const moved = await renameAevoraPath(srcPath, dst);
    if (moved) {
      const cachedDraft = draftContentByFileRef.current.get(srcPath);
      if (cachedDraft !== undefined) {
        draftContentByFileRef.current.set(moved.filename, cachedDraft);
        draftContentByFileRef.current.delete(srcPath);
      }
      const cachedViewMode = viewModeByFileRef.current.get(srcPath);
      if (cachedViewMode !== undefined) {
        viewModeByFileRef.current.set(moved.filename, cachedViewMode);
        viewModeByFileRef.current.delete(srcPath);
      }
      setOpenTabs((prev) => prev.map((t) => (t === srcPath ? moved.filename : t)));
      if (selectedFile?.filename === srcPath) {
        await handleOpenFile(moved.filename, false);
      }
      await loadFiles();
    }
  };

  const handlePaste = async () => {
    if (!clipboard) return;
    const baseName = clipboard.path.split("/").pop() || clipboard.path;
    const targetPrefix = activeFolder ? `${activeFolder}/` : "";
    let dst = `${targetPrefix}${baseName}`;
    if (clipboard.mode === "copy" && files.some((f) => f.filename === dst)) {
      const dotIdx = baseName.lastIndexOf(".");
      const stem = dotIdx > 0 ? baseName.slice(0, dotIdx) : baseName;
      const ext = dotIdx > 0 ? baseName.slice(dotIdx) : "";
      dst = `${targetPrefix}${stem}-copy${ext}`;
    }
    const ok =
      clipboard.mode === "cut"
        ? await renameAevoraPath(clipboard.path, dst)
        : await copyAevoraPath(clipboard.path, dst);
    if (ok) {
      if (clipboard.mode === "cut") setClipboard(null);
      await loadFiles();
    }
  };

  const handleToggleFolder = (folderPath: string) => {
    setActiveFolder((prev) => (prev === folderPath ? "" : folderPath));
    setExpandedFolders((prev) => {
      const next = new Set(prev);
      if (next.has(folderPath)) next.delete(folderPath);
      else next.add(folderPath);
      return next;
    });
  };

  const handleCollapseToggleAll = () => {
    if (expandedFolders.size > 0) {
      setExpandedFolders(new Set());
      setActiveFolder("");
    } else {
      const allFolders = files.filter((f) => f.kind === "folder").map((f) => f.filename);
      setExpandedFolders(new Set(allFolders));
    }
  };

  const visibleEntries = useMemo(() => {
    return files.filter((item) => {
      if (!item.parent) return true;
      const segments = item.parent.split("/");
      let acc = "";
      for (const seg of segments) {
        acc = acc ? `${acc}/${seg}` : seg;
        if (!expandedFolders.has(acc)) return false;
      }
      return true;
    });
  }, [expandedFolders, files]);

  const handleSaveSelected = async () => {
    if (!selectedFile) return;
    setSavingFile(true);
    const updated = await saveAevoraFile(selectedFile.filename, draftContent);
    setSavingFile(false);
    if (updated) {
      setSelectedFile(updated);
      draftContentByFileRef.current.set(updated.filename, updated.content);
      setSavedNotice(true);
      window.setTimeout(() => setSavedNotice(false), 1200);
      await loadFiles();
    }
  };

  const handleDeleteSelected = async (filename: string) => {
    if (await deleteAevoraFile(filename)) {
      handleCloseTab(filename);
      await loadFiles();
    }
  };

  const handleDownloadSelected = () => {
    if (!selectedFile) return;
    if (binaryPreviewUrl) {
      const a = document.createElement("a");
      a.href = binaryPreviewUrl;
      a.download = selectedFile.filename;
      a.click();
      return;
    }
    const blob = new Blob([draftContent], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = selectedFile.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const previewKind: PreviewKind = selectedFile
    ? resolvePreviewKind(selectedFile.extension)
    : "text";

  const csvRows = useMemo(
    () => (previewKind === "csv" ? parseCsvRows(draftContent) : null),
    [draftContent, previewKind],
  );

  const codeLines = useMemo(() => {
    if (previewKind !== "code") return [];
    return draftContent.split(/\r?\n/);
  }, [draftContent, previewKind]);

  const [localSettings, setLocalSettings] = useState<VoiceOrbSettings>(() =>
    loadVoiceOrbSettings(),
  );
  const settings = ctx?.orbSettings ?? localSettings;
  const updateSettings = (patch: Partial<VoiceOrbSettings>) => {
    const next = { ...settings, ...patch };
    setLocalSettings(next);
    saveVoiceOrbSettings(next);
  };
  const [customNameDraft, setCustomNameDraft] = useState(
    () => settings.customAssistantName ?? "",
  );
  const [nameAppliedToast, setNameAppliedToast] = useState(false);

  const inputBands = ctx?.inputBands ?? [0, 0, 0];
  const outputBands = ctx?.outputBands ?? [0, 0, 0];

  return (
    <aside
      id="aevora-right-workspace-pane"
      className="border-glass-border bg-surface-1 flex h-full shrink-0 flex-col overflow-hidden rounded-2xl border shadow-sm"
      style={{ width, flexBasis: width }}
    >
      {/* Right Pane Tabs */}
      <div className="border-border/70 flex items-start justify-between gap-1 border-b px-2.5 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
          {effectiveOpenSurfaceTabs.map((id) => {
            const TabIcon = AEVORA_TAB_META[id].icon;
            const shortLabel = AEVORA_SHORT_TAB_LABELS[id];
            const isActive = activeTab === id;
            return (
              <div
                key={id}
                className={`group relative inline-flex shrink-0 items-center rounded-lg text-[11px] font-semibold transition-colors ${
                  isActive
                    ? "text-emerald-700 dark:text-emerald-200"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {isActive ? (
                  <motion.span
                    layoutId="aevora-workspace-active-tab"
                    aria-hidden="true"
                    className="absolute inset-0 rounded-lg bg-emerald-500/15"
                    transition={contentTransition}
                  />
                ) : null}
                <button
                  type="button"
                  onClick={() => onTabChange(id)}
                  className="relative z-[1] inline-flex items-center gap-1.5 py-1.5 pr-1 pl-2.5"
                >
                  <TabIcon size={13} />
                  <span>{shortLabel}</span>
                </button>
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    void handleCloseSurfaceTab(id);
                  }}
                  aria-label={`Close ${shortLabel} tab`}
                  title={`Close ${shortLabel} tab`}
                  className="relative z-[1] mr-1 rounded p-0.5 opacity-70 transition hover:bg-black/10 hover:opacity-100 dark:hover:bg-white/10"
                >
                  <X size={11} />
                </button>
              </div>
            );
          })}
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
          <button
            type="button"
            onClick={() => handleOpenSurfaceTab("start")}
            aria-label="Open workspace launcher"
            title="Open workspace launcher"
            className="text-muted-foreground hover:text-foreground hover:bg-surface-2 rounded-lg p-1 transition"
          >
            <Plus size={14} />
          </button>
          <button
            type="button"
            onClick={handleClosePane}
            aria-label="Close right pane"
            title="Close right pane"
            className="text-muted-foreground hover:text-foreground hover:bg-surface-2 rounded-lg p-1 transition"
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {surfaceCloseError ? (
        <p role="alert" className="border-b border-rose-500/20 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-200">
          {surfaceCloseError} Close the Browser tab again to retry.
        </p>
      ) : null}

      <AnimatePresence initial={false} mode="wait">
        {activeTab === "start" ? (
          <motion.div
            key="aevora-start-tab"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
            transition={contentTransition}
            className="flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-5 py-8"
          >
            <div className="w-full max-w-xs space-y-5">
              <div className="flex flex-col items-center text-center">
                <span className="border-glass-border bg-surface-2 mb-3 inline-flex h-10 w-10 items-center justify-center rounded-2xl border text-emerald-400 shadow-sm">
                  <LayoutGrid size={18} />
                </span>
                <h2 className="text-foreground text-sm font-semibold">Aevora Workspace</h2>
                <p className="text-muted-foreground mt-1 text-xs">
                  Choose a workspace surface to begin.
                </p>
              </div>

              <div className="space-y-2">
                <p className="text-muted-foreground px-1 font-mono text-[10px] font-semibold tracking-wider uppercase">
                  Start
                </p>
                {([
                  "files",
                  "browser",
                  "sources",
                  "info",
                  "diagnostics",
                  "settings",
                  "browser-sites",
                ] as const).map((tabId) => {
                  const meta = AEVORA_TAB_META[tabId];
                  const CardIcon = meta.icon;
                  return (
                    <button
                      key={tabId}
                      type="button"
                      onClick={() => handleOpenSurfaceTab(tabId)}
                      className="border-glass-border bg-surface-2/60 hover:bg-surface-2 flex w-full items-center gap-3 rounded-xl border px-3.5 py-2.5 text-left transition hover:border-emerald-500/35"
                    >
                      <span
                        className={`bg-background/60 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${meta.accentClass}`}
                      >
                        <CardIcon size={15} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="text-foreground block text-xs font-semibold">
                          {meta.label}
                        </span>
                        <span className="text-muted-foreground block truncate text-[11px]">
                          {meta.description}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </motion.div>
        ) : null}
        {activeTab === "sources" ? (
          <motion.div
            key="aevora-sources-tab"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
            transition={contentTransition}
            className="flex min-h-0 flex-1 flex-col"
          >
            <SourcesPanel collection={sources} selectedSourceId={selectedSourceId} />
          </motion.div>
        ) : null}
        {/* Tab 1: Aevora Workspace Explorer */}
        {activeTab === "files" ? (
          <motion.div
            key="aevora-files-tab"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
            transition={contentTransition}
            className="flex min-h-0 flex-1 flex-col"
          >
            {/* Explorer Toolbar (New File, New Folder, Upload, Refresh, Collapse/Expand, Paste) */}
            <div className="border-border/70 flex items-center justify-between gap-1 border-b px-2.5 py-2">
              <div className="flex min-w-0 items-center gap-1.5">
                <span className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
                  Files ({files.filter((f) => f.kind !== "folder").length})
                </span>
                {activeFolder ? (
                  <button
                    type="button"
                    onClick={() => setActiveFolder("")}
                    title="Target folder (click to reset to root)"
                    className="max-w-[90px] truncate rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[9px] text-emerald-600 dark:text-emerald-300"
                  >
                    /{activeFolder}
                  </button>
                ) : null}
              </div>
              <div className="flex items-center gap-0.5">
                <input
                  ref={uploadInputRef}
                  type="file"
                  onChange={(e) => void handleUploadFile(e)}
                  className="hidden"
                />
                {clipboard ? (
                  <button
                    type="button"
                    onClick={() => void handlePaste()}
                    title={`Paste (${clipboard.mode}) into ${activeFolder || "root"}`}
                    className="hover:bg-surface-1 rounded-md p-1.5 text-emerald-500"
                  >
                    <ClipboardPaste size={13} />
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={() => setCreatingKind((k) => (k === "file" ? null : "file"))}
                  title="New File"
                  className={`hover:bg-surface-1 rounded-md p-1.5 ${
                    creatingKind === "file"
                      ? "text-emerald-500"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <FilePlus size={13} />
                </button>
                <button
                  type="button"
                  onClick={() => setCreatingKind((k) => (k === "folder" ? null : "folder"))}
                  title="New Folder"
                  className={`hover:bg-surface-1 rounded-md p-1.5 ${
                    creatingKind === "folder"
                      ? "text-emerald-500"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <FolderPlus size={13} />
                </button>
                <button
                  type="button"
                  onClick={() => uploadInputRef.current?.click()}
                  title="Upload File"
                  className="text-muted-foreground hover:text-foreground hover:bg-surface-1 rounded-md p-1.5"
                >
                  <Upload size={13} />
                </button>
                <button
                  type="button"
                  onClick={() => void loadFiles()}
                  title="Refresh Explorer"
                  className="text-muted-foreground hover:text-foreground hover:bg-surface-1 rounded-md p-1.5"
                >
                  <RefreshCw size={13} />
                </button>
                <button
                  type="button"
                  onClick={handleCollapseToggleAll}
                  title={expandedFolders.size > 0 ? "Collapse Folders" : "Expand All Folders"}
                  className="text-muted-foreground hover:text-foreground hover:bg-surface-1 rounded-md p-1.5"
                >
                  {expandedFolders.size > 0 ? (
                    <ChevronsDownUp size={13} />
                  ) : (
                    <ChevronsUpDown size={13} />
                  )}
                </button>
              </div>
            </div>

            <AnimatePresence initial={false}>
              {creatingKind ? (
                <motion.form
                  initial={{ opacity: 0, height: 0, y: reduceMotion ? 0 : -4 }}
                  animate={{ opacity: 1, height: "auto", y: 0 }}
                  exit={{ opacity: 0, height: 0, y: reduceMotion ? 0 : -4 }}
                  transition={contentTransition}
                  onSubmit={(e) => void handleCreateEntry(e)}
                  className="border-border/70 flex items-center gap-1.5 border-b p-2"
                >
                  <input
                    type="text"
                    value={newEntryName}
                    onChange={(e) => setNewEntryName(e.target.value)}
                    placeholder={creatingKind === "folder" ? "reports/2026" : "notes.md or app.py"}
                    className="border-glass-border bg-background/80 text-foreground h-7 flex-1 rounded-lg border px-2 text-xs outline-none"
                  />
                  <button
                    type="submit"
                    disabled={savingFile || !newEntryName.trim()}
                    className="h-7 rounded-lg bg-emerald-600 px-2.5 text-[11px] font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    Create
                  </button>
                </motion.form>
              ) : null}
            </AnimatePresence>

            {/* Collapsible Folder & File Tree */}
            <div className="custom-scrollbar border-glass-border max-h-40 space-y-0.5 overflow-y-auto border-b p-1.5">
              <AnimatePresence initial={false} mode="popLayout">
                {visibleEntries.length === 0 ? (
                  <motion.p
                    key="empty-workspace"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    transition={contentTransition}
                    className="text-muted-foreground px-2 py-3 text-[11px]"
                  >
                    No workspace files yet. Create a file/folder, upload, or ask Aevora to save
                    artifacts.
                  </motion.p>
                ) : (
                  visibleEntries.map((item) => {
                    const isFolder = item.kind === "folder";
                    const depth = item.filename.split("/").length - 1;
                    const active = isFolder
                      ? activeFolder === item.filename
                      : selectedFile?.filename === item.filename;
                    const isExpanded = isFolder && expandedFolders.has(item.filename);
                    const displayName =
                      item.name || item.filename.split("/").pop() || item.filename;
                    const isCut = clipboard?.mode === "cut" && clipboard.path === item.filename;

                    return (
                      <motion.div
                        key={item.filename}
                        style={{ paddingLeft: `${8 + depth * 12}px` }}
                        layout
                        initial={{ opacity: 0, height: 0, y: reduceMotion ? 0 : 5 }}
                        animate={{ opacity: 1, height: "auto", y: 0 }}
                        exit={{ opacity: 0, height: 0, y: reduceMotion ? 0 : -3 }}
                        transition={contentTransition}
                        className={`group flex items-center justify-between rounded-lg py-1 pr-1.5 text-xs transition ${
                          active
                            ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-200"
                            : "text-foreground/85 hover:bg-surface-1"
                        } ${isCut ? "opacity-50" : ""}`}
                      >
                        {renamingPath === item.filename ? (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              void handleRenameSubmit(item.filename);
                            }}
                            className="flex flex-1 items-center gap-1"
                          >
                            <input
                              type="text"
                              autoFocus
                              value={renameDraft}
                              onChange={(e) => setRenameDraft(e.target.value)}
                              onBlur={() => void handleRenameSubmit(item.filename)}
                              className="border-glass-border bg-background text-foreground h-6 flex-1 rounded border px-1.5 text-[11px] outline-none"
                            />
                          </form>
                        ) : (
                          <>
                            <button
                              type="button"
                              onClick={() =>
                                isFolder
                                  ? handleToggleFolder(item.filename)
                                  : void handleOpenFile(item.filename)
                              }
                              className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                            >
                              {isFolder ? (
                                <>
                                  <motion.span
                                    animate={{ rotate: isExpanded ? 90 : 0 }}
                                    transition={contentTransition}
                                    className="text-muted-foreground flex shrink-0"
                                  >
                                    <ChevronRight size={12} />
                                  </motion.span>
                                  {isExpanded ? (
                                    <FolderOpen size={13} className="shrink-0 text-amber-400" />
                                  ) : (
                                    <Folder size={13} className="shrink-0 text-amber-400" />
                                  )}
                                </>
                              ) : (
                                renderFileIcon(item.extension)
                              )}
                              <span className="truncate font-medium">{displayName}</span>
                            </button>
                            <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition group-hover:opacity-100">
                              <button
                                type="button"
                                onClick={() => setClipboard({ path: item.filename, mode: "copy" })}
                                title="Copy"
                                className="text-muted-foreground hover:text-foreground rounded p-0.5"
                              >
                                <Copy size={11} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setClipboard({ path: item.filename, mode: "cut" })}
                                title="Cut"
                                className="text-muted-foreground hover:text-foreground rounded p-0.5"
                              >
                                <Scissors size={11} />
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setRenamingPath(item.filename);
                                  setRenameDraft(displayName);
                                }}
                                title="Rename"
                                className="text-muted-foreground hover:text-foreground rounded p-0.5"
                              >
                                <Pencil size={11} />
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleDeleteSelected(item.filename)}
                                title="Delete"
                                className="text-muted-foreground rounded p-0.5 hover:text-rose-500"
                              >
                                <Trash2 size={11} />
                              </button>
                            </div>
                          </>
                        )}
                      </motion.div>
                    );
                  })
                )}
              </AnimatePresence>
            </div>

            {/* Browser-Style Open File Tabs */}
            <AnimatePresence initial={false}>
              {openTabs.length > 0 ? (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  transition={contentTransition}
                  className="border-border/70 bg-surface-1/60 flex flex-wrap items-center gap-1 border-b px-2 py-1.5"
                >
                  <AnimatePresence initial={false} mode="popLayout">
                    {openTabs.map((tabName) => {
                      const isActive = selectedFile?.filename === tabName;
                      const tabExt = tabName.split(".").pop() || "";
                      const tabLabel = tabName.split("/").pop() || tabName;
                      return (
                        <motion.div
                          key={tabName}
                          title={tabName}
                          layout
                          initial={{
                            opacity: 0,
                            x: reduceMotion ? 0 : 8,
                            scale: reduceMotion ? 1 : 0.98,
                          }}
                          animate={{ opacity: 1, x: 0, scale: 1 }}
                          exit={{
                            opacity: 0,
                            width: 0,
                            marginRight: 0,
                            scale: reduceMotion ? 1 : 0.96,
                          }}
                          transition={contentTransition}
                          className={`flex shrink-0 items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] transition ${
                            isActive
                              ? "bg-background text-foreground border-emerald-500/45 font-semibold"
                              : "text-muted-foreground hover:text-foreground border-transparent bg-transparent"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => void handleOpenFile(tabName)}
                            className="flex items-center gap-1.5"
                          >
                            {renderFileIcon(tabExt)}
                            <span className="max-w-[110px] truncate">{tabLabel}</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleCloseTab(tabName)}
                            title={`Close ${tabLabel}`}
                            className="text-muted-foreground hover:text-foreground rounded p-0.5"
                          >
                            <X size={10} />
                          </button>
                        </motion.div>
                      );
                    })}
                  </AnimatePresence>
                </motion.div>
              ) : null}
            </AnimatePresence>

            <AnimatePresence initial={false} mode="wait">
              {selectedFile ? (
                <motion.div
                  key={selectedFile.filename}
                  initial={{ opacity: 0, y: reduceMotion ? 0 : 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: reduceMotion ? 0 : -4 }}
                  transition={contentTransition}
                  className="flex min-h-0 flex-1 flex-col p-3"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-foreground truncate text-xs font-bold">
                        {selectedFile.filename}
                      </p>
                      <p className="text-muted-foreground text-[10px]">
                        {selectedFile.extension.toUpperCase() || "FILE"} · {selectedFile.size_bytes}{" "}
                        B
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      {previewKind === "image" || previewKind === "pdf" ? (
                        <button
                          type="button"
                          onClick={() => void handleRunOcr()}
                          disabled={loadingOcr}
                          title="Extract Text / OCR"
                          className="border-glass-border bg-background/80 text-foreground inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] font-semibold hover:border-emerald-500/45"
                        >
                          <ScanText size={11} />
                          {loadingOcr ? "OCR…" : "OCR"}
                        </button>
                      ) : (
                        <div className="border-glass-border bg-background/80 flex items-center rounded-lg border p-0.5 text-[10px]">
                          <button
                            type="button"
                            onClick={() => {
                              setViewMode("preview");
                              viewModeByFileRef.current.set(selectedFile.filename, "preview");
                            }}
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-medium ${
                              viewMode === "preview"
                                ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-200"
                                : "text-muted-foreground hover:text-foreground"
                            }`}
                          >
                            <Eye size={10} />
                            Preview
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setViewMode("raw");
                              viewModeByFileRef.current.set(selectedFile.filename, "raw");
                            }}
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-medium ${
                              viewMode === "raw"
                                ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-200"
                                : "text-muted-foreground hover:text-foreground"
                            }`}
                          >
                            <Code2 size={10} />
                            {previewKind === "office" ? "Text" : "Edit"}
                          </button>
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={handleDownloadSelected}
                        title="Download"
                        className="border-glass-border bg-background/80 text-muted-foreground hover:text-foreground rounded-lg border p-1.5"
                      >
                        <Download size={12} />
                      </button>
                      {previewKind !== "image" &&
                      previewKind !== "pdf" &&
                      previewKind !== "office" ? (
                        <button
                          type="button"
                          onClick={() => void handleSaveSelected()}
                          disabled={savingFile}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                        >
                          {savedNotice ? <Check size={12} /> : <Save size={12} />}
                          {savedNotice ? "Saved" : "Save"}
                        </button>
                      ) : null}
                    </div>
                  </div>

                  {previewKind === "image" ? (
                    <div className="flex min-h-0 flex-1 flex-col gap-2">
                      <div className="border-glass-border bg-background/60 flex min-h-0 flex-1 items-center justify-center overflow-auto rounded-xl border p-3">
                        {binaryPreviewUrl ? (
                          <img
                            src={binaryPreviewUrl}
                            alt={selectedFile.filename}
                            className="max-h-full max-w-full rounded-lg object-contain"
                          />
                        ) : (
                          <span className="text-muted-foreground text-xs">Loading image…</span>
                        )}
                      </div>
                      {extractedText !== null ? (
                        <div className="custom-scrollbar border-glass-border bg-surface-1/70 max-h-36 overflow-y-auto rounded-xl border p-2.5 text-[11px] whitespace-pre-wrap">
                          {extractedText}
                        </div>
                      ) : null}
                    </div>
                  ) : previewKind === "pdf" ? (
                    <div className="flex min-h-0 flex-1 flex-col gap-2">
                      <div className="flex min-h-0 flex-1">
                        {binaryPreviewUrl ? (
                          <iframe
                            src={binaryPreviewUrl}
                            title={selectedFile.filename}
                            className="border-glass-border h-full w-full rounded-xl border bg-white"
                          />
                        ) : (
                          <span className="text-muted-foreground text-xs">Loading PDF…</span>
                        )}
                      </div>
                      {extractedText !== null ? (
                        <div className="custom-scrollbar border-glass-border bg-surface-1/70 max-h-36 overflow-y-auto rounded-xl border p-2.5 text-xs">
                          <AevoraMarkdown content={extractedText} />
                        </div>
                      ) : null}
                    </div>
                  ) : previewKind === "office" ? (
                    viewMode === "preview" && binaryPreviewUrl ? (
                      <iframe
                        src={binaryPreviewUrl}
                        title={selectedFile.filename}
                        className="border-glass-border h-full w-full flex-1 rounded-xl border bg-white"
                      />
                    ) : (
                      <div className="custom-scrollbar border-glass-border bg-background/60 min-h-0 flex-1 overflow-y-auto rounded-xl border p-3 text-xs">
                        <AevoraMarkdown
                          content={extractedText || draftContent || "No preview text extracted."}
                        />
                      </div>
                    )
                  ) : viewMode === "preview" && previewKind === "html" ? (
                    <iframe
                      srcDoc={draftContent}
                      sandbox=""
                      title={selectedFile.filename}
                      className="border-glass-border h-full w-full flex-1 rounded-xl border bg-white"
                    />
                  ) : viewMode === "preview" && previewKind === "markdown" ? (
                    <div className="custom-scrollbar border-glass-border bg-background/60 min-h-0 flex-1 overflow-y-auto rounded-xl border p-3 text-xs">
                      <AevoraMarkdown content={draftContent} />
                    </div>
                  ) : viewMode === "preview" &&
                    previewKind === "csv" &&
                    csvRows &&
                    csvRows.length > 0 ? (
                    <div className="custom-scrollbar border-glass-border min-h-0 flex-1 overflow-auto rounded-xl border">
                      <table className="w-full border-collapse text-left text-[11px]">
                        <thead className="bg-surface-1 sticky top-0">
                          <tr>
                            {csvRows[0].map((header, idx) => (
                              <th
                                key={idx}
                                className="border-border/70 text-foreground border-b px-2.5 py-1.5 font-semibold"
                              >
                                {header}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {csvRows.slice(1).map((row, rIdx) => (
                            <tr key={rIdx} className="hover:bg-surface-1/50">
                              {row.map((cell, cIdx) => (
                                <td
                                  key={cIdx}
                                  className="border-border/40 text-muted-foreground border-b px-2.5 py-1.5"
                                >
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : viewMode === "preview" && previewKind === "code" ? (
                    <div className="custom-scrollbar border-glass-border bg-background/80 min-h-0 flex-1 overflow-auto rounded-xl border p-2.5 font-mono text-[11px] leading-relaxed">
                      {codeLines.map((line, index) => (
                        <div key={index} className="flex gap-3">
                          <span className="text-muted-foreground/50 w-7 shrink-0 text-right select-none">
                            {index + 1}
                          </span>
                          <span className="text-foreground whitespace-pre">{line || " "}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <textarea
                      value={draftContent}
                      onChange={(e) => {
                        const content = e.target.value;
                        setDraftContent(content);
                        if (selectedFile) {
                          draftContentByFileRef.current.set(selectedFile.filename, content);
                        }
                      }}
                      className="border-glass-border bg-background/70 text-foreground custom-scrollbar flex-1 resize-none rounded-xl border p-2.5 font-mono text-[11px] leading-relaxed outline-none focus:border-emerald-500/50"
                    />
                  )}
                </motion.div>
              ) : (
                <motion.div
                  key="no-file-selected"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={contentTransition}
                  className="text-muted-foreground flex flex-1 items-center justify-center p-6 text-center text-xs"
                >
                  Select or upload any file above (code, images + OCR, PDF, Word/Excel/LibreOffice,
                  HTML, Markdown, CSV, TXT) to preview in tabs.
                </motion.div>
              )}
            </AnimatePresence>
          </motion.div>
        ) : null}

        {/* Tab 2: Orb States & Audio Bands */}
        {activeTab === "info" ? (
          <motion.div
            key="aevora-info-tab"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
            transition={contentTransition}
            className="custom-scrollbar flex-1 space-y-4 overflow-y-auto p-4"
          >
            {(() => {
              const currentOrbState = previewOrbState ?? ctx?.orbState ?? "idle";
              const activeStateMeta =
                VOICE_ORB_STATE_LEGEND.find((item) => item.state === currentOrbState) ??
                VOICE_ORB_STATE_LEGEND[0];
              return (
                <div
                  data-testid="aevora-orb-state-preview"
                  className="border-glass-border bg-background/50 overflow-hidden rounded-2xl border"
                >
                  <div className="border-border/60 flex items-center justify-between border-b px-3 py-2">
                    <div className="flex items-center gap-2">
                      <span className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
                        Orb Preview
                      </span>
                      {previewOrbState !== null ? (
                        <button
                          type="button"
                          onClick={() => setPreviewOrbState(null)}
                          className="border-glass-border text-muted-foreground hover:text-foreground rounded border px-1.5 py-0.5 text-[10px]"
                        >
                          Live
                        </button>
                      ) : null}
                    </div>
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-cyan-700 dark:text-cyan-200">
                      <span
                        className={`h-2 w-2 rounded-full ${activeStateMeta?.dotClass ?? "bg-slate-400"}`}
                      />
                      {activeStateMeta?.label ?? currentOrbState}
                    </span>
                  </div>
                  <div className="relative flex items-center justify-center bg-[radial-gradient(circle_at_50%_45%,rgba(16,185,129,0.16),rgba(6,18,14,0.08)_72%)] px-3 py-2 dark:bg-[radial-gradient(circle_at_50%_45%,rgba(16,185,129,0.18),rgba(6,10,16,0.72)_76%)]">
                    <VoiceOrbView
                      state={currentOrbState}
                      input={
                        previewOrbState === "listening" || previewOrbState === "duplex"
                          ? [
                              0.35 + 0.35 * Math.abs(Math.sin(previewAudioPhase)),
                              0.25 + 0.3 * Math.abs(Math.cos(previewAudioPhase * 1.3)),
                              0.2 + 0.25 * Math.abs(Math.sin(previewAudioPhase * 1.9)),
                            ]
                          : inputBands
                      }
                      output={
                        previewOrbState === "speaking" || previewOrbState === "duplex"
                          ? [
                              0.4 + 0.4 * Math.abs(Math.sin(previewAudioPhase * 1.15)),
                              0.35 + 0.35 * Math.abs(Math.cos(previewAudioPhase * 1.6)),
                              0.25 + 0.3 * Math.abs(Math.sin(previewAudioPhase * 2.2)),
                            ]
                          : outputBands
                      }
                      theme={resolveOrbThemeBands(settings)}
                      intensity={settings.intensity}
                      particles={settings.particles}
                      adaptiveQuality={settings.adaptiveQuality}
                      reducedMotion={settings.reducedMotion}
                      height={160}
                    />
                  </div>
                  {activeStateMeta?.description ? (
                    <p className="border-border/60 text-muted-foreground border-t px-3 py-2 text-[11px]">
                      {activeStateMeta.description}
                    </p>
                  ) : null}
                </div>
              );
            })()}

            <div>
              <p className="text-muted-foreground mb-2 font-mono text-[10px] font-bold tracking-wider uppercase">
                Supported Orb States (click to preview)
              </p>
              <div className="grid grid-cols-2 gap-1.5">
                {VOICE_ORB_STATE_LEGEND.map((item) => {
                  const active = (previewOrbState ?? ctx?.orbState ?? "idle") === item.state;
                  return (
                    <button
                      key={item.state}
                      type="button"
                      onClick={() => setPreviewOrbState(item.state)}
                      title={item.description}
                      className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left text-[11px] font-medium transition ${
                        active
                          ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-700 dark:text-cyan-200"
                          : "border-glass-border bg-background/60 text-foreground/80 hover:border-cyan-500/35"
                      }`}
                    >
                      <span className={`h-2 w-2 shrink-0 rounded-full ${item.dotClass}`} />
                      <span className="truncate">{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="border-border/70 space-y-2 border-t pt-3">
              <p className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
                Live Audio Frequency Bands
              </p>
              {[
                { label: "Bass", value: Math.max(inputBands[0], outputBands[0]) },
                { label: "Midrange", value: Math.max(inputBands[1], outputBands[1]) },
                { label: "Treble", value: Math.max(inputBands[2], outputBands[2]) },
              ].map((band) => (
                <div key={band.label} className="space-y-1">
                  <div className="flex justify-between text-[11px] font-semibold">
                    <span className="text-foreground">{band.label}</span>
                    <span className="text-muted-foreground font-mono tabular-nums">
                      {Math.round(band.value * 100)}%
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full border border-emerald-950/10 bg-emerald-950/10 dark:border-white/5 dark:bg-white/10">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-cyan-400 transition-all duration-75"
                      style={{ width: `${Math.round(band.value * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="border-border/70 text-muted-foreground space-y-1 border-t pt-3 text-[11px]">
              <p>
                <strong className="text-foreground">Model:</strong>{" "}
                {ctx?.selectedModel || "Provider default"}
              </p>
              <p>
                <strong className="text-foreground">Voice Persona:</strong>{" "}
                {ctx?.selectedVoice || settings.voiceName}
              </p>
              <p>
                <strong className="text-foreground">Duplex Mode:</strong>{" "}
                {ctx?.micEnabled ? "Active" : "Standby"}
              </p>
            </div>

            {/* Live Orb Appearance Controls (applied immediately in Orb Preview above) */}
            <div className="border-border/70 space-y-3 border-t pt-3">
              <div className="flex items-center justify-between">
                <p className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
                  Orb Appearance
                </p>
                <button
                  type="button"
                  onClick={() =>
                    updateSettings({
                      themeId: DEFAULT_VOICE_ORB_SETTINGS.themeId,
                      customColor: DEFAULT_VOICE_ORB_SETTINGS.customColor,
                      intensity: DEFAULT_VOICE_ORB_SETTINGS.intensity,
                      particles: DEFAULT_VOICE_ORB_SETTINGS.particles,
                      adaptiveQuality: DEFAULT_VOICE_ORB_SETTINGS.adaptiveQuality,
                      reducedMotion: DEFAULT_VOICE_ORB_SETTINGS.reducedMotion,
                    })
                  }
                  className="border-glass-border bg-background/70 text-muted-foreground hover:text-foreground inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[10px] font-semibold"
                >
                  <RotateCcw size={10} />
                  Reset Orb
                </button>
              </div>

              {/* Orb Theme */}
              <div className="space-y-1.5">
                <span className="text-foreground text-xs font-semibold">Orb Theme</span>
                <div className="flex flex-wrap gap-1.5">
                  {(Object.keys(VOICE_ORB_THEMES) as Array<Exclude<VoiceOrbThemeId, "custom">>).map(
                    (id) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => updateSettings({ themeId: id })}
                        className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold ${
                          settings.themeId === id
                            ? "border-emerald-500/55 bg-emerald-500/15 text-emerald-700 dark:text-emerald-200"
                            : "border-glass-border bg-background/60 text-muted-foreground"
                        }`}
                      >
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{ backgroundColor: VOICE_ORB_THEMES[id].hex }}
                        />
                        {VOICE_ORB_THEMES[id].label}
                      </button>
                    ),
                  )}
                </div>
              </div>

              {/* Intensity */}
              <div className="space-y-1">
                <div className="flex justify-between text-xs font-semibold">
                  <span className="text-foreground">Intensity</span>
                  <span className="text-muted-foreground font-mono">
                    {settings.intensity.toFixed(1)}×
                  </span>
                </div>
                <AevoraRangeSlider
                  ariaLabel="Intensity"
                  min={0.2}
                  max={2.0}
                  step={0.1}
                  value={settings.intensity}
                  onChange={(next) => updateSettings({ intensity: next })}
                />
              </div>

              {/* Particles */}
              <div className="space-y-1">
                <div className="flex justify-between text-xs font-semibold">
                  <span className="text-foreground">Particles</span>
                  <span className="text-muted-foreground font-mono">
                    {settings.particles.toLocaleString()}
                  </span>
                </div>
                <AevoraRangeSlider
                  ariaLabel="Particles"
                  min={2000}
                  max={20000}
                  step={1000}
                  value={settings.particles}
                  onChange={(next) => updateSettings({ particles: next })}
                />
              </div>

              {/* Orb Motion & Quality */}
              <div className="space-y-2 pt-1">
                {[
                  { key: "adaptiveQuality" as const, label: "Adaptive quality" },
                  { key: "reducedMotion" as const, label: "Reduced motion" },
                ].map((item) => (
                  <div
                    key={item.key}
                    className="border-glass-border bg-surface-1/75 dark:bg-white/[0.025] flex items-center justify-between rounded-xl border px-3 py-2 text-xs font-semibold"
                  >
                    <span className="text-foreground">{item.label}</span>
                    <AevoraSwitch
                      ariaLabel={item.label}
                      checked={settings[item.key]}
                      onChange={(next) => updateSettings({ [item.key]: next })}
                    />
                  </div>
                ))}
              </div>
            </div>
          </motion.div>
        ) : null}

        {activeTab === "diagnostics" ? (
          <motion.div
            key="aevora-diagnostics-tab"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
            transition={contentTransition}
            className="flex min-h-0 flex-1 flex-col overflow-hidden"
          >
            <DiagnosticsPanel />
          </motion.div>
        ) : null}

        {/* Tab 3: All Aevora Settings (never removed!) */}
        {activeTab === "settings" ? (
          <motion.div
            key="aevora-settings-tab"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
            transition={contentTransition}
            className="custom-scrollbar flex-1 space-y-4 overflow-y-auto p-4"
          >
            <div className="flex items-center justify-between">
              <p className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
                Aevora Runtime Settings
              </p>
              <button
                type="button"
                onClick={() => saveVoiceOrbSettings(DEFAULT_VOICE_ORB_SETTINGS)}
                className="border-glass-border bg-background/70 text-muted-foreground hover:text-foreground inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] font-semibold"
              >
                <RotateCcw size={11} />
                Reset
              </button>
            </div>

            <PipelinePicker variant="stacked" />

            {/* Unified Global Settings (shared across Native Live & Pipeline) */}
            <div className="border-border/70 border-t pt-3">
              <p className="text-muted-foreground mb-3 font-mono text-[10px] font-bold tracking-wider uppercase">
                Global Aevora Settings
              </p>
              {/* Voice Persona */}
              {(() => {
                const isPipelineMode = ctx?.voiceMode === "pipeline";
                const activeVoiceOptions = isPipelineMode
                  ? (ctx?.pipelineVoiceOptions ?? [])
                  : (ctx?.voiceOptions ?? []);
                const isLoadingVoices = isPipelineMode
                  ? Boolean(ctx?.loadingPipelineVoiceOptions)
                  : Boolean(ctx?.loadingVoiceOptions);
                const activeVoiceValue = isPipelineMode
                  ? ctx?.pipelineConfig?.ttsVoice || activeVoiceOptions[0]?.id || ""
                  : (ctx?.selectedVoice ?? "");
                return (
                  <div className="space-y-1.5">
                    <label className="text-foreground text-xs font-semibold">Voice Persona</label>
                    <VoicePersonaDropdown
                      options={activeVoiceOptions}
                      value={activeVoiceValue}
                      disabled={!activeVoiceOptions.length || isLoadingVoices}
                      loading={isLoadingVoices}
                      fullWidth
                      onSelect={(voiceId) => {
                        if (isPipelineMode) {
                          ctx?.updatePipelineConfig?.({ ttsVoice: voiceId });
                        } else {
                          ctx?.setVoicePersona(voiceId);
                        }
                      }}
                    />
                    {!isPipelineMode && ctx?.voiceOptionsError ? (
                      <p className="text-destructive text-[11px]">{ctx.voiceOptionsError}</p>
                    ) : null}

                    {/* Assistant Identity: Voice Persona default or Custom Name + Apply */}
                    {(() => {
                      const activeOpt =
                        activeVoiceOptions.find((v) => v.id === activeVoiceValue) ??
                        activeVoiceOptions[0];
                      const effectiveName = resolveEffectiveAssistantName({
                        useCustomAssistantName: settings.useCustomAssistantName,
                        customAssistantName: settings.customAssistantName,
                        voiceName: activeVoiceValue,
                        voiceLabel: activeOpt?.label,
                      });
                      return (
                        <div className="border-glass-border bg-surface-1/75 dark:bg-white/[0.025] mt-2 space-y-2 rounded-xl border px-3 py-2.5 text-xs">
                          <div className="flex items-center justify-between font-semibold">
                            <span className="text-foreground">Use custom assistant name</span>
                            <AevoraSwitch
                              ariaLabel="Use custom assistant name"
                              checked={Boolean(settings.useCustomAssistantName)}
                              onChange={(next) => updateSettings({ useCustomAssistantName: next })}
                            />
                          </div>
                          {settings.useCustomAssistantName ? (
                            <div className="flex items-center gap-1.5">
                              <input
                                type="text"
                                aria-label="Custom assistant name"
                                maxLength={48}
                                value={customNameDraft}
                                onChange={(e) => {
                                  setCustomNameDraft(e.target.value);
                                  setNameAppliedToast(false);
                                }}
                                placeholder="e.g. Alex, Jarvis, Maya"
                                className="border-glass-border bg-surface-2 text-foreground min-w-0 flex-1 rounded-lg border px-2.5 py-1 text-xs"
                              />
                              <button
                                type="button"
                                onClick={() => {
                                  updateSettings({
                                    useCustomAssistantName: true,
                                    customAssistantName: customNameDraft.trim(),
                                  });
                                  setNameAppliedToast(true);
                                  window.setTimeout(() => setNameAppliedToast(false), 1800);
                                }}
                                className="rounded-lg bg-emerald-500/20 px-2.5 py-1 text-[11px] font-semibold text-emerald-400 transition hover:bg-emerald-500/30"
                              >
                                {nameAppliedToast ? "Applied" : "Apply"}
                              </button>
                            </div>
                          ) : null}
                          <p className="text-muted-foreground text-[11px]">
                            Active identity:{" "}
                            <span className="text-foreground font-semibold">{effectiveName}</span>
                          </p>
                        </div>
                      );
                    })()}
                  </div>
                );
              })()}
            </div>

            {/* Runtime Interrupt & Turn Timing Controls */}
            <div className="space-y-2.5 pt-1">
              <div className="border-glass-border bg-surface-1/75 dark:bg-white/[0.025] flex items-center justify-between gap-2 rounded-xl border px-3 py-2.5 text-xs font-semibold">
                <span className="text-foreground">Interrupt playback on voice (echo cancellation)</span>
                <AevoraSwitch
                  ariaLabel="Interrupt playback on voice (echo cancellation)"
                  checked={settings.interruptOnVoice}
                  onChange={(next) => updateSettings({ interruptOnVoice: next })}
                />
              </div>
              <p className="text-muted-foreground px-1 text-[11px] leading-relaxed">
                Off by default to prevent Aevora hearing its own speakers. Turn it on for
                talk-over; Aevora only streams mic audio during playback when the browser confirms
                echo cancellation is active. Headphones give the most reliable interruption.
              </p>

              <div className="border-glass-border bg-surface-1/75 dark:bg-white/[0.025] space-y-2 rounded-xl border px-3 py-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-foreground font-semibold">Turn pause tolerance</span>
                  <span className="text-muted-foreground font-mono text-[11px] tabular-nums">
                    {settings.turnPauseMs ?? 650}ms (
                    {Math.max(0.35, Math.min(2.8, (settings.turnPauseMs ?? 650) / 650)).toFixed(2)}x)
                  </span>
                </div>
                <AevoraRangeSlider
                  ariaLabel="Turn pause tolerance"
                  min={250}
                  max={1800}
                  step={50}
                  value={settings.turnPauseMs ?? 650}
                  onChange={(next) => updateSettings({ turnPauseMs: next })}
                />
                <div className="text-muted-foreground flex justify-between font-mono text-[10px]">
                  <span>250ms</span>
                  <span>Default 650ms</span>
                  <span>1800ms</span>
                </div>
              </div>

              <div className="border-glass-border bg-surface-1/75 dark:bg-white/[0.025] space-y-1.5 rounded-xl border px-3 py-2.5 text-xs">
                <span className="text-foreground block font-semibold">Interruption sensitivity</span>
                <RoundedSelect
                  label="Interruption sensitivity"
                  value={settings.bargeInSensitivity ?? "balanced"}
                  onChange={(value) =>
                    updateSettings({
                      bargeInSensitivity: value as "high" | "balanced" | "low",
                    })
                  }
                  matchTriggerWidth
                  showSelectionCheck
                  triggerClassName="w-full rounded-xl border-glass-border bg-surface-2 text-foreground px-2.5 py-2 text-[11px]"
                  menuClassName="rounded-2xl border-glass-border bg-surface-1"
                  optionClassName="rounded-xl py-2.5 text-[11px]"
                  options={[
                    { value: "low", label: "Low (2 frames · 1100 RMS · 0.62 VAD)" },
                    { value: "balanced", label: "Balanced (1 frame · 750 RMS · 0.50 VAD)" },
                    { value: "high", label: "High (1 frame · 600 RMS · 0.45 VAD)" },
                  ]}
                />
              </div>
            </div>
          </motion.div>
        ) : null}
        {activeTab === "browser" ? (
          <SandboxBrowserPanel
            key="aevora-browser-tab"
            visible
            product="aevora"
            embedded
            conversationId={ctx?.activeSessionId ?? null}
            onClose={() => handleCloseSurfaceTab("browser")}
          />
        ) : null}
        {activeTab === "browser-sites" ? (
          <BrowserSitesPanel />
        ) : null}
      </AnimatePresence>
    </aside>
  );
}

function BrowserSitesPanel() {
  const reduceMotion = useReducedMotion();
  const contentTransition = reduceMotion
    ? { duration: 0 }
    : { duration: 0.18, ease: [0.22, 1, 0.36, 1] as const };
  const [sites, setSites] = useState<{ site: string; created_at?: string | null }[]>([]);
  const [loading, setLoading] = useState(true);
  const [revoking, setRevoking] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void listBrowserSites()
      .then((items) => {
        if (!active) return;
        setSites(items.map((item) => ({ site: item.site, created_at: item.created_at })));
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setError(
          caught instanceof Error
            ? `Unable to load approved browser sites: ${caught.message}`
            : "Unable to load approved browser sites.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleRevoke = async (site: string) => {
    setRevoking(site);
    setNotice(null);
    try {
      await revokeBrowserSite(site);
      setSites((prev) => prev.filter((item) => item.site !== site));
      setNotice(`${site} revoked — active sessions on that site were closed.`);
    } catch (caught) {
      setError(
        caught instanceof Error
          ? `Unable to revoke ${site}: ${caught.message}`
          : `Unable to revoke ${site}.`,
      );
    } finally {
      setRevoking(null);
    }
  };

  return (
    <motion.div
      key="aevora-browser-sites-tab"
      initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
      transition={contentTransition}
      className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4"
    >
      <div className="flex items-center justify-between mb-2">
        <div>
          <p className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
            Approved isolated-browser sites
          </p>
          <p className="text-foreground text-sm font-semibold">
            Approved sites ({sites.length})
          </p>
        </div>
      </div>
      {error ? (
        <p className="rounded-lg border border-rose-400/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200 mb-3">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="rounded-lg border border-emerald-400/25 bg-emerald-400/10 px-3 py-2 text-xs text-emerald-200 mb-3">
          {notice}
        </p>
      ) : null}
      {sites.length === 0 ? (
        <p className="text-muted-foreground text-xs">
          No approved isolated-browser sites yet. Approve a site when Aevora asks to open it in the
          isolated browser.
        </p>
      ) : (
        <ul className="divide-y divide-border/70">
          {sites.map((item) => {
            const created = item.created_at ? new Date(item.created_at).toLocaleDateString() : "";
            return (
              <li key={item.site} className="px-4 py-2.5">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-foreground text-xs font-mono truncate" title={item.site}>
                      {item.site}
                    </p>
                    {created ? (
                      <p className="text-muted-foreground text-[10px]">Approved {created}</p>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    disabled={revoking === item.site || loading}
                    onClick={() => void handleRevoke(item.site)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-xs font-semibold text-white/65 transition hover:bg-white/10 disabled:cursor-wait disabled:opacity-50"
                  >
                    {revoking === item.site ? (
                      <span className="flex items-center gap-1 text-[10px]">Revoking…</span>
                    ) : (
                      <X size={12} />
                    )}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-4 text-[10px] text-muted-foreground">
        Revoking a site closes any active isolated-browser sessions on that site. Sites remain
        available for future per-site approval requests.
      </p>
    </motion.div>
  );
}
