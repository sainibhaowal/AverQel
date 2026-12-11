"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Brain, Check, ChevronDown, Ear, RefreshCw, Volume2 } from "lucide-react";
import ProviderLogo from "@/components/providers/ProviderLogo";
import { WaveSpinner } from "@/components/ui/wave-spinner";
import type { ProviderConfig, ProviderModel } from "@/lib/providers-api";
import { refreshProviderModels } from "@/lib/providers-api";
import { useVoiceAssistant } from "@/app/context/VoiceAssistantContext";
import { DEFAULT_VOICE_ORB_SETTINGS, type AevoraVoiceMode } from "../_lib/settings";
import VoicePersonaDropdown from "./VoicePersonaDropdown";

export type PipelineRole = "stt" | "llm" | "tts";

const STT_PROVIDER_TYPES = new Set([
  "local_stt",
  "cartesia",
  "deepgram",
  "groq",
  "openai",
  "openai_live",
  "elevenlabs",
  "lmstudio",
  "ollama",
]);

const TTS_PROVIDER_TYPES = new Set([
  "local_tts",
  "cartesia",
  "elevenlabs",
  "deepgram",
  "groq",
  "openai",
  "openai_live",
  "gemini_live",
  "lmstudio",
  "ollama",
]);

function matchesAny(haystack: string, needles: string[]): boolean {
  return needles.some((needle) => haystack.includes(needle));
}

function matchesAnyToken(haystack: string, tokens: string[]): boolean {
  return tokens.some((token) =>
    new RegExp(`(^|[^a-z0-9])${token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^a-z0-9]|$)`).test(
      haystack,
    ),
  );
}

export function isProviderEligibleForRole(provider: ProviderConfig, role: PipelineRole): boolean {
  const kind = (provider.provider_type || "").toLowerCase();
  if (role === "stt") return STT_PROVIDER_TYPES.has(kind);
  if (role === "tts") return TTS_PROVIDER_TYPES.has(kind);
  return Boolean(provider.supports_chat);
}

export function isModelEligibleForRole(
  provider: ProviderConfig,
  model: ProviderModel,
  role: PipelineRole,
): boolean {
  const name = `${model.model_name} ${model.display_name || ""}`.toLowerCase();
  const modelKind = (model.model_kind || "").toLowerCase();
  const isStt =
    modelKind === "stt" ||
    matchesAny(name, [
      "whisper",
      "ink-whisper",
      "nova-",
      "scribe",
      "transcrib",
      "zipformer",
      "sherpa-onnx",
      "kroko",
      "moonshine",
      "parakeet",
      "fast-conformer",
      "nemo-",
      "nemo_",
    ]) ||
    matchesAnyToken(name, ["stt", "asr", "nemo"]);
  const isTts =
    modelKind === "tts" ||
    matchesAny(name, [
      "tts",
      "sonic",
      "eleven_",
      "aura-",
      "playai",
      "orpheus",
      "kokoro",
      "piper",
      "vits-piper",
      "supertonic",
    ]) ||
    matchesAnyToken(name, ["speech"]);

  if (role === "stt") {
    return isStt;
  }
  if (role === "tts") {
    return isTts;
  }
  // Brain (LLM): exclude pure STT, pure TTS, embeddings, and image/video generators
  if (isStt || isTts) return false;
  if (modelKind === "embedding" || modelKind === "rerank") return false;
  if (matchesAny(name, ["embed", "rerank", "imagen", "veo-", "moderation"])) return false;
  void provider;
  return true;
}

interface ProviderGroup {
  provider: ProviderConfig;
  models: ProviderModel[];
  loading: boolean;
}

