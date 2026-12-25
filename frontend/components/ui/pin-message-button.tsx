"use client";

import { useState } from "react";
import { Bookmark, Check } from "lucide-react";
import { workspaceApi } from "@/lib/api/workspace-api";

interface PinMessageButtonProps {
  surface: "deepspace" | "query" | "aevora";
  conversationId?: string | null;
  messageId?: string | null;
  title?: string;
  excerpt: string;
  className?: string;
  compact?: boolean;
}

function deriveTitle(rawTitle: string | undefined, excerpt: string): string {
  if (rawTitle && rawTitle.trim()) return rawTitle.trim().slice(0, 220);
  const firstLine = excerpt
    .split("\n")
    .map((line) => line.replace(/^[#>*`\-\s]+/, "").trim())
    .find(Boolean);
  return (firstLine || "Pinned message").slice(0, 220);
}

export function PinMessageButton({
  surface,
  conversationId,
  messageId,
  title,
  excerpt,
  className = "",
  compact = false,
}: PinMessageButtonProps) {
  const [status, setStatus] = useState<"idle" | "saving" | "pinned" | "error">("idle");

  async function handlePin() {
    const trimmed = excerpt.trim();
    if (!trimmed || status === "saving") return;
    setStatus("saving");
    try {
      await workspaceApi.createPin({
        source_surface: surface,
        conversation_id: conversationId ?? undefined,
        message_id: messageId ?? undefined,
        title: deriveTitle(title, trimmed),
        excerpt: trimmed.slice(0, 12000),
      });
      setStatus("pinned");
    } catch {
      setStatus("error");
      window.setTimeout(() => setStatus("idle"), 2000);
    }
  }

  return (
    <button
      type="button"
      onClick={() => void handlePin()}
      disabled={status === "saving" || !excerpt.trim()}
      aria-label={status === "pinned" ? "Pinned to Workspace Pins" : "Pin to Workspace Pins"}
      title={
        status === "pinned"
          ? "Pinned! View in Workspace → Pinned Items"
          : status === "error"
            ? "Could not pin message"
            : "Pin to Workspace Pins"
      }
      className={
        className ||
        "inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground transition hover:bg-muted/70 hover:text-foreground disabled:opacity-50"
      }
    >
      {status === "pinned" ? (
        <Check size={12} className="text-emerald-400" />
      ) : (
        <Bookmark size={12} className={status === "error" ? "text-rose-400" : ""} />
      )}
      {!compact && <span>{status === "pinned" ? "Pinned" : "Pin"}</span>}
    </button>
  );
}
