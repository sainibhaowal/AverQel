import {
  Activity,
  FolderOpen,
  Globe2,
  Info,
  LayoutGrid,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";

export type AevoraRightTab =
  | "start"
  | "files"
  | "browser"
  | "info"
  | "diagnostics"
  | "settings"
  | "sources"
  | "browser-sites";


export const AEVORA_TAB_META: Record<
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

export const AEVORA_SHORT_TAB_LABELS: Record<AevoraRightTab, string> = {
  start: "Start",
  files: "Files",
  browser: "Browser",
  sources: "Sources",
  info: "States",
  diagnostics: "Logs",
  settings: "Settings",
  "browser-sites": "Browser sites",
};


export type PreviewKind = "image" | "pdf" | "office" | "html" | "markdown" | "csv" | "code" | "text";

export const IMAGE_EXTS = new Set([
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
export const OFFICE_EXTS = new Set([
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
export const MARKDOWN_EXTS = new Set(["md", "mdx", "markdown"]);
export const CODE_EXTS = new Set([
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

export function resolvePreviewKind(extension: string): PreviewKind {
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


export function parseCsvRows(text: string): string[][] {
  return text
    .split(/\r?\n/)
    .filter((line) => line.trim().length > 0)
    .slice(0, 100)
    .map((line) => line.split(",").map((cell) => cell.trim().replace(/^"|"$/g, "")));
}