function PipelineTileSelector({
  role,
  title,
  badge,
  icon,
  selectedProviderId,
  selectedModel,
  groups,
  searchPlaceholder,
  emptyLabel,
  onSelect,
}: {
  role: PipelineRole;
  title: string;
  badge: string;
  icon: React.ReactNode;
  selectedProviderId: string;
  selectedModel: string;
  groups: ProviderGroup[];
  searchPlaceholder: string;
  emptyLabel: string;
  onSelect: (providerId: string, modelName: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [expandedProviderId, setExpandedProviderId] = useState<string | null>(
    selectedProviderId || null,
  );
  const [refreshingProviderId, setRefreshingProviderId] = useState<string | null>(null);
  const [catalogNotice, setCatalogNotice] = useState("");
  const rootRef = useRef<HTMLDivElement | null>(null);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const normalizedSearch = search.trim().toLowerCase();
  const filteredGroups = useMemo(() => {
    if (!normalizedSearch) return groups;
    return groups.map((group) => {
      const providerMatches = (group.provider.display_name || "")
        .toLowerCase()
        .includes(normalizedSearch);
      return {
        ...group,
        models: providerMatches
          ? group.models
          : group.models.filter((model) =>
              `${model.model_name} ${model.display_name || ""}`
                .toLowerCase()
                .includes(normalizedSearch),
            ),
      };
    });
  }, [groups, normalizedSearch]);

  const activeProvider = groups.find((g) => g.provider.id === selectedProviderId)?.provider ?? null;
  const activeModel =
    groups
      .find((g) => g.provider.id === selectedProviderId)
      ?.models.find((m) => m.model_name === selectedModel) ?? null;
  const catalogProviderId =
    expandedProviderId && expandedProviderId !== "__none__"
      ? expandedProviderId
      : selectedProviderId || groups[0]?.provider.id || "";
  const catalogProvider = groups.find((group) => group.provider.id === catalogProviderId)?.provider;
  const refreshCatalog = async () => {
    if (!catalogProvider || refreshingProviderId) return;
    setRefreshingProviderId(catalogProvider.id);
    setCatalogNotice("");
    try {
      const models = await refreshProviderModels(catalogProvider.id);
      setCatalogNotice(
        `Updated ${catalogProvider.display_name} catalog: ${models.length} ${models.length === 1 ? "model" : "models"} returned.`,
      );
    } catch (error) {
      setCatalogNotice(
        error instanceof Error ? error.message : "Could not refresh this provider’s models.",
      );
    } finally {
      setRefreshingProviderId(null);
    }
  };

  const hasVisibleModels = filteredGroups.length > 0;

  return (
    <div
      ref={rootRef}
      className="border-glass-border bg-surface-1/75 relative rounded-xl border p-3 shadow-xs dark:border-white/10 dark:bg-white/[0.025]"
      data-pipeline-tile={role}
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="bg-surface-2 flex h-6 w-6 items-center justify-center rounded-md text-emerald-700 dark:bg-white/[0.06] dark:text-emerald-300">
            {icon}
          </span>
          <div>
            <p className="text-foreground text-[11px] font-semibold uppercase tracking-[0.06em] dark:text-neutral-200">
              {title}
            </p>
          </div>
        </div>
        <span className="bg-surface-2 text-muted-foreground rounded px-1.5 py-0.5 text-[10px] font-medium dark:bg-white/[0.06] dark:text-neutral-400">
          {badge}
        </span>
      </div>

      <button
        type="button"
        onClick={() => {
          setSearch("");
          setExpandedProviderId(selectedProviderId || groups[0]?.provider.id || "");
          setOpen((current) => !current);
        }}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Select ${title} model`}
        className="border-glass-border bg-surface-2 text-foreground flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-xs transition hover:border-emerald-500/40 dark:border-white/10 dark:bg-[#0b1015] dark:text-neutral-100"
      >
        <span className="flex min-w-0 items-center gap-2">
          {activeProvider ? (
            <ProviderLogo providerType={activeProvider.provider_type} size={18} />
          ) : null}
          <span className="truncate font-medium">
            {activeModel?.display_name ||
              selectedModel ||
              (activeProvider ? activeProvider.display_name : emptyLabel)}
          </span>
          {activeProvider ? (
            <span className="truncate text-[11px] text-neutral-400">
              · {activeProvider.display_name}
            </span>
          ) : null}
        </span>
        <ChevronDown
          size={14}
          className={`shrink-0 text-neutral-400 transition-transform ${open ? "rotate-180" : ""}`}
        />
      </button>

      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            role="dialog"
            aria-label={`Select ${title}`}
            initial={reduceMotion ? { opacity: 1 } : { opacity: 0, y: -6, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: -4, scale: 0.985 }}
            transition={{
              duration: reduceMotion ? 0 : 0.16,
              ease: [0.22, 1, 0.36, 1],
            }}
            style={{ transformOrigin: "top center" }}
            className="deepspace-model-menu relative z-50 mt-2 flex max-h-64 w-full flex-col overflow-hidden rounded-xl border p-1"
          >
          <div className="deepspace-model-menu-search-shell sticky top-0 z-10 flex gap-1 p-1">
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              autoFocus
              placeholder={searchPlaceholder}
              aria-label={searchPlaceholder}
              className="deepspace-model-menu-search h-8 min-w-0 flex-1 rounded-md border px-2.5 text-xs outline-none"
            />
            <button
              type="button"
              aria-label={`Refresh ${title} models for ${catalogProvider?.display_name || "provider"}`}
              title="Refresh this provider’s model catalog"
              disabled={!catalogProvider || refreshingProviderId !== null}
              onClick={() => void refreshCatalog()}
              className="deepspace-model-menu-refresh flex h-8 w-8 shrink-0 items-center justify-center rounded-md border disabled:opacity-50"
            >
              {refreshingProviderId ? (
                <WaveSpinner
                  color="emerald"
                  pattern="square2x2"
                  animation="horizontal"
                  size="xs"
                  dotShape="rounded"
                  aria-label="Refreshing models"
                />
              ) : (
                <RefreshCw size={13} aria-hidden="true" />
              )}
            </button>
          </div>
          {catalogNotice ? (
            <p role="status" className="text-muted-foreground px-2 py-1 text-[10px]">
              {catalogNotice}
            </p>
          ) : null}
          {hasVisibleModels ? (
            <div className="deepspace-model-menu-list min-h-0 flex-1 overflow-y-auto p-1">
              {filteredGroups.map((group) => {
                const { provider } = group;
                const activeExpandedId =
                  expandedProviderId === "__none__"
                    ? null
                    : expandedProviderId || selectedProviderId || groups[0]?.provider.id || null;
                const expanded =
                  activeExpandedId === provider.id || Boolean(normalizedSearch);
                return (
                  <section key={provider.id} className="deepspace-model-provider-group">
                    <button
                      type="button"
                      aria-expanded={expanded}
                      onClick={() => {
                        setSearch("");
                        setExpandedProviderId(
                          activeExpandedId === provider.id ? "__none__" : provider.id,
                        );
                      }}
                      className="deepspace-model-provider-heading flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left"
                    >
                      <span className="deepspace-model-provider-mark flex h-7 w-7 shrink-0 items-center justify-center">
                        <ProviderLogo providerType={provider.provider_type} size={20} />
                      </span>
                      <span className="flex min-w-0 flex-1 flex-col">
                        <span className="deepspace-model-provider-name truncate text-xs font-semibold">
                          {provider.display_name}
                        </span>
                        <span className="deepspace-model-provider-type truncate text-[10px] uppercase tracking-[0.04em]">
                          {provider.provider_type.replaceAll("_", " ")}
                        </span>
                      </span>
                      <span className="deepspace-model-provider-count text-[11px]">
                        {group.loading ? "..." : group.models.length}
                      </span>
                      <ChevronDown
                        size={13}
                        className={`deepspace-model-provider-chevron shrink-0 transition-transform ${
                          expanded ? "rotate-180" : ""
                        }`}
                      />
                    </button>
                    <AnimatePresence initial={false}>
                      {expanded ? (
                        <motion.div
                          initial={reduceMotion ? { opacity: 1 } : { opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={reduceMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
                          transition={{
                            duration: reduceMotion ? 0 : 0.16,
                            ease: [0.22, 1, 0.36, 1],
                          }}
                          className="deepspace-model-provider-models mt-1 flex flex-col gap-0.5 overflow-hidden pl-2"
                        >
                          {group.loading ? (
                            <div className="px-2 py-1.5 text-[11px] text-neutral-400">
                              Loading models...
                            </div>
                          ) : group.models.length === 0 ? (
                            <div className="px-2 py-1.5 text-[11px] text-neutral-400">
                              No compatible {role.toUpperCase()} models in this provider catalog.
                              Refresh it or try another provider.
                            </div>
                          ) : (
                            group.models.map((model) => {
                              const isSelected =
                                selectedProviderId === provider.id &&
                                selectedModel === model.model_name;
                              return (
                                <button
                                  key={`${provider.id}:${model.model_name}`}
                                  type="button"
                                  onClick={() => {
                                    onSelect(provider.id, model.model_name);
                                    setOpen(false);
                                  }}
                                  className={`deepspace-model-option flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs ${
                                    isSelected ? "deepspace-model-option-active" : ""
                                  }`}
                                >
                                  <span className="truncate font-medium">
                                    {model.display_name || model.model_name}
                                  </span>
                                  {isSelected ? <Check size={13} className="shrink-0" /> : null}
                                </button>
                              );
                            })
                          )}
                        </motion.div>
                      ) : null}
                    </AnimatePresence>
                  </section>
                );
              })}
            </div>
          ) : (
            <div className="px-3 py-4 text-center text-xs text-neutral-400">{emptyLabel}</div>
          )}
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

export function AevoraModeToggle({ compact = false }: { compact?: boolean }) {
  const ctx = useVoiceAssistant();
  const voiceMode: AevoraVoiceMode = ctx?.voiceMode ?? "native";
  const setVoiceMode = ctx?.setVoiceMode;
  const reduceMotion = useReducedMotion();
  const pillId = useId();
  const pillLayoutId = `aevora-mode-pill-${pillId}`;
  const pillTransition = reduceMotion
    ? { duration: 0 }
    : { type: "spring" as const, stiffness: 520, damping: 36, mass: 0.7 };

  const options: ReadonlyArray<{ value: AevoraVoiceMode; label: string }> = [
    { value: "native", label: compact ? "Native" : "Native Live" },
    { value: "pipeline", label: "Pipeline" },
  ];

  return (
    <div
      role="group"
      aria-label="Aevora voice architecture mode"
      className="border-glass-border bg-surface-2/80 inline-flex shrink-0 items-center rounded-full border p-0.5 text-[11px] dark:border-white/10 dark:bg-[#0b1015]"
    >
      {options.map((option) => {
        const active = voiceMode === option.value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={active}
            onClick={() => setVoiceMode?.(option.value)}
            className={`relative rounded-full px-2.5 py-1 font-medium transition-colors duration-200 ${
              active
                ? "text-white dark:text-emerald-200"
                : "text-muted-foreground hover:text-foreground dark:text-neutral-400 dark:hover:text-neutral-200"
            }`}
          >
            {active ? (
              <motion.span
                layoutId={pillLayoutId}
                transition={pillTransition}
                aria-hidden="true"
                className="absolute inset-0 rounded-full bg-emerald-600 shadow-[0_2px_10px_rgba(16,185,129,0.28)] dark:bg-emerald-500/25"
              />
            ) : null}
            <span className="relative z-10">{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export default function AevoraPipelinePicker({
  variant = "stacked",
}: {
  variant?: "stacked" | "popover";
}) {
  const ctx = useVoiceAssistant();
  const [popoverOpen, setPopoverOpen] = useState(false);
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const reduceMotion = useReducedMotion();

  const allProviders = useMemo(() => ctx?.allProviders ?? [], [ctx?.allProviders]);
  const allModelsByProvider = useMemo(
    () => ctx?.allModelsByProvider ?? {},
    [ctx?.allModelsByProvider],
  );
  const loadingIds = useMemo(
    () => new Set(ctx?.loadingAllProviderModelIds ?? []),
    [ctx?.loadingAllProviderModelIds],
  );
  const pipelineConfig = ctx?.pipelineConfig ??
    DEFAULT_VOICE_ORB_SETTINGS.pipelineConfig ?? {
      sttProviderId: "",
      sttModel: "",
      llmProviderId: "",
      llmModel: "",
      ttsProviderId: "",
      ttsModel: "",
      ttsVoice: "",
    };
  const updatePipelineConfig = ctx?.updatePipelineConfig;
  const pipelineVoiceOptions = ctx?.pipelineVoiceOptions ?? [];

  useEffect(() => {
    if (variant !== "popover" || !popoverOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        setPopoverOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPopoverOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [popoverOpen, variant]);

  const sttGroups = useMemo<ProviderGroup[]>(
    () =>
      allProviders
        .filter((provider) => isProviderEligibleForRole(provider, "stt"))
        .map((provider) => ({
          provider,
          models: (allModelsByProvider[provider.id] ?? []).filter((model) =>
            isModelEligibleForRole(provider, model, "stt"),
          ),
          loading: loadingIds.has(provider.id),
        })),
    [allModelsByProvider, allProviders, loadingIds],
  );

  const llmGroups = useMemo<ProviderGroup[]>(
    () =>
      allProviders
        .filter((provider) => isProviderEligibleForRole(provider, "llm"))
        .map((provider) => ({
          provider,
          models: (allModelsByProvider[provider.id] ?? []).filter((model) =>
            isModelEligibleForRole(provider, model, "llm"),
          ),
          loading: loadingIds.has(provider.id),
        })),
    [allModelsByProvider, allProviders, loadingIds],
  );

  const ttsGroups = useMemo<ProviderGroup[]>(
    () =>
      allProviders
        .filter((provider) => isProviderEligibleForRole(provider, "tts"))
        .map((provider) => ({
          provider,
          models: (allModelsByProvider[provider.id] ?? []).filter((model) =>
            isModelEligibleForRole(provider, model, "tts"),
          ),
          loading: loadingIds.has(provider.id),
        })),
    [allModelsByProvider, allProviders, loadingIds],
  );

  const summaryLabel = useMemo(() => {
    const hasAll =
      Boolean(pipelineConfig.sttModel) &&
      Boolean(pipelineConfig.llmModel) &&
      Boolean(pipelineConfig.ttsModel);
    if (!hasAll) return "Configure pipeline";
    return `${pipelineConfig.sttModel} → ${pipelineConfig.llmModel} → ${pipelineConfig.ttsModel}`;
  }, [pipelineConfig.llmModel, pipelineConfig.sttModel, pipelineConfig.ttsModel]);

  const tiles = (
    <div className="flex flex-col gap-2.5">
      <PipelineTileSelector
        role="stt"
        title="1. Ears (STT)"
        badge="Speech-to-Text"
        icon={<Ear size={14} />}
        selectedProviderId={pipelineConfig.sttProviderId}
        selectedModel={pipelineConfig.sttModel}
        groups={sttGroups}
        searchPlaceholder="Search STT models..."
        emptyLabel="Select STT provider & model"
        onSelect={(providerId, modelName) =>
          updatePipelineConfig?.({ sttProviderId: providerId, sttModel: modelName })
        }
      />

      <PipelineTileSelector
        role="llm"
        title="2. Brain (LLM)"
        badge="Reasoning"
        icon={<Brain size={14} />}
        selectedProviderId={pipelineConfig.llmProviderId}
        selectedModel={pipelineConfig.llmModel}
        groups={llmGroups}
        searchPlaceholder="Search LLM models..."
        emptyLabel="Select LLM provider & model"
        onSelect={(providerId, modelName) =>
          updatePipelineConfig?.({ llmProviderId: providerId, llmModel: modelName })
        }
      />

      <div className="flex flex-col gap-2">
        <PipelineTileSelector
          role="tts"
          title="3. Voice (TTS)"
          badge="Text-to-Speech"
          icon={<Volume2 size={14} />}
          selectedProviderId={pipelineConfig.ttsProviderId}
          selectedModel={pipelineConfig.ttsModel}
          groups={ttsGroups}
          searchPlaceholder="Search TTS models..."
          emptyLabel="Select TTS provider & model"
          onSelect={(providerId, modelName) =>
            updatePipelineConfig?.({ ttsProviderId: providerId, ttsModel: modelName })
          }
        />

        {variant === "popover" && pipelineVoiceOptions.length > 0 ? (
          <div className="border-glass-border bg-background/60 flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs dark:border-white/10 dark:bg-[#0b1015]">
            <span className="text-muted-foreground shrink-0 text-[11px] dark:text-neutral-400">
              Voice persona
            </span>
            <VoicePersonaDropdown
              options={pipelineVoiceOptions}
              value={pipelineConfig.ttsVoice || pipelineVoiceOptions[0]?.id || ""}
              onSelect={(ttsVoice) => updatePipelineConfig?.({ ttsVoice })}
            />
          </div>
        ) : null}
      </div>

      {variant === "stacked" ? (
        <details className="border-glass-border bg-background/60 rounded-xl border px-3 py-2 text-xs dark:border-white/10 dark:bg-white/[0.02]">
          <summary className="text-foreground cursor-pointer select-none font-medium dark:text-neutral-300">
            Backup Failover Providers (Optional)
          </summary>
          <div className="mt-2.5 space-y-2">
            {(
              [
                {
                  label: "Backup STT",
                  groups: sttGroups,
                  value: pipelineConfig.backupSttProviderId || "",
                  onChange: (pid: string, model: string) =>
                    updatePipelineConfig?.({ backupSttProviderId: pid, backupSttModel: model }),
                },
                {
                  label: "Backup LLM",
                  groups: llmGroups,
                  value: pipelineConfig.backupLlmProviderId || "",
                  onChange: (pid: string, model: string) =>
                    updatePipelineConfig?.({ backupLlmProviderId: pid, backupLlmModel: model }),
                },
                {
                  label: "Backup TTS",
                  groups: ttsGroups,
                  value: pipelineConfig.backupTtsProviderId || "",
                  onChange: (pid: string, model: string) =>
                    updatePipelineConfig?.({ backupTtsProviderId: pid, backupTtsModel: model }),
                },
              ] as const
            ).map((row) => (
              <label key={row.label} className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground text-[11px] dark:text-neutral-400">
                  {row.label}
                </span>
                <select
                  aria-label={row.label}
                  value={row.value}
                  onChange={(e) => {
                    const pid = e.target.value;
                    const grp = row.groups.find((g) => g.provider.id === pid);
                    row.onChange(pid, grp?.models[0]?.model_name || "");
                  }}
                  className="border-glass-border bg-surface-2 text-foreground max-w-[11rem] rounded-lg border px-2 py-1 text-[11px] dark:border-white/10 dark:bg-[#0b1015] dark:text-neutral-100"
                >
                  <option value="">None (retry primary)</option>
                  {row.groups.map((grp) => (
                    <option key={grp.provider.id} value={grp.provider.id}>
                      {grp.provider.display_name}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
        </details>
      ) : null}
    </div>
  );

  if (variant === "stacked") {
    const voiceMode = ctx?.voiceMode ?? "native";
    return (
      <section aria-label="Voice mode configuration" className="flex flex-col gap-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-muted-foreground text-[11px] font-semibold uppercase tracking-[0.06em] dark:text-neutral-300">
            Voice Mode
          </span>
          <AevoraModeToggle />
        </div>
        <AnimatePresence mode="wait" initial={false}>
          {voiceMode === "pipeline" ? (
            <motion.div
              key="pipeline-mode-panel"
              initial={reduceMotion ? { opacity: 1 } : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: -4 }}
              transition={{ duration: reduceMotion ? 0 : 0.16, ease: [0.22, 1, 0.36, 1] }}
            >
              {tiles}
            </motion.div>
          ) : (
            <motion.div
              key="native-mode-panel"
              initial={reduceMotion ? { opacity: 1 } : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: -4 }}
              transition={{ duration: reduceMotion ? 0 : 0.16, ease: [0.22, 1, 0.36, 1] }}
              className="border-glass-border bg-background/60 rounded-xl border px-3 py-2.5 text-xs dark:border-white/10 dark:bg-white/[0.025]"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-foreground font-semibold dark:text-neutral-200">
                  Native Live Voice
                </span>
                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                  Direct Duplex
                </span>
              </div>
              <p className="text-muted-foreground mt-1 truncate text-[11px] dark:text-neutral-400">
                {ctx?.activeProvider
                  ? `${ctx.activeProvider.display_name} · ${ctx.selectedModel || "Provider default"}`
                  : "Select a Native Live model in the composer bar."}
              </p>
            </motion.div>
          )}
        </AnimatePresence>
      </section>
    );
  }

  return (
    <div ref={popoverRef} className="relative min-w-0 flex-1">
      <button
        type="button"
        onClick={() => setPopoverOpen((current) => !current)}
        aria-haspopup="dialog"
        aria-expanded={popoverOpen}
        aria-label="Configure cross-platform voice pipeline"
        className="flex h-8 w-full max-w-[16rem] min-w-0 items-center justify-between gap-1.5 rounded-full border border-emerald-600/30 bg-emerald-500/10 px-3 text-[11px] font-medium text-emerald-800 transition hover:border-emerald-600/50 dark:border-emerald-400/25 dark:text-emerald-100 dark:hover:border-emerald-400/50"
      >
        <span className="truncate">{summaryLabel}</span>
        <ChevronDown
          size={12}
          className={`shrink-0 transition-transform ${popoverOpen ? "rotate-180" : ""}`}
        />
      </button>

      <AnimatePresence initial={false}>
        {popoverOpen ? (
          <motion.div
            role="dialog"
            aria-label="Cross-platform voice pipeline"
            initial={reduceMotion ? { opacity: 1 } : { opacity: 0, y: 8, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 5, scale: 0.985 }}
            transition={{
              duration: reduceMotion ? 0 : 0.18,
              ease: [0.22, 1, 0.36, 1],
            }}
            style={{ transformOrigin: "bottom left" }}
            className="border-glass-border bg-surface-1 text-foreground absolute bottom-full left-0 z-[110] mb-2 max-h-[min(78vh,36rem)] w-[min(25rem,calc(100vw-2rem))] overflow-y-auto rounded-2xl border p-3 shadow-2xl dark:border-white/15 dark:bg-[#090d12]"
          >
            <div className="mb-2.5 flex items-center justify-between">
              <span className="text-foreground text-xs font-semibold dark:text-neutral-100">
                Cross-Platform Voice Pipeline
              </span>
              <span className="text-[10px] uppercase tracking-[0.06em] text-emerald-700 dark:text-emerald-300">
                STT → LLM → TTS
              </span>
            </div>
            {tiles}
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
