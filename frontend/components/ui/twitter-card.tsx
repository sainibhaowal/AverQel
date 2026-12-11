"use client";

import { useState, type FC } from "react";
import {
  BadgeCheck,
  Heart,
  MessageCircle,
  MoreHorizontal,
  Repeat2,
  Share,
} from "lucide-react";

import { AuthorTooltip } from "@/components/ui/author-tooltip";
import { cn } from "@/lib/utils";

export interface TwitterAuthor {
  name: string;
  handle: string;
  avatar: string;
  verified?: boolean;
  role?: string;
  bio?: string;
}

export interface TwitterCardProps {
  author: TwitterAuthor;
  content: string;
  timestamp: string | Date;
  likes?: number;
  retweets?: number;
  replies?: number;
  media?: string;
  quoted?: {
    author: {
      name: string;
      handle: string;
      avatar: string;
    };
    content: string;
  };
  className?: string;
}

function formatNumber(num: number): string {
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(1)}M`;
  if (num >= 1_000) return `${(num / 1_000).toFixed(1)}K`;
  return num.toString();
}

function formatTimestamp(date: string | Date): string {
  const d = new Date(date);
  if (Number.isNaN(d.getTime())) return String(date);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffHours = Math.floor(diffMs / (1000 * 60 * 60));

  if (diffHours < 1 && diffHours >= 0) return "Just now";
  if (diffHours < 24 && diffHours >= 0) return `${diffHours}h`;

  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

export const TwitterCard: FC<TwitterCardProps> = ({
  author,
  content,
  timestamp,
  likes = 0,
  retweets = 0,
  replies = 0,
  media,
  quoted,
  className,
}) => {
  const [liked, setLiked] = useState(false);
  const [retweeted, setRetweeted] = useState(false);

  const effectiveLikes = likes + (liked ? 1 : 0);
  const effectiveRetweets = retweets + (retweeted ? 1 : 0);

  return (
    <div
      className={cn(
        "rounded-2xl border border-slate-900/10 bg-white/85 p-4 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-zinc-900/85",
        className,
      )}
      data-twitter-card="true"
    >
      {/* Author header */}
      <div className="flex items-start justify-between">
        <AuthorTooltip
          name={author.name}
          handle={author.handle}
          avatar={author.avatar}
          verified={author.verified}
          role={author.role}
          bio={author.bio}
          links={[{ label: `@${author.handle}`, href: `https://x.com/${author.handle}` }]}
        >
          <div className="flex items-start gap-3">
            {author.avatar ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                width={44}
                height={44}
                src={author.avatar}
                alt={author.name}
                className="h-11 w-11 shrink-0 rounded-full object-cover"
              />
            ) : (
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-sky-600 text-sm font-bold text-white">
                {author.name.slice(0, 2).toUpperCase()}
              </div>
            )}
            <div>
              <div className="flex items-center gap-1">
                <span className="font-bold text-slate-900 dark:text-zinc-100">
                  {author.name}
                </span>
                {author.verified && (
                  <BadgeCheck
                    className="h-4 w-4 text-sky-500"
                    aria-label="Verified account"
                  />
                )}
              </div>
              <div className="flex items-center gap-1 text-slate-500 dark:text-zinc-400">
                <span className="text-sm">@{author.handle}</span>
                <span>·</span>
                <span className="text-sm">{formatTimestamp(timestamp)}</span>
              </div>
            </div>
          </div>
        </AuthorTooltip>
        <button
          type="button"
          className="rounded-full p-2 text-slate-400 transition-colors hover:bg-slate-900/5 hover:text-slate-600 dark:hover:bg-zinc-800 dark:hover:text-zinc-300"
          aria-label="More options"
        >
          <MoreHorizontal className="h-4 w-4" />
        </button>
      </div>

      {/* Content */}
      <div className="mt-3">
        <p className="text-[15px] leading-relaxed whitespace-pre-line text-slate-900 dark:text-zinc-100">
          {content}
        </p>
      </div>

      {/* Media */}
      {media && (
        <div className="mt-3 overflow-hidden rounded-2xl border border-slate-900/10 dark:border-zinc-800">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={media}
            alt="Tweet media"
            className="max-h-80 w-full object-cover"
          />
        </div>
      )}

      {/* Quoted tweet */}
      {quoted && (
        <div className="mt-3 rounded-2xl border border-slate-900/10 bg-slate-50/70 p-3 dark:border-zinc-800 dark:bg-zinc-950/50">
          <div className="flex items-center gap-2">
            {quoted.author.avatar ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                width={20}
                height={20}
                src={quoted.author.avatar}
                alt={quoted.author.name}
                className="h-5 w-5 rounded-full object-cover"
              />
            ) : (
              <div className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-400 text-[9px] font-bold text-white">
                {quoted.author.name.slice(0, 1).toUpperCase()}
              </div>
            )}
            <span className="text-sm font-bold text-slate-900 dark:text-zinc-100">
              {quoted.author.name}
            </span>
            <span className="text-sm text-slate-500 dark:text-zinc-400">
              @{quoted.author.handle}
            </span>
          </div>
          <p className="mt-1 line-clamp-2 text-sm text-slate-700 dark:text-zinc-300">
            {quoted.content}
          </p>
        </div>
      )}

      {/* Actions */}
      <div className="mt-4 flex items-center justify-between text-slate-500 dark:text-zinc-400">
        <button
          type="button"
          className="flex items-center gap-1.5 rounded-full p-2 transition-colors hover:bg-sky-500/10 hover:text-sky-600 dark:hover:text-sky-400"
          aria-label="Reply"
        >
          <MessageCircle className="h-4 w-4" />
          {replies > 0 && <span className="text-sm">{formatNumber(replies)}</span>}
        </button>
        <button
          type="button"
          onClick={() => setRetweeted((prev) => !prev)}
          aria-pressed={retweeted}
          className={cn(
            "flex items-center gap-1.5 rounded-full p-2 transition-colors hover:bg-emerald-500/10 hover:text-emerald-600 dark:hover:text-emerald-400",
            retweeted && "text-emerald-600 dark:text-emerald-400",
          )}
          aria-label="Retweet"
        >
          <Repeat2 className="h-4 w-4" />
          {effectiveRetweets > 0 && (
            <span className="text-sm">{formatNumber(effectiveRetweets)}</span>
          )}
        </button>
        <button
          type="button"
          onClick={() => setLiked((prev) => !prev)}
          aria-pressed={liked}
          className={cn(
            "flex items-center gap-1.5 rounded-full p-2 transition-colors hover:bg-pink-500/10 hover:text-pink-600 dark:hover:text-pink-400",
            liked && "text-pink-600 dark:text-pink-400",
          )}
          aria-label="Like"
        >
          <Heart className={cn("h-4 w-4", liked && "fill-current")} />
          {effectiveLikes > 0 && (
            <span className="text-sm">{formatNumber(effectiveLikes)}</span>
          )}
        </button>
        <button
          type="button"
          className="rounded-full p-2 transition-colors hover:bg-sky-500/10 hover:text-sky-600 dark:hover:text-sky-400"
          aria-label="Share"
        >
          <Share className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
};
