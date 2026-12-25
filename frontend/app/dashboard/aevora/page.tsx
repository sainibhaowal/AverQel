"use client";

import Link from "next/link";
import Image from "next/image";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Flag,
  Globe,
  GripVertical,
  Mic,
  MicOff,
  PanelLeft,
  PanelRight,
  RefreshCw,
  Send,
  Settings2,
  ThumbsDown,
  ThumbsUp,
  Volume2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { PinMessageButton } from "@/components/ui/pin-message-button";
import Logo from "@/components/providers/Logo";
import styles from "./Page.module.css";
import {
  AEVORA_IDENTITY_NAME,
  useVoiceAssistant,
  type AevoraTranscriptEntry,
} from "@/providers/VoiceAssistantContext";
import AevoraRightWorkspacePane, { type AevoraRightTab } from "./_components/Workspace";
import PipelinePicker, { AevoraModeToggle } from "./_components/PipelinePicker";
import RunActivity from "./_components/RunActivity";
import MessageSources from "./_components/MessageSources";
import ConversationTracker from "./_components/ConversationTracker";
import AevoraSessionsSidebar from "./_components/Sessions";
import VoiceOrbView, { type VoiceOrbState } from "./_components/OrbView";
import {
  createAevoraSession,
  deleteAevoraSession,
  listAevoraSessions,
  updateAevoraSession,
  type AevoraSession,
} from "./_lib/api";
import { refreshProviderModels } from "@/lib/api/providers-api";
import {
  loadAevoraUiLayout,
  resolveOrbThemeBands,
  saveAevoraUiLayout,
} from "./_lib/settings";
import { collectAevoraSourceCollections } from "./_lib/sources";

const STATE_LABELS: Record<VoiceOrbState, string> = {
  idle: "Aevora is ready",
  connecting: "Connecting live voice…",
  listening: "Listening…",
  thinking: "Thinking…",
  speaking: "Speaking…",
  searching: "Searching…",
  interrupting: "Interrupted",
  disconnected: "Disconnected",
  duplex: "Full duplex live",
  coding: "Writing to workspace…",
  executing: "Running tool…",
};
const EMPTY_TRANSCRIPT_LOG: AevoraTranscriptEntry[] = [];
const AEVORA_ACTIVE_SESSION_STORAGE_KEY = "averqel.aevora.active_session_id";

const AEVORA_RECENT_WINDOW = 14;
const AEVORA_HISTORY_REVEAL_BATCH = 20;

