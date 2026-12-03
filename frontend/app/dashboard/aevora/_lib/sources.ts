import type {
  AevoraTranscriptEntry,
  AevoraToolDisplayResult,
} from "@/app/context/VoiceAssistantContext";

export interface AevoraSource {
  id: string;
  title: string;
  url: string;
  snippet: string;
  queries: string[];
  source?: string;
  publishedAt?: string;
  pageRead: boolean;
}

export interface AevoraSourceCollection {
  ownerEntryId: string;
  sources: AevoraSource[];
  searches: number;
  resultsConsidered: number;
  pagesFetched: number;
}

function normalizedUrl(value: string) {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" && url.protocol !== "http:") return null;
    url.hash = "";
    if (url.pathname.length > 1) url.pathname = url.pathname.replace(/\/+$/, "");
    return url.toString();
  } catch {
    return null;
  }
}

function getToolSources(result: AevoraToolDisplayResult, query?: string) {
  if (result.kind === "web_search") {
    return result.results.map((item) => ({
      title: item.title,
      url: item.url,
      snippet: item.snippet,
      queries: [result.query],
      ...(item.source ? { source: item.source } : {}),
      ...(item.published_date ? { publishedAt: item.published_date } : {}),
      pageRead: false,
    }));
  }
  if (result.kind === "web_page") {
    return [
      {
        title: result.title || result.url,
        url: result.url,
        snippet: result.content.slice(0, 600),
        queries: query ? [query] : [],
        pageRead: true,
      },
    ];
  }
  return [];
}

export function collectAevoraSourceCollection(
  entries: readonly AevoraTranscriptEntry[],
  ownerEntryId: string,
): AevoraSourceCollection {
  const sourcesByUrl = new Map<string, AevoraSource>();
  let searches = 0;
  let resultsConsidered = 0;
  let pagesFetched = 0;

  for (const entry of entries) {
    for (const event of entry.toolTimeline ?? []) {
      const result = event.displayResult;
      if (event.name === "web_search" && result?.kind === "web_search") {
        searches += 1;
        resultsConsidered += result.results.length;
      }
      if (
        (event.name === "read_url" || event.name === "web_fetch") &&
        result?.kind === "web_page"
      ) {
        pagesFetched += 1;
      }
      if (result?.kind !== "web_search" && result?.kind !== "web_page") continue;

      for (const candidate of getToolSources(result, event.request)) {
        const key = normalizedUrl(candidate.url);
        if (!key) continue;
        const existing = sourcesByUrl.get(key);
        if (!existing) {
          sourcesByUrl.set(key, {
            ...candidate,
            id: key,
            queries: [...new Set(candidate.queries)],
          });
          continue;
        }
        sourcesByUrl.set(key, {
          ...existing,
          ...(candidate.pageRead && !existing.pageRead ? candidate : {}),
          queries: [...new Set([...existing.queries, ...candidate.queries])],
        });
      }
    }
  }

  return {
    ownerEntryId,
    sources: [...sourcesByUrl.values()],
    searches,
    resultsConsidered,
    pagesFetched,
  };
}

/** Assign one aggregated source footer to the last assistant entry in each user turn. */
export function collectAevoraSourceCollections(entries: readonly AevoraTranscriptEntry[]) {
  const collections = new Map<string, AevoraSourceCollection>();
  let currentTurn: AevoraTranscriptEntry[] = [];

  const flushTurn = () => {
    const assistantEntries = currentTurn.filter((entry) => entry.role === "assistant");
    const owner = assistantEntries[assistantEntries.length - 1];
    if (owner) {
      const collection = collectAevoraSourceCollection(currentTurn, owner.id);
      if (collection.sources.length > 0) collections.set(owner.id, collection);
    }
    currentTurn = [];
  };

  for (const entry of entries) {
    if (entry.role === "user") flushTurn();
    currentTurn.push(entry);
  }
  flushTurn();
  return collections;
}
