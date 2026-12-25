"use client";

import React, { useState } from "react";
import Link from "next/link";
import { z } from "zod/v4";
import { defineComponent } from "@openuidev/react-lang";
import { ArrowUpRight, Bookmark, Compass, ExternalLink, Newspaper, Sparkles } from "lucide-react";
import { workspaceApi } from "@/lib/api/workspace-api";
import { StreamReveal } from "./shared";

function safeHttpUrl(raw?: string | null): string | null {
  if (typeof raw !== "string" || !raw.trim()) return null;
  try {
    const parsed = new URL(raw.trim());
    if ((parsed.protocol === "https:" || parsed.protocol === "http:") && parsed.hostname.includes(".")) {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

function extractDomain(url: string, fallback?: string): string {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return host.startsWith("www.") ? host.slice(4) : host;
  } catch {
    return fallback || "Web";
  }
}

interface RichFeedItem {
  title: string;
  url: string;
  source?: string;
  source_domain?: string;
  favicon?: string;
  thumbnail?: string;
  snippet?: string;
}

function SourceBadge({
  domain,
  favicon,
  overlay = false,
}: {
  domain: string;
  favicon?: string | null;
  overlay?: boolean;
}) {
  const [iconFailed, setIconFailed] = useState(false);
  const safeIcon = safeHttpUrl(favicon);
  return (
    <span
      className={`inline-flex max-w-full items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-medium ${
        overlay
          ? "border border-white/25 bg-black/55 text-white backdrop-blur-md"
          : "border border-[#0f766e]/25 bg-[#0f766e]/10 text-[#0f766e] dark:text-teal-300"
      }`}
    >
      {safeIcon && !iconFailed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={safeIcon}
          alt=""
          width={14}
          height={14}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setIconFailed(true)}
          className="h-3.5 w-3.5 shrink-0 rounded-sm object-contain"
        />
      ) : (
        <Newspaper size={10} className="shrink-0" />
      )}
      <span className="truncate">{domain}</span>
    </span>
  );
}

function ArticleThumbnail({
  item,
  domain,
  favicon,
  kind,
}: {
  item: RichFeedItem;
  domain: string;
  favicon?: string | null;
  kind: "news" | "discover";
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const safeThumb = safeHttpUrl(item.thumbnail);
  const safeIcon = safeHttpUrl(favicon);

  return (
    <div className="relative aspect-[16/9] w-full overflow-hidden bg-gradient-to-br from-[#0f766e]/20 via-[#e8e3d6] to-[#134e4a]/25 dark:from-[#0f766e]/30 dark:via-slate-800 dark:to-slate-900">
      {safeThumb && !imgFailed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={safeThumb}
          alt={item.title}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setImgFailed(true)}
          className="h-full w-full object-cover transition-transform duration-500 ease-out group-hover:scale-105"
        />
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 px-3 text-center">
          {safeIcon ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={safeIcon}
              alt=""
              width={28}
              height={28}
              loading="lazy"
              referrerPolicy="no-referrer"
              className="h-7 w-7 rounded-md opacity-85 shadow-sm"
            />
          ) : kind === "news" ? (
            <Newspaper size={22} className="text-[#0f766e]/70" />
          ) : (
            <Compass size={22} className="text-[#0f766e]/70" />
          )}
          <span className="text-foreground/65 max-w-[90%] truncate text-[10px] font-medium">
            {domain}
          </span>
        </div>
      )}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-black/65 via-black/25 to-transparent" />
      <div className="absolute bottom-2 left-2 right-2 flex items-center justify-between gap-2">
        <SourceBadge domain={domain} favicon={favicon} overlay />
        <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-white/25 bg-black/45 text-white/90 backdrop-blur-sm">
          <ExternalLink size={10} />
        </span>
      </div>
    </div>
  );
}