export default function Page() {
  const ctx = useVoiceAssistant();
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [rightPaneWidth, setRightPaneWidth] = useState(384);
  const [maxRightPaneWidth, setMaxRightPaneWidth] = useState(640);
  const [isResizingRightPane, setIsResizingRightPane] = useState(false);
  const [rightTab, setRightTab] = useState<AevoraRightTab>("start");
  const layoutHydratedRef = useRef(false);

  useEffect(() => {
    const saved = loadAevoraUiLayout();
    layoutHydratedRef.current = true;
    if (!saved) return;
    queueMicrotask(() => {
      setLeftOpen(saved.leftOpen);
      setRightOpen(saved.rightOpen);
      setRightPaneWidth(saved.rightPaneWidth);
      if (
        saved.rightTab === "start" ||
        saved.rightTab === "files" ||
        saved.rightTab === "info" ||
        saved.rightTab === "diagnostics" ||
        saved.rightTab === "settings" ||
        saved.rightTab === "sources" ||
        saved.rightTab === "browser" ||
        saved.rightTab === "browser-sites"
      ) {
        setRightTab(saved.rightTab);
      }
    });
  }, []);

  useEffect(() => {
    if (!layoutHydratedRef.current) return;
    saveAevoraUiLayout({ leftOpen, rightOpen, rightPaneWidth, rightTab });
  }, [leftOpen, rightOpen, rightPaneWidth, rightTab]);
  const [selectedSourcesEntryId, setSelectedSourcesEntryId] = useState<string | null>(null);
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null);
  const [modelPickerOpen, setModelPickerOpen] = useState(false);
  const [modelSearch, setModelSearch] = useState("");
  const [refreshingModelProviderId, setRefreshingModelProviderId] = useState<string | null>(null);
  const [modelCatalogNotice, setModelCatalogNotice] = useState("");
  const [orbWave, setOrbWave] = useState<{ id: number; dir: 1 | -1 } | null>(null);
  const [composerOpen, setComposerOpen] = useState(true);
  const [isComposerAnimating, setIsComposerAnimating] = useState(false);
  const composerInputRef = useRef<HTMLInputElement | null>(null);
  const prevMicEnabledRef = useRef(false);
  const [expandedProviderId, setExpandedProviderId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<AevoraSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [draftText, setDraftText] = useState("");
  const [revealedHistoryCount, setRevealedHistoryCount] = useState(AEVORA_RECENT_WINDOW);
  const didInitialScrollRef = useRef(false);
  const prevScrollCountRef = useRef(0);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const conversationScrollRef = useRef<HTMLDivElement | null>(null);
  const saveTimerRef = useRef<number | null>(null);
  const recoveringSessionIdsRef = useRef<Set<string>>(new Set());
  const modelPickerRef = useRef<HTMLDivElement | null>(null);
  const workspaceBodyRef = useRef<HTMLDivElement | null>(null);
  const resizePointerIdRef = useRef<number | null>(null);
  const autoOpenedBrowserEventIdsRef = useRef<Set<string>>(new Set());
  const reduceMotion = useReducedMotion();
  const paneMotionDuration = reduceMotion ? 0 : 0.24;

  const orbState = ctx?.orbState ?? "idle";
  const inputBands = ctx?.inputBands ?? [0, 0, 0];
  const outputBands = ctx?.outputBands ?? [0, 0, 0];
  const orbSettings = ctx?.orbSettings;
  const activeProvider = ctx?.activeProvider ?? null;
  const voiceProviders = ctx?.voiceProviders ?? [];
  const loadingModels = ctx?.loadingModels ?? false;
  const voiceModelsByProvider = ctx?.voiceModelsByProvider ?? {};
  const loadingProviderModelIds = ctx?.loadingProviderModelIds ?? [];
  const availableModels = ctx?.availableModels ?? [];
  const selectedModel = ctx?.selectedModel ?? "";
  const micEnabled = ctx?.micEnabled ?? false;
  const micMuted = ctx?.micMuted ?? false;
  const wakeGateOpen = ctx?.wakeGateOpen ?? false;

  useEffect(() => {
    if (micEnabled === prevMicEnabledRef.current) return;
    prevMicEnabledRef.current = micEnabled;
    queueMicrotask(() => {
      setOrbWave({ id: Date.now(), dir: micEnabled ? 1 : -1 });
    });
  }, [micEnabled]);

  useEffect(() => {
    const handleComposerShortcut = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isEditingField =
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        Boolean(target?.isContentEditable);

      if (!composerOpen && event.key === "ArrowUp" && !isEditingField) {
        event.preventDefault();
        setComposerOpen(true);
        window.requestAnimationFrame(() => composerInputRef.current?.focus());
        return;
      }

      if (
        composerOpen &&
        event.key === "Escape" &&
        !modelPickerOpen &&
        document.activeElement === composerInputRef.current
      ) {
        setComposerOpen(false);
      }
    };

    window.addEventListener("keydown", handleComposerShortcut);
    return () => window.removeEventListener("keydown", handleComposerShortcut);
  }, [composerOpen, modelPickerOpen]);

  const handleOrbClick = () => {
    if (micEnabled) {
      setOrbWave({ id: Date.now(), dir: -1 });
      ctx?.closeAssistant();
      return;
    }
    if (canStartVoice) {
      setOrbWave({ id: Date.now(), dir: 1 });
      void ctx?.toggleMic();
    } else {
      setOrbWave({ id: Date.now(), dir: 1 });
    }
  };
  const transcriptLog = ctx?.transcriptLog ?? EMPTY_TRANSCRIPT_LOG;
  const sourceCollections = useMemo(
    () => collectAevoraSourceCollections(transcriptLog),
    [transcriptLog],
  );
  const latestSourceCollection = useMemo(() => {
    const collections = [...sourceCollections.values()];
    return collections[collections.length - 1] ?? null;
  }, [sourceCollections]);
  const activeSourceCollection =
    (selectedSourcesEntryId ? sourceCollections.get(selectedSourcesEntryId) : null) ??
    latestSourceCollection;

  const openSources = (entryId: string, sourceId?: string) => {
    setSelectedSourcesEntryId(entryId);
    setSelectedSourceId(sourceId ?? null);
    setRightTab("sources");
    setRightOpen(true);
  };

  // Open the right-side sandbox browser panel (full page) when Aevora starts
  // a browser task, matching DeepSpace's right-panel behavior. Each tool
  // event auto-opens once, so manually closing the pane is respected after.
  useEffect(() => {
    for (const entry of transcriptLog) {
      const events = entry.toolTimeline ?? entry.toolEvents ?? [];
      for (const event of events) {
        if (
          event.name === "browser_task" &&
          event.status === "running" &&
          !autoOpenedBrowserEventIdsRef.current.has(event.id)
        ) {
          autoOpenedBrowserEventIdsRef.current.add(event.id);
          setRightTab("browser");
          setRightOpen(true);
        }
      }
    }
  }, [transcriptLog]);

  const normalizedModelSearch = modelSearch.trim().toLocaleLowerCase();
  const voiceModelOptions = [
    ...(!loadingModels &&
    selectedModel &&
    !availableModels.some((model) => model.model_name === selectedModel)
      ? [{ model_name: selectedModel, display_name: selectedModel }]
      : []),
    ...availableModels,
  ];
  const selectedVoiceModel = voiceModelOptions.find((model) => model.model_name === selectedModel);
  const selectedModelIsSpeechOnly =
    selectedVoiceModel &&
    "capabilities_json" in selectedVoiceModel &&
    selectedVoiceModel.capabilities_json?.live_realtime === false;
  const voiceMode = ctx?.voiceMode ?? "native";
  const pipelineReady = Boolean(
    ctx?.pipelineConfig?.sttProviderId &&
      ctx?.pipelineConfig?.llmProviderId &&
      ctx?.pipelineConfig?.ttsProviderId,
  );
  const liveVoiceUnavailable =
    voiceMode === "native" &&
    (activeProvider?.provider_type === "cartesia" ||
      activeProvider?.provider_type === "elevenlabs" ||
      activeProvider?.provider_type === "deepgram" ||
      (Boolean(activeProvider) && selectedModelIsSpeechOnly));
  const canStartVoice =
    voiceMode === "pipeline" ? pipelineReady : Boolean(activeProvider) && !liveVoiceUnavailable;
  const providerModelGroups = voiceProviders.map((provider) => {
    const models =
      provider.id === activeProvider?.id
        ? voiceModelOptions
        : (voiceModelsByProvider[provider.id] ?? []);
    return {
      provider,
      models: models.filter((model) =>
        [model.display_name, model.model_name]
          .filter(Boolean)
          .some((value) => String(value).toLocaleLowerCase().includes(normalizedModelSearch)),
      ),
      loading:
        provider.id === activeProvider?.id
          ? loadingModels
          : loadingProviderModelIds.includes(provider.id),
    };
  });
  const refreshActiveModelCatalog = useCallback(async () => {
    if (!activeProvider || refreshingModelProviderId) return;
    setRefreshingModelProviderId(activeProvider.id);
    setModelCatalogNotice("");
    try {
      const models = await refreshProviderModels(activeProvider.id);
      setModelCatalogNotice(
        `Updated ${activeProvider.display_name} catalog: ${models.length} ${models.length === 1 ? "model" : "models"} returned.`,
      );
    } catch (error) {
      setModelCatalogNotice(
        error instanceof Error ? error.message : "Could not refresh this provider’s models.",
      );
    } finally {
      setRefreshingModelProviderId(null);
    }
  }, [activeProvider, refreshingModelProviderId]);
  const hasVisibleVoiceModels = providerModelGroups.some(
    (group) => group.models.length > 0 || group.loading,
  );

  const getMaximumRightPaneWidth = useCallback(() => {
    const bodyWidth =
      workspaceBodyRef.current?.clientWidth ??
      (typeof window !== "undefined" ? window.innerWidth : 1200);
    const reservedLeftWidth = leftOpen ? 256 : 0;
    return Math.max(256, Math.min(640, bodyWidth - reservedLeftWidth - 320 - 32));
  }, [leftOpen]);

  const resizeRightPane = useCallback(
    (clientX: number) => {
      const body = workspaceBodyRef.current;
      if (!body) return;
      const bounds = body.getBoundingClientRect();
      const nextWidth = bounds.right - clientX - 14;
      setRightPaneWidth(Math.max(256, Math.min(getMaximumRightPaneWidth(), nextWidth)));
    },
    [getMaximumRightPaneWidth],
  );

  useEffect(() => {
    const keepPaneInBounds = () => {
      const maxWidth = getMaximumRightPaneWidth();
      setMaxRightPaneWidth(maxWidth);
      setRightPaneWidth((width) => Math.max(256, Math.min(maxWidth, width)));
    };
    keepPaneInBounds();
    window.addEventListener("resize", keepPaneInBounds);
    return () => window.removeEventListener("resize", keepPaneInBounds);
  }, [getMaximumRightPaneWidth]);

  useEffect(() => {
    if (!modelPickerOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (!modelPickerRef.current?.contains(event.target as Node)) {
        setModelPickerOpen(false);
        setModelSearch("");
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setModelPickerOpen(false);
        setModelSearch("");
      }
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [modelPickerOpen]);

  const themeBands = useMemo(
    () =>
      orbSettings
        ? resolveOrbThemeBands(orbSettings)
        : ([0.2, 0.9, 0.6] as [number, number, number]),
    [orbSettings],
  );

  // Load sessions from Aevora backend workspace on mount
  useEffect(() => {
    let cancelled = false;
    void listAevoraSessions().then(async (items) => {
      if (cancelled) return;
      if (items.length > 0) {
        setSessions(items);
        let preferredId: string | null = null;
        try {
          const urlSession = new URLSearchParams(window.location.search).get("session");
          const storedSession = window.localStorage.getItem(AEVORA_ACTIVE_SESSION_STORAGE_KEY);
          preferredId = urlSession || storedSession;
        } catch {
          preferredId = null;
        }
        const matched =
          (preferredId ? items.find((item) => item.session_id === preferredId) : null) ??
          items[0];
        setActiveSessionId(matched.session_id);
        setRevealedHistoryCount(AEVORA_RECENT_WINDOW);
        didInitialScrollRef.current = false;
        const keepLiveBackgroundSession =
          ctx?.activeSessionId === matched.session_id &&
          (ctx?.micEnabled || ctx?.voiceModeActive) &&
          (ctx?.transcriptLog?.length ?? 0) >= (matched.messages?.length ?? 0);
        if (!keepLiveBackgroundSession) {
          ctx?.loadTranscriptLog(matched.messages ?? []);
        }
      } else {
        const created = await createAevoraSession({
          title: "Aevora Voice Session",
          provider_id: activeProvider?.id ?? null,
          model: selectedModel || null,
        });
        if (!cancelled && created) {
          setSessions([created]);
          setActiveSessionId(created.session_id);
        }
      }
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Persist activeSessionId across refreshes and bind live voice WebSocket to it
  useEffect(() => {
    ctx?.setActiveSessionId?.(activeSessionId);
    if (!activeSessionId || typeof window === "undefined") return;
    try {
      window.localStorage.setItem(AEVORA_ACTIVE_SESSION_STORAGE_KEY, activeSessionId);
      const url = new URL(window.location.href);
      if (url.searchParams.get("session") !== activeSessionId) {
        url.searchParams.set("session", activeSessionId);
        window.history.replaceState(null, "", url.toString());
      }
    } catch {
      // Ignore storage/history failures in restricted contexts.
    }
  }, [activeSessionId, ctx]);

  // Auto-persist transcript updates to active session
  useEffect(() => {
    if (!activeSessionId) return;
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      const firstUser = transcriptLog.find((m) => m.role === "user");
      const autoTitle = firstUser ? firstUser.text.slice(0, 48) : undefined;
      void updateAevoraSession(activeSessionId, {
        ...(autoTitle ? { title: autoTitle } : {}),
        provider_id: activeProvider?.id ?? null,
        model: selectedModel || null,
        messages: transcriptLog,
      })
        .then((updated) => {
          if (updated) {
            setSessions((prev) =>
              prev.map((s) => (s.session_id === updated.session_id ? updated : s)),
            );
            return;
          }
          if (recoveringSessionIdsRef.current.has(activeSessionId)) return;
          recoveringSessionIdsRef.current.add(activeSessionId);
          void createAevoraSession({
            title: autoTitle || "Aevora Voice Session",
            provider_id: activeProvider?.id ?? null,
            model: selectedModel || null,
          })
            .then((recovered) => {
              if (!recovered) return;
              setSessions((prev) => [
                recovered,
                ...prev.filter((session) => session.session_id !== activeSessionId),
              ]);
              setActiveSessionId(recovered.session_id);
            })
            .catch(() => {})
            .finally(() => recoveringSessionIdsRef.current.delete(activeSessionId));
        })
        .catch(() => {});
    }, 500);
    return () => {
      if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    };
  }, [activeProvider?.id, activeSessionId, selectedModel, transcriptLog]);

  useEffect(() => {
    const container = conversationScrollRef.current;
    if (!container || transcriptLog.length === 0) return;
    const isInitialLoad = !didInitialScrollRef.current;
    const countChanged = prevScrollCountRef.current !== transcriptLog.length;
    if (!isInitialLoad && !countChanged) return;
    didInitialScrollRef.current = true;
    prevScrollCountRef.current = transcriptLog.length;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (typeof container.scrollTo === "function") {
      container.scrollTo({
        top: container.scrollHeight,
        behavior: isInitialLoad || reducedMotion ? "instant" : "smooth",
      });
      return;
    }
    // jsdom and other non-layout environments do not implement scrollTo.
    container.scrollTop = container.scrollHeight;
  }, [transcriptLog.length]);

  const visibleTranscriptLog = useMemo(
    () =>
      transcriptLog.length > revealedHistoryCount
        ? transcriptLog.slice(-revealedHistoryCount)
        : transcriptLog,
    [revealedHistoryCount, transcriptLog],
  );

  const revealTranscriptMessage = useCallback(
    (messageId: string) => {
      const messageIndex = transcriptLog.findIndex((entry) => entry.id === messageId);
      if (messageIndex < 0) return;
      const requiredCount = transcriptLog.length - messageIndex;
      setRevealedHistoryCount((current) => Math.max(current, requiredCount));
    },
    [transcriptLog],
  );

  const handleNewSession = useCallback(async () => {
    const created = await createAevoraSession({
      title: "New Aevora Session",
      provider_id: activeProvider?.id ?? null,
      model: selectedModel || null,
    });
    if (created) {
      setSessions((prev) => [created, ...prev]);
      setActiveSessionId(created.session_id);
      ctx?.clearTranscriptLog();
    }
  }, [activeProvider?.id, ctx, selectedModel]);

  const handleSelectSession = useCallback(
    (session: AevoraSession) => {
      setActiveSessionId(session.session_id);
      ctx?.loadTranscriptLog(session.messages ?? []);
    },
    [ctx],
  );

  const handleTogglePin = useCallback(async (session: AevoraSession) => {
    const updated = await updateAevoraSession(session.session_id, {
      pinned: !session.pinned,
    });
    if (updated) {
      setSessions((prev) => prev.map((s) => (s.session_id === updated.session_id ? updated : s)));
    }
  }, []);

  const handleDeleteSession = useCallback(
    async (sessionId: string) => {
      if (await deleteAevoraSession(sessionId)) {
        setSessions((prev) => {
          const next = prev.filter((s) => s.session_id !== sessionId);
          if (activeSessionId === sessionId) {
            const fallback = next[0] ?? null;
            setActiveSessionId(fallback?.session_id ?? null);
            ctx?.loadTranscriptLog(fallback?.messages ?? []);
          }
          return next;
        });
      }
    },
    [activeSessionId, ctx],
  );

  const handleSendText = (event: React.FormEvent) => {
    event.preventDefault();
    if (!ctx || !draftText.trim()) return;
    ctx.sendLiveText(draftText);
    setDraftText("");
  };

  const handleCopyEntry = async (entry: AevoraTranscriptEntry) => {
    try {
      await navigator.clipboard.writeText(entry.text);
      setCopiedId(entry.id);
      window.setTimeout(() => setCopiedId(null), 1200);
    } catch {
      // Ignore clipboard permission errors.
    }
  };

  return (
    <div className={`${styles.workspace} flex h-full min-h-0 w-full flex-col overflow-hidden`}>
      {/* Top Workspace Header */}
      <header className="relative z-30 flex shrink-0 flex-wrap items-center justify-between gap-2 px-3.5 py-2.5">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setLeftOpen((open) => !open)}
            title={leftOpen ? "Hide sessions sidebar" : "Show sessions sidebar"}
            aria-label={leftOpen ? "Hide sessions sidebar" : "Show sessions sidebar"}
            aria-pressed={leftOpen}
            className="text-muted-foreground hover:text-foreground hover:bg-background/40 inline-flex h-8 w-8 items-center justify-center rounded-lg transition"
          >
            <PanelLeft size={15} />
          </button>
          <div className="flex items-center gap-2">
            <Image
              src="/aevora/logo.png"
              alt=""
              width={24}
              height={24}
              className="aevora-nav-orb shrink-0 object-contain"
            />
            <h1 className="text-foreground text-sm font-bold">Aevora</h1>
            {activeSessionId ? (
              <span className="border-glass-border bg-background/70 text-muted-foreground hidden rounded-full border px-2 py-0.5 font-mono text-[10px] sm:inline">
                session · {activeSessionId.slice(0, 8)}
              </span>
            ) : null}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Link
            href="/dashboard/settings/providers?tab=voice"
            className="border-glass-border bg-background/70 text-muted-foreground hover:text-foreground inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition"
          >
            <Settings2 size={13} />
            <span className="hidden md:inline">Providers</span>
          </Link>
          <button
            type="button"
            onClick={() => {
              if (rightOpen && rightTab === "browser") {
                setRightOpen(false);
              } else {
                setRightTab("browser");
                setRightOpen(true);
              }
            }}
            title="Sandbox browser"
            aria-label="Toggle sandbox browser right panel"
            aria-pressed={rightOpen && rightTab === "browser"}
            className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition ${
              rightOpen && rightTab === "browser"
                ? "bg-emerald-500/15 text-emerald-600 hover:text-emerald-700 dark:text-emerald-300 dark:hover:text-emerald-200"
                : "text-muted-foreground hover:text-foreground hover:bg-background/40"
            }`}
          >
            <Globe size={15} />
          </button>
          <button
            type="button"
            onClick={() => setRightOpen((open) => !open)}
            title={rightOpen ? "Hide right workspace pane" : "Show right workspace pane"}
            aria-label={rightOpen ? "Hide right workspace pane" : "Show right workspace pane"}
            aria-pressed={rightOpen}
            className="text-muted-foreground hover:text-foreground hover:bg-background/40 inline-flex h-8 w-8 items-center justify-center rounded-lg transition"
          >
            <PanelRight size={15} />
          </button>
        </div>
      </header>

      {/* 3-Pane Body */}
      <div
        ref={workspaceBodyRef}
        className={`flex min-h-0 flex-1 gap-2 overflow-hidden p-2 ${isResizingRightPane ? "cursor-col-resize select-none" : ""}`}
      >
        {/* Left: Sessions */}
        <AnimatePresence initial={false}>
          {leftOpen ? (
            <motion.div
              key="aevora-sessions-sidebar"
              initial={{ width: 0, opacity: 0, x: reduceMotion ? 0 : -12 }}
              animate={{ width: 256, opacity: 1, x: 0 }}
              exit={{ width: 0, opacity: 0, x: reduceMotion ? 0 : -12 }}
              transition={{ duration: paneMotionDuration, ease: [0.22, 1, 0.36, 1] }}
              className="h-full shrink-0 overflow-hidden"
            >
              <AevoraSessionsSidebar
                sessions={sessions}
                activeSessionId={activeSessionId}
                onSelectSession={handleSelectSession}
                onNewSession={() => void handleNewSession()}
                onTogglePin={(s) => void handleTogglePin(s)}
                onDeleteSession={(id) => void handleDeleteSession(id)}
              />
            </motion.div>
          ) : null}
        </AnimatePresence>

        {/* Middle: Conversation Thread + Transparent Bottom Voice Orb & Composer */}
        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
          {/* Clip without making this wrapper scrollable; only the transcript should scroll. */}
          <div className="relative min-h-0 flex-1 overflow-clip">
            <div
              ref={conversationScrollRef}
              data-testid="aevora-conversation-scroll"
              className="scrollbar-hide h-full space-y-5 overflow-y-auto px-4 py-5 pr-12 sm:px-8 sm:pr-16"
            >
              {transcriptLog.length === 0 ? (
                <div className="mx-auto flex max-w-xl flex-col items-center justify-center py-8 text-center">
                  <p className="text-foreground text-base font-bold">Welcome to Aevora Workspace</p>
                  <p className="text-muted-foreground mt-1.5 text-xs leading-relaxed">
                    Speak naturally in full duplex or type below. Aevora can search the web, read
                    URLs, analyze your workspace documents, run connected MCP tools (Gmail, GitHub),
                    and save files into her own right-hand workspace.
                  </p>
                  <div className="mt-4 flex flex-wrap justify-center gap-2">
                    {[
                      "Check my latest emails",
                      "List my workspace documents",
                      "Check my GitHub notifications",
                      "Create a comparison.csv in my workspace",
                    ].map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        disabled={!micEnabled}
                        onClick={() => ctx?.sendLiveText(prompt)}
                        className="border-glass-border bg-surface-1/80 text-foreground rounded-full border px-3 py-1.5 text-[11px] font-medium transition hover:border-emerald-500/60 disabled:cursor-not-allowed disabled:opacity-75"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="mx-auto max-w-3xl space-y-5">
                  {transcriptLog.length > visibleTranscriptLog.length ? (
                    <div className="border-glass-border bg-surface-1/75 flex items-center justify-between gap-3 rounded-2xl border px-4 py-2 text-xs">
                      <span className="text-muted-foreground">
                        Showing the most recent {visibleTranscriptLog.length} of{" "}
                        {transcriptLog.length} messages. Older messages stay available.
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setRevealedHistoryCount((c) =>
                            Math.min(transcriptLog.length, c + AEVORA_HISTORY_REVEAL_BATCH),
                          )
                        }
                        className="font-semibold text-emerald-700 hover:text-emerald-600 dark:text-emerald-300 dark:hover:text-emerald-200"
                      >
                        Show older messages
                      </button>
                    </div>
                  ) : null}
                  <AnimatePresence initial={false}>
                    {visibleTranscriptLog.map((entry) => (
                      <motion.div
                        key={entry.id}
                        data-message-id={entry.id}
                        initial={{ opacity: 0, y: reduceMotion ? 0 : 10 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: reduceMotion ? 0 : -6 }}
                        transition={{ duration: reduceMotion ? 0 : 0.2, ease: [0.22, 1, 0.36, 1] }}
                        className={`flex flex-col ${
                          entry.role === "user" ? "items-end" : "items-start"
                        }`}
                      >
                        {entry.role === "assistant" ? (
                          <div className="w-full space-y-2">
                            <div className="flex items-center gap-2">
                              <Image
                                src="/aevora/logo.png"
                                alt={AEVORA_IDENTITY_NAME}
                                width={20}
                                height={20}
                                className="aevora-nav-orb h-5 w-5 shrink-0 object-contain"
                              />
                              <span className="text-foreground text-xs font-bold">
                                {AEVORA_IDENTITY_NAME}
                              </span>
                              <span className="text-muted-foreground text-[10px]">
                                {entry.timestamp}
                              </span>
                            </div>

                            <RunActivity entry={entry} />

                            {/* Per-Message Voice Metrics & Actions Bar */}
                            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 pl-7">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {entry.metrics?.ttfaMs ? (
                                  <span className="border-glass-border bg-surface-1/70 text-muted-foreground rounded-md border px-2 py-0.5 font-mono text-[10px]">
                                    TTFA {(entry.metrics.ttfaMs / 1000).toFixed(2)}s
                                  </span>
                                ) : null}
                                {entry.metrics?.audioChunks ? (
                                  <span className="border-glass-border bg-surface-1/70 text-muted-foreground rounded-md border px-2 py-0.5 font-mono text-[10px]">
                                    {entry.metrics.audioChunks} chunks
                                  </span>
                                ) : null}
                                {entry.metrics?.estTokens ? (
                                  <span className="border-glass-border bg-surface-1/70 text-muted-foreground rounded-md border px-2 py-0.5 font-mono text-[10px]">
                                    ~{entry.metrics.estTokens} tok
                                  </span>
                                ) : null}
                                {typeof entry.metrics?.sttMs === "number" ||
                                typeof entry.metrics?.llmFirstMs === "number" ||
                                typeof entry.metrics?.ttsFirstMs === "number" ? (
                                  <span
                                    title={`Pipeline latency breakdown (total ${entry.metrics?.totalMs ?? "—"}ms)`}
                                    className="border-glass-border bg-surface-1/70 text-muted-foreground rounded-md border px-2 py-0.5 font-mono text-[10px]"
                                  >
                                    {[
                                      typeof entry.metrics?.sttMs === "number"
                                        ? `STT ${entry.metrics.sttMs}ms`
                                        : null,
                                      typeof entry.metrics?.llmFirstMs === "number"
                                        ? `LLM ${entry.metrics.llmFirstMs}ms`
                                        : null,
                                      typeof entry.metrics?.ttsFirstMs === "number"
                                        ? `TTS ${entry.metrics.ttsFirstMs}ms`
                                        : null,
                                    ]
                                      .filter(Boolean)
                                      .join(" · ")}
                                  </span>
                                ) : null}
                                <MessageSources
                                  collection={sourceCollections.get(entry.id)}
                                  onOpen={(sourceId) => openSources(entry.id, sourceId)}
                                />
                              </div>

                              <div className="border-glass-border bg-surface-1/60 flex items-center gap-0.5 rounded-xl border px-1.5 py-0.5">
                                <button
                                  type="button"
                                  onClick={() => ctx?.setEntryFeedback(entry.id, "up")}
                                  title="Helpful"
                                  className={`rounded-lg p-1.5 transition ${
                                    entry.feedback === "up"
                                      ? "text-emerald-500"
                                      : "text-muted-foreground hover:text-foreground"
                                  }`}
                                >
                                  <ThumbsUp size={13} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => ctx?.setEntryFeedback(entry.id, "down")}
                                  title="Not helpful"
                                  className={`rounded-lg p-1.5 transition ${
                                    entry.feedback === "down"
                                      ? "text-rose-500"
                                      : "text-muted-foreground hover:text-foreground"
                                  }`}
                                >
                                  <ThumbsDown size={13} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => ctx?.toggleEntryFlag(entry.id)}
                                  title="Flag response"
                                  className={`rounded-lg p-1.5 transition ${
                                    entry.flagged
                                      ? "text-amber-500"
                                      : "text-muted-foreground hover:text-foreground"
                                  }`}
                                >
                                  <Flag size={13} />
                                </button>
                                <span className="bg-border mx-0.5 h-3.5 w-px" />
                                <button
                                  type="button"
                                  onClick={() => void handleCopyEntry(entry)}
                                  title="Copy"
                                  className="text-muted-foreground hover:text-foreground rounded-lg p-1.5 transition"
                                >
                                  {copiedId === entry.id ? (
                                    <Check size={13} className="text-emerald-500" />
                                  ) : (
                                    <Copy size={13} />
                                  )}
                                </button>
                                <PinMessageButton
                                  surface="aevora"
                                  conversationId={activeSessionId}
                                  messageId={entry.id}
                                  excerpt={entry.text}
                                  compact
                                  className="text-muted-foreground hover:text-foreground rounded-lg p-1.5 transition"
                                />
                                <button
                                  type="button"
                                  onClick={() => void ctx?.speakText(entry.text)}
                                  title="Replay audio"
                                  className="text-muted-foreground hover:text-foreground rounded-lg p-1.5 transition"
                                >
                                  <Volume2 size={13} />
                                </button>
                              </div>
                            </div>
                          </div>
                        ) : (
                          <div className="max-w-[78%] space-y-1 text-right">
                            <div className="bg-surface-1 border-glass-border text-foreground rounded-2xl border px-4 py-2.5 text-sm leading-relaxed">
                              {entry.text}
                            </div>
                            <span className="text-muted-foreground px-1 text-[10px]">
                              You · {entry.timestamp}
                            </span>
                          </div>
                        )}
                      </motion.div>
                    ))}
                  </AnimatePresence>
                </div>
              )}
            </div>
            <ConversationTracker
              messages={transcriptLog}
              scrollContainerRef={conversationScrollRef}
              renderedMessageCount={visibleTranscriptLog.length}
              onRevealMessage={revealTranscriptMessage}
            />
          </div>

          {/* Bottom: Transparent Floating Voice Orb + Sleek Composer with In-Built Model Picker */}
          <div className="border-border/60 relative z-30 shrink-0 border-t px-4 pt-2 pb-4 sm:px-8">
            <div className="mx-auto flex max-w-3xl flex-col items-center">
              {/* Interactive Transparent Orb (click to start with shockwave / stop with back-wave) */}
              <div className="w-full max-w-[260px]">
                <VoiceOrbView
                  state={ctx?.voiceModeActive ? orbState : "disconnected"}
                  input={inputBands}
                  output={outputBands}
                  theme={themeBands}
                  intensity={orbSettings?.intensity ?? 1.2}
                  particles={Math.min(orbSettings?.particles ?? 6000, 4200)}
                  adaptiveQuality={orbSettings?.adaptiveQuality ?? true}
                  reducedMotion={orbSettings?.reducedMotion ?? false}
                  height={156}
                  waveTrigger={orbWave}
                  onClick={handleOrbClick}
                  title={
                    micEnabled
                      ? "Click orb to stop live voice"
                      : canStartVoice
                        ? "Click orb to start live voice"
                        : "Configure voice mode to start"
                  }
                />
              </div>

              <div className="mb-2 flex flex-wrap items-center justify-center gap-2 text-center">
                <span className="text-muted-foreground text-[11px] font-semibold">
                  {ctx?.voiceModeActive
                    ? micEnabled && micMuted
                      ? `${STATE_LABELS[orbState]} · Mic muted (Aevora uninterrupted)`
                      : micEnabled && ctx?.wakeWordEnabled && ctx?.wakeWordSupported
                        ? wakeGateOpen
                          ? `${STATE_LABELS[orbState]} · Wake Word Active`
                          : 'Wake Word Armed · Say "Hey Aevora"'
                        : STATE_LABELS[orbState]
                    : ctx?.activeProvider
                      ? "Disconnected · Ready for live voice"
                      : "Disconnected · Connect a Voice API"}
                </span>
                {ctx?.voiceError ? (
                  <span className="text-[11px] font-semibold text-rose-600 dark:text-rose-300">
                    {ctx.voiceError}
                  </span>
                ) : null}
              </div>

              {/* Sleek Slide-Up Composer Pill / Collapsed ^ Arrow Dock */}
              <AnimatePresence initial={false}>
                {composerOpen ? (
                  <motion.div
                    key="aevora-composer-expanded"
                    initial={reduceMotion ? { opacity: 1 } : { opacity: 0, height: 0, y: 14 }}
                    animate={{ opacity: 1, height: "auto", y: 0 }}
                    exit={reduceMotion ? { opacity: 0 } : { opacity: 0, height: 0, y: 10 }}
                    transition={
                      reduceMotion
                        ? { duration: 0 }
                        : { duration: 0.28, ease: [0.22, 1, 0.36, 1] }
                    }
                    onAnimationStart={() => setIsComposerAnimating(true)}
                    onAnimationComplete={() => setIsComposerAnimating(false)}
                    className={`w-full ${isComposerAnimating ? "overflow-hidden" : "overflow-visible"}`}
                  >
                    <form
                      onSubmit={handleSendText}
                      className="border-glass-border bg-surface-1/90 relative flex w-full flex-col gap-2 rounded-2xl border p-2.5 shadow-[0_8px_28px_rgba(6,24,18,0.07)] backdrop-blur-md transition-[border-color,box-shadow] focus-within:border-emerald-500/55 focus-within:ring-2 focus-within:ring-emerald-500/15 dark:shadow-[0_12px_36px_rgba(0,0,0,0.45)]"
                    >
                    <div className="flex items-center gap-1.5">
                      <input
                        ref={composerInputRef}
                        type="text"
                        value={draftText}
                        onChange={(e) => setDraftText(e.target.value)}
                        placeholder={
                          micEnabled
                            ? "Type or speak naturally to Aevora…"
                            : "Click the mic to start live voice, or connect a Voice API…"
                        }
                        disabled={!micEnabled}
                        className="text-foreground min-w-0 flex-1 bg-transparent px-2 py-1 text-sm outline-none disabled:opacity-80"
                      />
                      <button
                        type="button"
                        onClick={() => setComposerOpen(false)}
                        aria-label="Hide composer"
                        title="Hide composer (tuck to bottom)"
                        className="text-muted-foreground hover:text-foreground hover:bg-surface-2/80 flex h-7 w-7 shrink-0 items-center justify-center rounded-full transition"
                      >
                        <ChevronDown size={15} />
                      </button>
                    </div>

                <div className="flex items-center justify-between gap-2">
                  {/* Voice mode + model/pipeline picker */}
                  <div className="flex min-w-0 flex-1 items-center gap-1.5">
                    <AevoraModeToggle compact />
                    {ctx && (
                      <button
                        type="button"
                        onClick={() => void ctx.setWakeWordEnabled(!ctx.wakeWordEnabled)}
                        title='Toggle hands-free wake word ("Hey Aevora", "Hi Aevora", "Aevora") — requests microphone permission when enabled'
                        className={`shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium transition ${
                          ctx.wakeWordEnabled
                            ? "border-emerald-600/40 bg-emerald-500/15 text-emerald-900 dark:border-emerald-500/40 dark:text-emerald-300"
                            : "border-border/70 bg-background/50 text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {ctx.wakeWordEnabled ? "Hey Aevora: On" : "Wake Word"}
                      </button>
                    )}
                    {voiceMode === "pipeline" ? (
                      <PipelinePicker variant="popover" />
                    ) : voiceProviders.length > 0 && activeProvider ? (
                      <div ref={modelPickerRef} className="min-w-0 flex-1">
                        <button
                          type="button"
                          aria-label="Select voice model"
                          aria-haspopup="dialog"
                          aria-expanded={modelPickerOpen}
                          onClick={() => {
                            setModelPickerOpen((open) => {
                              if (open) {
                                setModelSearch("");
                              } else {
                                setExpandedProviderId(
                                  activeProvider?.id ?? voiceProviders[0]?.id ?? null,
                                );
                              }
                              return !open;
                            });
                          }}
                          className="border-glass-border bg-surface-2 text-foreground hover:text-foreground flex h-8 w-full max-w-[15rem] min-w-0 items-center justify-between gap-1.5 rounded-full border px-3 font-mono text-[11px] transition-colors"
                        >
                          <span className="min-w-0 truncate">
                            {loadingModels
                              ? "Loading models…"
                              : selectedVoiceModel?.display_name || selectedModel || "Select model"}
                          </span>
                          <ChevronDown
                            size={12}
                            aria-hidden="true"
                            className={`transition-transform duration-200 ${modelPickerOpen ? "rotate-180" : ""}`}
                          />
                        </button>

                        <AnimatePresence initial={false}>
                          {modelPickerOpen ? (
                            <motion.div
                              role="dialog"
                              aria-label="Select voice model"
                              aria-busy={providerModelGroups.some((group) => group.loading)}
                              initial={
                                reduceMotion ? { opacity: 1 } : { opacity: 0, y: 8, scale: 0.985 }
                              }
                              animate={{ opacity: 1, y: 0, scale: 1 }}
                              exit={
                                reduceMotion ? { opacity: 0 } : { opacity: 0, y: 5, scale: 0.985 }
                              }
                              transition={{
                                duration: reduceMotion ? 0 : 0.18,
                                ease: [0.22, 1, 0.36, 1],
                              }}
                              style={{ transformOrigin: "bottom right" }}
                              className="deepspace-model-menu absolute right-0 bottom-full left-0 z-[100] mb-2 flex h-[min(22rem,calc(100dvh-2rem))] flex-col overflow-hidden rounded-xl border p-1 sm:left-auto sm:w-[min(30rem,100%)]"
                            >
                              <div className="deepspace-model-menu-search-shell sticky top-0 z-10 flex gap-1 p-1">
                                <input
                                  type="search"
                                  value={modelSearch}
                                  onChange={(event) => {
                                    setModelSearch(event.target.value);
                                  }}
                                  autoFocus
                                  placeholder="Search voice models..."
                                  aria-label="Search voice models"
                                  className="deepspace-model-menu-search h-8 min-w-0 flex-1 rounded-md border px-2.5 text-xs outline-none"
                                />
                                <button
                                  type="button"
                                  aria-label={`Refresh models for ${activeProvider.display_name}`}
                                  title="Refresh this provider’s available voice models"
                                  disabled={refreshingModelProviderId !== null}
                                  onClick={() => void refreshActiveModelCatalog()}
                                  className="deepspace-model-menu-refresh flex h-8 w-8 shrink-0 items-center justify-center rounded-md border disabled:opacity-50"
                                >
                                  <RefreshCw
                                    size={13}
                                    aria-hidden="true"
                                    className={refreshingModelProviderId ? "animate-spin" : ""}
                                  />
                                </button>
                              </div>
                              {modelCatalogNotice ? (
                                <p role="status" className="text-muted-foreground px-2 py-1 text-[10px]">
                                  {modelCatalogNotice}
                                </p>
                              ) : null}
                              {hasVisibleVoiceModels ? (
                                <div className="deepspace-model-menu-list min-h-0 flex-1 overflow-y-auto p-1">
                                  {providerModelGroups.map((group) => {
                                    if (
                                      normalizedModelSearch &&
                                      group.models.length === 0 &&
                                      !group.loading
                                    ) {
                                      return null;
                                    }
                                    const { provider } = group;
                                    const expanded =
                                      expandedProviderId === provider.id ||
                                      Boolean(normalizedModelSearch);
                                    const modelGroupId = `aevora-voice-models-${provider.id.replace(/[^a-zA-Z0-9_-]/g, "-")}`;

                                    return (
                                      <section
                                        key={provider.id}
                                        className="deepspace-model-provider-group"
                                      >
                                        <button
                                          type="button"
                                          aria-expanded={expanded}
                                          aria-controls={modelGroupId}
                                          onClick={() => {
                                            setModelSearch("");
                                            setExpandedProviderId((current) =>
                                              current === provider.id ? null : provider.id,
                                            );
                                          }}
                                          className="deepspace-model-provider-heading flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left"
                                        >
                                          <span
                                            aria-hidden="true"
                                            className="deepspace-model-provider-mark flex h-7 w-7 shrink-0 items-center justify-center"
                                          >
                                            <Logo
                                              providerType={provider.provider_type}
                                              size={22}
                                            />
                                          </span>
                                          <span className="flex min-w-0 flex-1 flex-col">
                                            <span className="deepspace-model-provider-name truncate text-xs font-semibold">
                                              {provider.display_name}
                                            </span>
                                            <span className="deepspace-model-provider-type truncate text-[9px] tracking-wide uppercase">
                                              {provider.provider_type.replaceAll("_", " ")}
                                            </span>
                                          </span>
                                          <span className="deepspace-model-provider-count shrink-0 text-[10px] tabular-nums">
                                            {group.loading ? "…" : group.models.length}
                                          </span>
                                          <ChevronDown
                                            size={12}
                                            aria-hidden="true"
                                            className={`deepspace-model-provider-chevron shrink-0 transition-transform duration-150 ${expanded ? "rotate-180" : ""}`}
                                          />
                                        </button>
                                        <AnimatePresence initial={false}>
                                          {expanded ? (
                                            <motion.div
                                              id={modelGroupId}
                                              role="group"
                                              aria-label={`${provider.display_name} voice models`}
                                              initial={
                                                reduceMotion
                                                  ? { opacity: 1 }
                                                  : { height: 0, opacity: 0 }
                                              }
                                              animate={{ height: "auto", opacity: 1 }}
                                              exit={
                                                reduceMotion
                                                  ? { opacity: 0 }
                                                  : { height: 0, opacity: 0 }
                                              }
                                              transition={{
                                                duration: reduceMotion ? 0 : 0.16,
                                                ease: [0.22, 1, 0.36, 1],
                                              }}
                                              className="deepspace-model-provider-models space-y-0.5 overflow-hidden pb-1 pl-2"
                                            >
                                              {group.loading ? (
                                                <p className="text-muted-foreground px-2.5 py-2 text-xs">
                                                  Loading {provider.display_name} models…
                                                </p>
                                              ) : group.models.length > 0 ? (
                                                group.models.map((model) => {
                                                  const selected =
                                                    provider.id === activeProvider?.id &&
                                                    model.model_name === selectedModel;
                                                  return (
                                                    <button
                                                      key={model.model_name}
                                                      type="button"
                                                      onClick={() => {
                                                        if (
                                                          ctx?.micEnabled &&
                                                          (provider.id !== activeProvider?.id ||
                                                            model.model_name !== selectedModel)
                                                        ) {
                                                          ctx.closeAssistant();
                                                        }
                                                        ctx?.setSelectedProviderId(provider.id);
                                                        ctx?.setSelectedModel(model.model_name);
                                                        setModelPickerOpen(false);
                                                        setModelSearch("");
                                                      }}
                                                      className={`deepspace-model-menu-option flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-all ${
                                                        selected
                                                          ? "deepspace-model-menu-option--selected font-medium"
                                                          : ""
                                                      }`}
                                                    >
                                                      <span className="deepspace-model-menu-name min-w-0 truncate">
                                                        {model.display_name || model.model_name}
                                                      </span>
                                                      {selected ? (
                                                        <Check
                                                          size={12}
                                                          aria-hidden="true"
                                                          className="deepspace-model-menu-check ml-2 shrink-0"
                                                        />
                                                      ) : null}
                                                    </button>
                                                  );
                                                })
                                              ) : (
                                                <p className="deepspace-model-menu-empty px-2.5 py-2 text-xs italic">
                                                  No voice models found
                                                </p>
                                              )}
                                            </motion.div>
                                          ) : null}
                                        </AnimatePresence>
                                      </section>
                                    );
                                  })}
                                </div>
                              ) : (
                                <div className="deepspace-model-menu-empty px-2.5 py-3 text-xs italic">
                                  {voiceProviders.some((provider) =>
                                    provider.id === activeProvider?.id
                                      ? loadingModels
                                      : loadingProviderModelIds.includes(provider.id),
                                  )
                                    ? "Loading voice models…"
                                    : voiceModelOptions.length
                                      ? "No matching voice models"
                                      : "No voice models found"}
                                </div>
                              )}
                            </motion.div>
                          ) : null}
                        </AnimatePresence>
                      </div>
                    ) : (
                      <Link
                        href="/dashboard/settings/providers?tab=voice"
                        className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-700 dark:text-amber-200"
                      >
                        Connect Gemini Live, OpenAI Live, or Cartesia
                      </Link>
                    )}
                  </div>

                  {/* Single Live/Stop Toggle, Input Mute & Send */}
                  <div className="flex shrink-0 items-center gap-1.5">
                    {micEnabled ? (
                      <button
                        type="button"
                        onClick={() => ctx?.toggleMicMute?.()}
                        aria-pressed={micMuted}
                        aria-label={micMuted ? "Unmute input microphone" : "Mute input microphone"}
                        title={
                          micMuted
                            ? "Unmute your microphone"
                            : "Mute your microphone (Aevora keeps speaking uninterrupted)"
                        }
                        className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-2.5 text-[11px] font-semibold transition ${
                          micMuted
                            ? "border-amber-600/45 bg-amber-500/15 text-amber-900 shadow-[0_0_12px_rgba(245,158,11,0.16)] hover:bg-amber-500/25 dark:border-amber-500/50 dark:text-amber-200 dark:shadow-[0_0_12px_rgba(245,158,11,0.2)]"
                            : "border-glass-border bg-background/80 text-foreground hover:border-amber-600/45 dark:hover:border-amber-500/45"
                        }`}
                      >
                        {micMuted ? <MicOff size={13} /> : <Mic size={13} />}
                        <span>{micMuted ? "Muted" : "Mute"}</span>
                      </button>
                    ) : null}
                    <button
                      type="button"
                      onClick={() => {
                        if (micEnabled) {
                          setOrbWave({ id: Date.now(), dir: -1 });
                          ctx?.closeAssistant();
                        } else {
                          setOrbWave({ id: Date.now(), dir: 1 });
                          void ctx?.toggleMic();
                        }
                      }}
                      disabled={!micEnabled && !canStartVoice}
                      aria-label={
                        voiceMode === "pipeline" && !pipelineReady
                          ? "Configure Ears (STT), Brain (LLM), and Voice (TTS) to start"
                          : liveVoiceUnavailable
                            ? "Selected voice model is speech output only"
                            : micEnabled
                              ? "Stop live voice"
                              : "Start Live Voice"
                      }
                      title={
                        voiceMode === "pipeline" && !pipelineReady
                          ? "Configure pipeline models to start live voice."
                          : liveVoiceUnavailable
                            ? "This model provides speech output only. Choose a Gemini Live or OpenAI Realtime model for live conversation."
                            : micEnabled
                              ? "Click to stop live voice"
                              : "Start Live Voice"
                      }
                      className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[11px] font-semibold transition disabled:cursor-not-allowed disabled:opacity-55 ${
                        micEnabled
                          ? "border-emerald-500 bg-emerald-600 text-white shadow-[0_0_16px_rgba(16,185,129,0.35)] hover:bg-emerald-500"
                          : "border-glass-border bg-background/80 text-foreground hover:border-emerald-500/50"
                      }`}
                    >
                      {micEnabled ? <Mic size={13} /> : <MicOff size={13} />}
                      <span>
                        {micEnabled
                          ? "Live"
                          : liveVoiceUnavailable
                            ? "TTS Only"
                            : "Start Live"}
                      </span>
                    </button>
                    <button
                      type="submit"
                      disabled={!micEnabled || !draftText.trim()}
                      aria-label="Send to Aevora"
                      className="disabled:bg-surface-2 disabled:text-muted-foreground flex h-8 w-8 items-center justify-center rounded-full bg-emerald-700 text-white transition hover:bg-emerald-600 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      <Send size={13} />
                    </button>
                  </div>
                </div>
                    </form>
                  </motion.div>
                ) : (
                  <motion.div
                    key="aevora-composer-collapsed"
                    initial={reduceMotion ? { opacity: 1 } : { opacity: 0, height: 0, y: 10 }}
                    animate={{ opacity: 1, height: "auto", y: 0 }}
                    exit={reduceMotion ? { opacity: 0 } : { opacity: 0, height: 0, y: 8 }}
                    transition={
                      reduceMotion
                        ? { duration: 0 }
                        : { duration: 0.24, ease: [0.22, 1, 0.36, 1] }
                    }
                    className="flex w-full items-center justify-center gap-2 overflow-hidden pt-1"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setComposerOpen(true);
                        window.requestAnimationFrame(() => composerInputRef.current?.focus());
                      }}
                      aria-label="Show composer"
                      title="Show composer (ArrowUp)"
                      className="border-glass-border bg-surface-1/90 text-foreground inline-flex h-9 items-center gap-2 rounded-full border px-3.5 text-xs font-medium shadow-[0_8px_24px_rgba(6,24,18,0.12)] backdrop-blur-md transition hover:border-emerald-500/45 hover:bg-surface-1 dark:shadow-[0_12px_32px_rgba(0,0,0,0.45)]"
                    >
                      <ChevronUp size={15} className="text-emerald-500" />
                      <span>Show composer</span>
                      <kbd className="border-glass-border bg-background/70 text-muted-foreground rounded px-1.5 py-0.5 font-mono text-[10px]">
                        ↑
                      </kbd>
                    </button>

                    {micEnabled ? (
                      <button
                        type="button"
                        onClick={() => ctx?.toggleMicMute?.()}
                        aria-pressed={micMuted}
                        aria-label={micMuted ? "Unmute input microphone" : "Mute input microphone"}
                        title={
                          micMuted
                            ? "Unmute your microphone"
                            : "Mute your microphone (Aevora keeps speaking uninterrupted)"
                        }
                        className={`inline-flex h-9 items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition ${
                          micMuted
                            ? "border-amber-600/45 bg-amber-500/15 text-amber-900 shadow-[0_0_12px_rgba(245,158,11,0.16)] hover:bg-amber-500/25 dark:border-amber-500/50 dark:text-amber-200 dark:shadow-[0_0_12px_rgba(245,158,11,0.2)]"
                            : "border-glass-border bg-surface-1/90 text-foreground hover:border-amber-600/45 dark:hover:border-amber-500/45"
                        }`}
                      >
                        {micMuted ? <MicOff size={13} /> : <Mic size={13} />}
                        <span>{micMuted ? "Muted" : "Mute"}</span>
                      </button>
                    ) : null}

                    <button
                      type="button"
                      onClick={() => {
                        if (micEnabled) {
                          setOrbWave({ id: Date.now(), dir: -1 });
                          ctx?.closeAssistant();
                        } else {
                          setOrbWave({ id: Date.now(), dir: 1 });
                          void ctx?.toggleMic();
                        }
                      }}
                      disabled={!micEnabled && !canStartVoice}
                      aria-label={
                        voiceMode === "pipeline" && !pipelineReady
                          ? "Configure Ears (STT), Brain (LLM), and Voice (TTS) to start"
                          : liveVoiceUnavailable
                            ? "Selected voice model is speech output only"
                            : micEnabled
                              ? "Stop live voice"
                              : "Start Live Voice"
                      }
                      className={`inline-flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-55 ${
                        micEnabled
                          ? "border-emerald-500 bg-emerald-600 text-white shadow-[0_0_16px_rgba(16,185,129,0.35)] hover:bg-emerald-500"
                          : "border-glass-border bg-surface-1/90 text-foreground hover:border-emerald-500/50"
                      }`}
                    >
                      {micEnabled ? <Mic size={13} /> : <MicOff size={13} />}
                      <span>
                        {micEnabled
                          ? "Live"
                          : liveVoiceUnavailable
                            ? "TTS Only"
                            : "Start Live"}
                      </span>
                    </button>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>
        </main>

        {/* Right: Files / States / Settings */}
        <AnimatePresence initial={false}>
          {rightOpen ? (
            <motion.div
              key="aevora-right-workspace"
              initial={{ width: 0, opacity: 0, x: reduceMotion ? 0 : 12 }}
              animate={{ width: rightPaneWidth + 12, opacity: 1, x: 0 }}
              exit={{ width: 0, opacity: 0, x: reduceMotion ? 0 : 12 }}
              transition={{
                duration: isResizingRightPane ? 0 : paneMotionDuration,
                ease: [0.22, 1, 0.36, 1],
              }}
              className="flex h-full shrink-0 overflow-hidden"
            >
              <div
                role="separator"
                aria-label="Resize Aevora workspace pane"
                aria-orientation="vertical"
                aria-controls="aevora-right-workspace-pane"
                aria-valuemin={256}
                aria-valuemax={maxRightPaneWidth}
                aria-valuenow={Math.round(rightPaneWidth)}
                tabIndex={0}
                onPointerDown={(event) => {
                  event.preventDefault();
                  event.currentTarget.setPointerCapture(event.pointerId);
                  resizePointerIdRef.current = event.pointerId;
                  setIsResizingRightPane(true);
                }}
                onPointerMove={(event) => {
                  if (resizePointerIdRef.current === event.pointerId) {
                    resizeRightPane(event.clientX);
                  }
                }}
                onPointerUp={(event) => {
                  if (resizePointerIdRef.current !== event.pointerId) return;
                  resizePointerIdRef.current = null;
                  setIsResizingRightPane(false);
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                    event.currentTarget.releasePointerCapture(event.pointerId);
                  }
                }}
                onPointerCancel={() => {
                  resizePointerIdRef.current = null;
                  setIsResizingRightPane(false);
                }}
                onLostPointerCapture={() => {
                  resizePointerIdRef.current = null;
                  setIsResizingRightPane(false);
                }}
                onKeyDown={(event) => {
                  const step = event.shiftKey ? 64 : 24;
                  if (event.key === "ArrowLeft") {
                    event.preventDefault();
                    setRightPaneWidth((width) =>
                      Math.min(getMaximumRightPaneWidth(), width + step),
                    );
                  } else if (event.key === "ArrowRight") {
                    event.preventDefault();
                    setRightPaneWidth((width) => Math.max(256, width - step));
                  } else if (event.key === "Home") {
                    event.preventDefault();
                    setRightPaneWidth(256);
                  } else if (event.key === "End") {
                    event.preventDefault();
                    setRightPaneWidth(getMaximumRightPaneWidth());
                  }
                }}
                className={`hover:bg-primary/10 focus-visible:outline-primary relative z-10 flex w-3 shrink-0 cursor-col-resize touch-none items-center justify-center rounded-full transition-colors focus-visible:outline focus-visible:outline-2 ${isResizingRightPane ? "bg-primary/10" : ""}`}
              >
                <GripVertical
                  size={13}
                  aria-hidden="true"
                  className={`text-muted-foreground transition-colors ${isResizingRightPane ? "text-primary" : ""}`}
                />
              </div>
              <AevoraRightWorkspacePane
                activeTab={rightTab}
                width={rightPaneWidth}
                onTabChange={setRightTab}
                onClose={() => setRightOpen(false)}
                sources={activeSourceCollection}
                selectedSourceId={selectedSourceId}
              />
            </motion.div>
          ) : null}
        </AnimatePresence>
      </div>
    </div>
  );
}
