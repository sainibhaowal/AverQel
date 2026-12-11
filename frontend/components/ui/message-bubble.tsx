"use client";

import "./message-bubble.css";

import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export interface MessageBubbleProps {
  message: string;
  variant?: "sent" | "received";
  grouped?: "first" | "middle" | "last" | "none";
  className?: string;
  children?: ReactNode;
}

export function MessageBubble({
  message,
  variant = "received",
  grouped = "none",
  className,
  children,
}: MessageBubbleProps) {
  const groupedClasses =
    grouped === "first"
      ? "imessage-grouped-first mb-1"
      : grouped === "last"
        ? "imessage-grouped-last"
        : grouped === "middle"
          ? "imessage-grouped-middle mb-1"
          : "";

  return (
    <div
      data-message-bubble={variant}
      data-grouped={grouped}
      className={cn(
        "imessage-bubble text-xs font-medium",
        variant === "sent" ? "imessage-from-me" : "imessage-from-them",
        groupedClasses,
        className,
      )}
    >
      <div className="relative z-[1]">
        {children || <p className="whitespace-pre-wrap">{message}</p>}
      </div>
    </div>
  );
}

export interface ChatMessageProps {
  timestamp?: string;
  messages: string[];
  variant?: "sent" | "received";
  className?: string;
  showTimestamp?: boolean;
}

export function ChatMessage({
  timestamp,
  messages,
  variant = "received",
  className,
  showTimestamp = true,
}: ChatMessageProps) {
  const hasMultipleMessages = messages.length > 1;

  const getGroupedType = (index: number, total: number) => {
    if (total === 1) return "none" as const;
    if (index === 0) return "first" as const;
    if (index === total - 1) return "last" as const;
    return "middle" as const;
  };

  return (
    <div className={cn("flex w-full flex-col", className)}>
      <div className="flex flex-col">
        {messages.map((message, index) => (
          <MessageBubble
            key={index}
            message={message}
            variant={variant}
            grouped={
              hasMultipleMessages
                ? getGroupedType(index, messages.length)
                : "none"
            }
          />
        ))}
      </div>

      {showTimestamp && timestamp && (
        <span
          className={cn(
            "mt-1 px-2 text-xs text-slate-500 dark:text-zinc-400",
            variant === "sent" && "text-right",
          )}
        >
          {timestamp}
        </span>
      )}
    </div>
  );
}