export const NewsFeedBlockComponent = defineComponent({
  name: "NewsFeedBlock",
  description: "Live morning headlines grid with HD thumbnails, publisher favicons, source domains, snippets, and external article links.",
  props: z.object({
    items: z.array(
      z.object({
        title: z.string(),
        url: z.string(),
        source: z.string().optional(),
        source_domain: z.string().optional(),
        favicon: z.string().optional(),
        thumbnail: z.string().optional(),
        snippet: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    const items = (Array.isArray(props.items) ? props.items : []).filter((it) => Boolean(safeHttpUrl(it?.url)));
    if (!items.length) return null;
    return (
      <StreamReveal>
        <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {items.map((item, idx) => {
            const href = safeHttpUrl(item.url) || "#";
            const domain = item.source_domain || extractDomain(href, item.source);
            const favicon = item.favicon || `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`;
            return (
              <a
                key={`${href}-${idx}`}
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="border-border/80 bg-surface-1/60 group flex flex-col overflow-hidden rounded-xl border text-xs shadow-sm transition hover:border-[#0f766e]/45 hover:bg-surface-0/95 hover:shadow-md"
              >
                <ArticleThumbnail item={item} domain={domain} favicon={favicon} kind="news" />
                <div className="flex flex-1 flex-col justify-between p-3">
                  <div>
                    <div className="text-foreground line-clamp-2 text-[13px] leading-snug font-semibold group-hover:text-[#0f766e]">
                      {item.title}
                    </div>
                    {item.snippet ? (
                      <p className="text-muted-foreground mt-1.5 line-clamp-2 text-[11px] leading-relaxed">
                        {item.snippet}
                      </p>
                    ) : null}
                  </div>
                </div>
              </a>
            );
          })}
        </div>
      </StreamReveal>
    );
  },
});

function DiscoverCardsRenderer({
  topic,
  items,
}: {
  topic?: string;
  items: RichFeedItem[];
}) {
  const [pinned, setPinned] = useState<Record<string, boolean>>({});
  const safe = items.filter((it) => Boolean(safeHttpUrl(it?.url)));
  if (!safe.length) return null;

  return (
    <StreamReveal>
      <div className="space-y-3">
        {topic ? (
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#0f766e] dark:text-teal-300">
            <Compass size={12} />
            <span>Curated for: {topic}</span>
          </div>
        ) : null}
        <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {safe.map((item, idx) => {
            const href = safeHttpUrl(item.url) || "#";
            const domain = item.source_domain || extractDomain(href, item.source);
            const favicon = item.favicon || `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`;
            const isPinned = Boolean(pinned[href]);
            return (
              <div
                key={`${href}-${idx}`}
                className="border-border/80 bg-surface-1/60 group flex flex-col justify-between overflow-hidden rounded-xl border text-xs shadow-sm transition hover:border-[#0f766e]/40 hover:shadow-md"
              >
                <a href={href} target="_blank" rel="noopener noreferrer" className="block">
                  <ArticleThumbnail item={item} domain={domain} favicon={favicon} kind="discover" />
                  <div className="p-3 pb-2">
                    <div className="text-foreground line-clamp-2 text-[13px] leading-snug font-semibold group-hover:text-[#0f766e]">
                      {item.title}
                    </div>
                    {item.snippet ? (
                      <p className="text-muted-foreground mt-1.5 line-clamp-2 text-[11px] leading-relaxed">
                        {item.snippet}
                      </p>
                    ) : null}
                  </div>
                </a>
                <div className="flex items-center justify-between gap-2 px-3 pb-3 pt-1">
                  <Link
                    href={`/dashboard/deepspace?prompt=${encodeURIComponent(`Summarize and analyze: ${item.title} (${href})`)}`}
                    prefetch={false}
                    className="inline-flex items-center gap-1 rounded-md border border-[#0f766e]/30 bg-[#0f766e]/10 px-2.5 py-1 text-[10px] font-medium text-[#0f766e] hover:bg-[#0f766e]/20"
                  >
                    <Sparkles size={10} />
                    Ask DeepSpace
                  </Link>
                  <button
                    type="button"
                    disabled={isPinned}
                    onClick={async () => {
                      await workspaceApi.createPin({
                        source_surface: "deepspace",
                        title: item.title.slice(0, 200),
                        excerpt: `${item.snippet || item.title}\n${href}`.slice(0, 4000),
                        tags: ["discover"],
                      });
                      setPinned((prev) => ({ ...prev, [href]: true }));
                    }}
                    className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[10px] font-medium transition ${
                      isPinned
                        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700"
                        : "border-border bg-surface-0/85 text-foreground/80 hover:border-[#0f766e]/40"
                    }`}
                  >
                    <Bookmark size={10} />
                    {isPinned ? "Saved" : "Pin"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </StreamReveal>
  );
}

export const DiscoverCardsBlockComponent = defineComponent({
  name: "DiscoverCardsBlock",
  description: "Personalized Discover story cards with HD thumbnails, publisher favicons, Ask DeepSpace, and Save to Pins buttons.",
  props: z.object({
    topic: z.string().optional(),
    items: z.array(
      z.object({
        title: z.string(),
        url: z.string(),
        source: z.string().optional(),
        source_domain: z.string().optional(),
        favicon: z.string().optional(),
        thumbnail: z.string().optional(),
        snippet: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => (
    <DiscoverCardsRenderer
      topic={props.topic}
      items={Array.isArray(props.items) ? props.items : []}
    />
  ),
});

export const ActionLinksComponent = defineComponent({
  name: "ActionLinks",
  description: "Quick navigation links to AverQel workspace pages.",
  props: z.object({
    links: z.array(
      z.object({
        label: z.string().optional(),
        href: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    const safeLinks = Array.isArray(props.links)
      ? props.links.filter(
          (link): link is { label?: string; href: string } =>
            typeof link?.href === "string" &&
            link.href.startsWith("/dashboard/") &&
            link.href.length > "/dashboard/".length + 2,
        )
      : [];
    if (safeLinks.length === 0) return null;
    return (
      <StreamReveal>
        <div className="flex flex-wrap gap-2 pt-1">
          {safeLinks.map((link, idx) => (
            <Link
              key={`${link.href}-${idx}`}
              href={link.href}
              prefetch={false}
              className="border-border bg-surface-0/90 text-foreground/85 inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-medium transition hover:border-[#0f766e]/40 hover:text-[#0f766e]"
            >
              {link.label || link.href}
              <ArrowUpRight size={12} />
            </Link>
          ))}
        </div>
      </StreamReveal>
    );
  },
});
