"use client";

import { ExternalLink, Globe2, Search } from "lucide-react";
import { useEffect, useRef } from "react";
import type { AevoraSourceCollection } from "../_lib/sources";

export default function AevoraSourcesPanel({
  collection,
  selectedSourceId,
}: {
  collection: AevoraSourceCollection | null;
  selectedSourceId: string | null;
}) {
  const selectedRef = useRef<HTMLAnchorElement | null>(null);

  useEffect(() => {
    selectedRef.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [selectedSourceId, collection?.ownerEntryId]);

  if (!collection || collection.sources.length === 0) {
    return (
      <div className="text-muted-foreground flex min-h-0 flex-1 items-center justify-center p-6 text-center text-xs">
        Web research sources from the current conversation will appear here.
      </div>
    );
  }

  return (
    <div className="custom-scrollbar min-h-0 flex-1 overflow-y-auto">
      <div className="border-border/70 bg-surface-1/95 sticky top-0 z-[1] border-b px-3 py-2.5 backdrop-blur">
        <div className="flex items-center gap-2">
          <Globe2 size={14} className="text-emerald-500" />
          <span className="text-foreground text-xs font-semibold">Sources</span>
        </div>
        <p className="text-muted-foreground mt-1 text-[10px]">
          Native web research · {collection.searches}{" "}
          {collection.searches === 1 ? "search" : "searches"} · {collection.resultsConsidered}{" "}
          results considered · {collection.pagesFetched} pages fetched
        </p>
      </div>

      <div className="space-y-2.5 p-3">
        {collection.sources.map((source, index) => {
          const selected = source.id === selectedSourceId;
          let domain = source.source || "Web source";
          try {
            domain = new URL(source.url).hostname.replace(/^www\./, "");
          } catch {
            // Source URLs are normalized to HTTPS before they are added to the collection.
          }
          return (
            <a
              key={source.id}
              ref={selected ? selectedRef : undefined}
              href={source.url}
              target="_blank"
              rel="noopener noreferrer"
              className={`block rounded-xl border p-3 transition-colors ${
                selected
                  ? "border-emerald-500/50 bg-emerald-500/10"
                  : "border-glass-border bg-background/50 hover:bg-surface-2"
              }`}
            >
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <span className="text-muted-foreground min-w-0 truncate text-[10px]">{domain}</span>
                <span className="text-muted-foreground flex shrink-0 items-center gap-1 font-mono text-[10px]">
                  {index + 1}
                  <ExternalLink size={10} />
                </span>
              </div>
              <div className="text-foreground flex items-start gap-1.5 text-xs leading-snug font-semibold">
                <span className="min-w-0 flex-1">{source.title}</span>
              </div>
              {source.snippet ? (
                <p className="text-muted-foreground mt-1.5 line-clamp-4 text-[11px] leading-relaxed">
                  {source.snippet}
                </p>
              ) : null}
              <div className="text-muted-foreground mt-2 flex flex-wrap items-center gap-1.5 text-[9px]">
                {source.pageRead ? (
                  <span className="rounded bg-emerald-500/10 px-1.5 py-0.5">Page read</span>
                ) : null}
                {source.publishedAt ? <span>{source.publishedAt}</span> : null}
                {source.queries.map((query) => (
                  <span
                    key={query}
                    className="bg-surface-2 inline-flex max-w-full items-center gap-1 truncate rounded px-1.5 py-0.5"
                  >
                    <Search size={9} />
                    {query}
                  </span>
                ))}
              </div>
            </a>
          );
        })}
      </div>
    </div>
  );
}
