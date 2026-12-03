"use client";

import { ExternalLink, Globe2 } from "lucide-react";
import type { AevoraSourceCollection } from "../_lib/sources";

export default function AevoraMessageSources({
  collection,
  onOpen,
}: {
  collection?: AevoraSourceCollection;
  onOpen: (sourceId?: string) => void;
}) {
  if (!collection || collection.sources.length === 0) return null;

  return (
    <div className="text-muted-foreground flex flex-wrap items-center gap-1 text-[11px]">
      <button
        type="button"
        onClick={() => onOpen()}
        className="hover:text-foreground inline-flex items-center gap-1 transition-colors"
        aria-label={`Open ${collection.sources.length} sources`}
      >
        <Globe2 size={12} />
        Sources:
      </button>
      {collection.sources.map((source, index) => (
        <button
          key={source.id}
          type="button"
          onClick={() => onOpen(source.id)}
          title={source.title}
          aria-label={`Open source ${index + 1}: ${source.title}`}
          className="bg-surface-2 hover:bg-primary/15 hover:text-foreground rounded px-1.5 py-0.5 font-mono transition-colors"
        >
          {index + 1}
        </button>
      ))}
      <button
        type="button"
        onClick={() => onOpen()}
        className="hover:text-foreground ml-1 inline-flex items-center gap-1 transition-colors"
      >
        View all ({collection.sources.length})
        <ExternalLink size={10} />
      </button>
    </div>
  );
}
