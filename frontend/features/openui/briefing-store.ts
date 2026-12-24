"use client";

import {
  fetchLatestBriefingOpenUI,
  streamBriefingOpenUI,
  type BriefingLaneStatus,
  type BriefingOpenUIMeta,
} from "./stream";

export const BRIEFING_CACHE_KEY = "averqel_daily_briefing_openui_v2";

export interface BriefingStoreState {
  code: string;
  generatedAt: string | null;
  streaming: boolean;
  loadingFromDb: boolean;
  lanes: BriefingLaneStatus[];
  meta: BriefingOpenUIMeta | null;
  error: string | null;
  dbChecked: boolean;
}

type Listener = () => void;

let state: BriefingStoreState = {
  code: "",
  generatedAt: null,
  streaming: false,
  loadingFromDb: false,
  lanes: [],
  meta: null,
  error: null,
  dbChecked: false,
};

let activeController: AbortController | null = null;
let hydratingPromise: Promise<void> | null = null;
const listeners = new Set<Listener>();

function emit(): void {
  for (const listener of listeners) {
    listener();
  }
}

function setState(patch: Partial<BriefingStoreState>): void {
  state = { ...state, ...patch };
  emit();
}

export function getBriefingStoreState(): BriefingStoreState {
  return state;
}

export function subscribeBriefingStore(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Load the persisted OpenUI Lang Daily Briefing from PostgreSQL once.
 * Never triggers an LLM refresh if a saved briefing already exists in Postgres.
 */
export async function ensureBriefingLoadedFromDb(): Promise<void> {
  if (state.streaming || state.dbChecked) return;
  if (hydratingPromise) return hydratingPromise;

  hydratingPromise = (async () => {
    setState({ loadingFromDb: true, error: null });
    try {
      const saved = await fetchLatestBriefingOpenUI();
      if (saved && saved.code.trim().length > 0) {
        setState({
          code: saved.code,
          generatedAt: saved.generated_at || saved.updated_at,
          lanes: saved.lanes || [],
          meta: {
            provider: saved.provider,
            model: saved.model,
            lanes: saved.lanes,
            snapshot: saved.snapshot,
          },
          loadingFromDb: false,
          dbChecked: true,
        });
        return;
      }
      setState({ loadingFromDb: false, dbChecked: true });
      // No briefing saved in Postgres yet -> run initial parallel generation once.
      startBriefingOpenUIRefresh();
    } catch {
      setState({ loadingFromDb: false, dbChecked: true });
    } finally {
      hydratingPromise = null;
    }
  })();

  return hydratingPromise;
}

/** Keep legacy export name compatible while delegating to Postgres-backed load. */
export function hydrateBriefingStore(): BriefingStoreState {
  return state;
}

/**
 * Starts (or restarts) a background-safe parallel multi-lane OpenUI briefing stream.
 * Because this controller lives outside React component state, navigating to other
 * dashboard pages does NOT abort the running refresh, and the server persists the
 * final result directly into PostgreSQL.
 */
export function startBriefingOpenUIRefresh(): void {
  activeController?.abort();
  const controller = new AbortController();
  activeController = controller;

  setState({
    code: "",
    streaming: true,
    lanes: [],
    error: null,
    dbChecked: true,
  });

  void streamBriefingOpenUI({
    signal: controller.signal,
    onMeta: (nextMeta) => {
      if (activeController !== controller) return;
      setState({
        meta: nextMeta,
        lanes: nextMeta.lanes ?? [],
      });
    },
    onLane: (code, lanes) => {
      if (activeController !== controller) return;
      setState({
        ...(code ? { code } : {}),
        lanes,
      });
    },
    onDone: ({ ok, code, lanes, generatedAt }) => {
      if (activeController !== controller) return;
      setState({
        ...(code ? { code } : {}),
        ...(lanes ? { lanes } : {}),
        ...(ok && generatedAt ? { generatedAt } : {}),
        streaming: false,
      });
    },
    onError: (message) => {
      if (activeController !== controller) return;
      setState({ error: message });
    },
  })
    .catch((err) => {
      if (controller.signal.aborted || activeController !== controller) return;
      setState({
        error:
          err instanceof Error
            ? err.message
            : "Failed to stream daily briefing.",
      });
    })
    .finally(() => {
      if (activeController === controller) {
        activeController = null;
        if (state.streaming) {
          setState({ streaming: false });
        }
      }
    });
}
