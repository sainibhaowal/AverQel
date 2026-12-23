"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, MessageSquareShare } from "lucide-react";

import {
  TwitterCard,
  type TwitterCardProps,
} from "@/components/ui/twitter-card";

export interface ParsedTwitterPayload {
  title?: string;
  posts: TwitterCardProps[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function normalizePost(raw: unknown): TwitterCardProps | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;

  const rawAuthor = item.author;
  if (!rawAuthor || typeof rawAuthor !== "object" || Array.isArray(rawAuthor)) {
    return null;
  }
  const authorObj = rawAuthor as Record<string, unknown>;
  const name = asString(authorObj.name);
  const handle = asString(authorObj.handle);
  const content = asString(item.content) ?? asString(item.text);

  if (!name || !handle || !content) return null;

  let quoted: TwitterCardProps["quoted"];
  if (item.quoted && typeof item.quoted === "object" && !Array.isArray(item.quoted)) {
    const q = item.quoted as Record<string, unknown>;
    const qAuthor = q.author as Record<string, unknown> | undefined;
    const qName = qAuthor ? asString(qAuthor.name) : undefined;
    const qHandle = qAuthor ? asString(qAuthor.handle) : undefined;
    const qContent = asString(q.content);
    if (qName && qHandle && qContent) {
      quoted = {
        author: {
          name: qName,
          handle: qHandle,
          avatar: asString(qAuthor?.avatar) ?? "",
        },
        content: qContent,
      };
    }
  }

  return {
    author: {
      name,
      handle,
      avatar: asString(authorObj.avatar) ?? "",
      verified: typeof authorObj.verified === "boolean" ? authorObj.verified : undefined,
      role: asString(authorObj.role),
      bio: asString(authorObj.bio),
    },
    content,
    timestamp: asString(item.timestamp) ?? new Date().toISOString(),
    likes: asNumber(item.likes),
    retweets: asNumber(item.retweets),
    replies: asNumber(item.replies),
    media: asString(item.media),
    quoted,
  };
}

export function parseTwitterPayload(source: string): ParsedTwitterPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const posts = parsed
      .map((item) => normalizePost(item))
      .filter((item): item is TwitterCardProps => item !== null);
    return posts.length > 0 ? { posts } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    if (Array.isArray(record.posts)) {
      const posts = record.posts
        .map((item) => normalizePost(item))
        .filter((item): item is TwitterCardProps => item !== null);
      if (posts.length === 0) return null;
      return {
        title: asString(record.title),
        posts,
      };
    }

    const single = normalizePost(record);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        posts: [single],
      };
    }
  }

  return null;
}

export interface SharedTwitterCardBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedTwitterCardBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedTwitterCardBlockProps) {
  const payload = useMemo(() => parseTwitterPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering social post...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-twitter-card-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <MessageSquareShare className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Social Post"}</span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-border/80 bg-surface-1/75 p-0.5 dark:border-white/12 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Code2 className="h-3 w-3" />
              <span>Code</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-border/80 bg-surface-1/75 px-2 py-0 text-[11px] leading-none font-medium text-slate-700 transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy social post JSON"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {viewMode === "preview" ? (
        <div className="flex flex-col gap-3 p-3.5">
          {payload.posts.map((post, idx) => (
            <TwitterCard key={`${post.author.handle}-${idx}`} {...post} />
          ))}
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
