"use client";

import type { FC } from "react";
import {
  Archive,
  File,
  FileCode2,
  FileImage,
  FileText,
  Loader2,
  Music,
  Video,
  X,
} from "lucide-react";

import { cn } from "@/lib/utils";

export interface UploadedFile {
  id: string;
  url: string;
  name: string;
  type: string;
  description?: string;
  isUploading?: boolean;
}

export interface FilePreviewProps {
  files: UploadedFile[];
  onRemove?: (id: string) => void;
  className?: string;
}

const getFileExtension = (fileName: string): string => {
  const parts = fileName.split(".");
  return parts.length > 1 ? parts[parts.length - 1] : "";
};

const getFileIcon = (fileType: string, fileName: string) => {
  const extension = getFileExtension(fileName).toLowerCase();

  if (fileType.startsWith("image/")) {
    return <FileImage className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />;
  }

  if (fileType === "application/pdf" || extension === "pdf") {
    return <FileText className="h-5 w-5 text-rose-600 dark:text-rose-400" />;
  }

  if (
    ["doc", "docx", "odt", "rtf"].includes(extension) ||
    fileType.includes("wordprocessing") ||
    fileType.includes("msword")
  ) {
    return <FileText className="h-5 w-5 text-sky-600 dark:text-sky-400" />;
  }

  if (
    ["xls", "xlsx", "csv", "ods"].includes(extension) ||
    fileType.includes("spreadsheet") ||
    fileType.includes("excel")
  ) {
    return <FileText className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />;
  }

  if (["txt", "md"].includes(extension) || fileType === "text/plain") {
    return <FileText className="h-5 w-5 text-slate-500 dark:text-zinc-400" />;
  }

  if (
    [
      "js",
      "ts",
      "jsx",
      "tsx",
      "py",
      "java",
      "c",
      "cpp",
      "html",
      "css",
    ].includes(extension) ||
    fileType.includes("javascript") ||
    fileType.includes("typescript")
  ) {
    return <FileCode2 className="h-5 w-5 text-amber-500 dark:text-amber-400" />;
  }

  if (["json", "xml", "yaml", "yml"].includes(extension)) {
    return <FileCode2 className="h-5 w-5 text-slate-500 dark:text-zinc-400" />;
  }

  if (
    fileType.startsWith("video/") ||
    ["mp4", "avi", "mov", "mkv"].includes(extension)
  ) {
    return <Video className="h-5 w-5 text-purple-600 dark:text-purple-400" />;
  }

  if (
    fileType.startsWith("audio/") ||
    ["mp3", "wav", "ogg"].includes(extension)
  ) {
    return <Music className="h-5 w-5 text-pink-600 dark:text-pink-400" />;
  }

  if (
    ["zip", "rar", "tar", "gz", "7z"].includes(extension) ||
    fileType.includes("archive") ||
    fileType.includes("compressed")
  ) {
    return <Archive className="h-5 w-5 text-amber-600 dark:text-amber-400" />;
  }

  return <File className="h-5 w-5 text-slate-500 dark:text-zinc-400" />;
};

export const getFormattedFileType = (
  fileType: string,
  fileName: string,
): string => {
  const ext = getFileExtension(fileName).toUpperCase();

  if (fileType.includes("msword") || fileType.includes("wordprocessing")) {
    return "DOC";
  }

  if (fileType.includes("spreadsheet") || fileType.includes("excel")) {
    return "SPREADSHEET";
  }

  const typePart = fileType.split("/")[1];

  if (!typePart || typePart === "octet-stream") {
    return ext || "FILE";
  }

  const cleanType = typePart
    .replace("vnd.openxmlformats-officedocument.", "")
    .replace("vnd.ms-", "")
    .replace("x-", "")
    .replace("document.", "")
    .replace("presentation.", "")
    .replace("application.", "")
    .split(".")[0];

  return cleanType.toUpperCase().substring(0, 8) || ext || "FILE";
};

export const FilePreview: FC<FilePreviewProps> = ({
  files,
  onRemove,
  className,
}) => {
  if (files.length === 0) return null;

  return (
    <div className={cn("flex w-full flex-col gap-2 rounded-xl p-1", className)}>
      <div className="flex w-full flex-wrap gap-2.5">
        {files.map((file) => {
          const isImage = file.type.startsWith("image/");
          return (
            <div
              key={file.id}
              className={cn(
                "group/file relative flex items-center rounded-xl border border-slate-900/10 bg-slate-100/90 transition-colors hover:bg-slate-200/90 dark:border-white/10 dark:bg-zinc-800/90 dark:hover:bg-zinc-700/90",
                isImage
                  ? "h-14 w-14 justify-center"
                  : "min-w-[180px] max-w-[230px] p-2 pr-7",
              )}
            >
              {file.isUploading && (
                <div
                  className="absolute inset-0 z-10 flex items-center justify-center rounded-xl bg-black/35"
                  aria-label={`Uploading ${file.name}`}
                >
                  <Loader2 className="h-5 w-5 animate-spin text-white" />
                </div>
              )}

              {onRemove && (
                <button
                  type="button"
                  onClick={() => onRemove(file.id)}
                  className={cn(
                    "absolute -top-1.5 -right-1.5 z-20 flex h-5 w-5 cursor-pointer items-center justify-center rounded-full shadow-sm transition-all duration-150",
                    "opacity-0 scale-75 group-hover/file:opacity-100 group-hover/file:scale-100 focus:opacity-100 focus:scale-100",
                    "bg-slate-500 text-white hover:bg-slate-600 dark:bg-zinc-500 dark:hover:bg-zinc-400",
                  )}
                  aria-label={`Remove ${file.name}`}
                >
                  <X className="h-3 w-3" />
                </button>
              )}

              {isImage ? (
                <div className="h-12 w-12 overflow-hidden rounded-lg">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={file.url}
                    alt={file.name}
                    className="h-full w-full object-cover"
                  />
                </div>
              ) : (
                <>
                  <div className="mr-2.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white/80 dark:bg-zinc-700/80">
                    {getFileIcon(file.type, file.name)}
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col">
                    <p
                      className="truncate text-xs font-semibold text-slate-900 dark:text-zinc-100"
                      title={file.name}
                    >
                      {file.name.length > 18
                        ? `${file.name.substring(0, 15)}...`
                        : file.name}
                    </p>
                    <span className="text-[10px] font-medium tracking-wide text-slate-600 dark:text-zinc-400">
                      {getFormattedFileType(file.type, file.name)}
                    </span>
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
