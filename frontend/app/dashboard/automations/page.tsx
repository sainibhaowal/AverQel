"use client";

import {
  useCallback,
  useEffect,
  useState,
} from "react";
import {
  CalendarClock,
  ChevronDown,
  Clock,
  Copy,
  Layout,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  X,
  Zap,
  ExternalLink,
} from "lucide-react";
import Link from "next/link";
import { motion } from "framer-motion";
import toast from "react-hot-toast";
import {
  AutomationCadence,
  AutomationTargetProduct,
  Automation,
  AutomationCreateInput,
  AutomationEventFilter,
  AutomationEventFilterRule,
  automationTargetLabel,
  ConnectedAccount,
  confirmAutomation,
  createAutomation,
  deleteAutomation,
  draftAutomation,
  formatScheduleDescription,
  listAutomationRuns,
  listAutomations,
  listConnectedAccounts,
  listTargetConversations,
  listTriggerTypes,
  pauseAutomation,
  resumeAutomation,
  runAutomationNow,
  TargetConversation,
  TriggerType,
  updateAutomation,
} from "@/lib/api/automations-api";
import { averqelConfirm } from "@/components/ui/AverQelDialogHost";

const weekdays = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

const cadenceOptions = [
  { value: "interval", label: "Custom interval" },
  { value: "hourly", label: "Every hour" },
  { value: "daily", label: "Every day" },
  { value: "weekly", label: "Every week" },
];

const targetOptions = [
  { value: "query", label: "Query", icon: Zap },
  { value: "deepspace", label: "DeepSpace", icon: Layout },
  { value: "aevora", label: "Aevora", icon: Clock },
];

const operatorOptions = [
  { value: "equals", label: "Equals" },
  { value: "not_equals", label: "Not equals" },
  { value: "contains", label: "Contains" },
  { value: "not_contains", label: "Does not contain" },
  { value: "exists", label: "Exists" },
  { value: "not_exists", label: "Does not exist" },
];

const emptyFilter: AutomationEventFilter = { match: "all", rules: [] };

const emptyForm: AutomationCreateInput = {
  name: "",
  trigger_kind: "time",
  cadence: "interval",
  interval_seconds: 3600,
  timezone: "UTC",
  target_product: "query",
  target_prompt: "",
  trigger_slug: undefined,
  connected_account_id: undefined,
  event_filter: emptyFilter,
};

function formatRunStatus(status: string): string {
  return status.replaceAll("_", " ");
}

function OptionSelect({
  value,
  options,
  onChange,
}: {
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const selected = options.find((o) => o.value === value)?.label ?? value;
  return (
    <div className="relative">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((c) => !c)}
        className="theme-input flex w-full items-center justify-between rounded-xl px-3 py-3 text-left text-sm border-border bg-background"
      >
        {selected}
        <ChevronDown size={15} className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div
          className="bg-background border-primary/25 absolute inset-x-0 top-full z-50 mt-1 overflow-hidden rounded-xl border p-1 shadow-xl"
          role="listbox"
        >
          {options.map((option) => (
            <button
              key={option.value}
              type="button"
              role="option"
              aria-selected={option.value === value}
              onClick={() => {
                onChange(option.value);
                setOpen(false);
              }}
              className={`w-full rounded-lg px-3 py-2 text-left text-sm ${option.value === value ? "bg-primary/10 text-primary" : "text-foreground hover:bg-primary/5"}`}
            >
              {option.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export default function AutomationsPage() {
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [runs, setRuns] = useState<Record<string, AutomationRunType[]>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [catalog, setCatalog] = useState<TriggerType[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [connectedAccounts, setConnectedAccounts] = useState<ConnectedAccount[]>([]);
  const [targetConversations, setTargetConversations] = useState<TargetConversation[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [selectedTrigger, setSelectedTrigger] = useState<TriggerType | null>(null);
  const [selectedAccount, setSelectedAccount] = useState<string | null>(null);

  const [form, setForm] = useState<AutomationCreateInput>({ ...emptyForm });
  const [filterRules, setFilterRules] = useState<AutomationEventFilterRule[]>([]);
  const [filterMatch, setFilterMatch] = useState<"all" | "any">("all");
  const [plainEnglishPrompt, setPlainEnglishPrompt] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [draftNotice, setDraftNotice] = useState<{
    explanation: string;
    warnings: string[];
    needsConfirmation: boolean;
  } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const items = await listAutomations();
      setAutomations(items);
      if (items.length > 0) {
        const settled = await Promise.allSettled(
          items.map(async (item) => ({
            id: item.id,
            itemRuns: await listAutomationRuns(item.id),
          })),
        );
        const nextRuns: Record<string, AutomationRunType[]> = {};
        for (const result of settled) {
          if (result.status === "fulfilled") {
            nextRuns[result.value.id] = result.value.itemRuns;
          }
        }
        setRuns((current) => ({ ...current, ...nextRuns }));
      }
    } catch (cause) {
      toast.error(
        cause instanceof Error ? cause.message : "Automations could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const reset = () => {
    setEditingId(null);
    setForm({ ...emptyForm });
    setFilterRules([]);
    setFilterMatch("all");
    setSelectedTrigger(null);
    setSelectedAccount(null);
    setDraftNotice(null);
  };

  const handleDraftFromEnglish = async () => {
    const prompt = plainEnglishPrompt.trim();
    if (!prompt) {
      toast.error("Describe the automation you want to create.");
      return;
    }
    setDrafting(true);
    try {
      const tz =
        typeof Intl !== "undefined"
          ? Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"
          : "UTC";
      const result = await draftAutomation(prompt, tz);
      const d = result.draft;
      reset();
      setForm({
        name: d.name ?? "",
        description: d.description ?? undefined,
        trigger_kind: d.trigger_kind ?? "time",
        cadence: d.cadence ?? "daily",
        interval_seconds: d.interval_seconds ?? 3600,
        timezone: d.timezone ?? tz,
        run_time: d.run_time ?? "09:00",
        weekday: d.weekday ?? 0,
        target_product: d.target_product ?? "query",
        target_prompt: d.target_prompt ?? prompt,
        target_conversation_id: d.target_conversation_id ?? undefined,
        trigger_slug: d.trigger_slug ?? undefined,
        connected_account_id: d.connected_account_id ?? undefined,
        event_filter: d.event_filter ?? emptyFilter,
      });
      setFilterMatch(d.event_filter?.match ?? "all");
      setFilterRules(d.event_filter?.rules ?? []);
      setSelectedTrigger(result.matched_trigger ?? null);
      setSelectedAccount(result.matched_account?.connected_account_id ?? null);
      setDraftNotice({
        explanation: result.explanation,
        warnings: result.warnings ?? [],
        needsConfirmation: result.needs_confirmation,
      });
      setOpen(true);
      toast.success("Draft ready — review and confirm before enabling.");
    } catch (cause) {
      toast.error(
        cause instanceof Error ? cause.message : "Could not draft automation.",
      );
    } finally {
      setDrafting(false);
    }
  };

  const setField = <K extends keyof AutomationCreateInput>(
    key: K,
    value: AutomationCreateInput[K],
  ) => {
    setForm((current) => ({ ...current, [key]: value }));
  };

  const save = async (confirmAfterCreate = false) => {
    if (!form.name.trim()) {
      toast.error("Automation name is required.");
      return;
    }
    if (form.trigger_kind === "time") {
      if (form.cadence === "interval" && (!form.interval_seconds || form.interval_seconds < 60)) {
        toast.error("Interval must be at least 60 seconds.");
        return;
      }
      if ((form.cadence === "daily" || form.cadence === "weekly") && !form.run_time) {
        toast.error("Choose a run time.");
        return;
      }
      if (form.cadence === "weekly" && form.weekday === null) {
        toast.error("Choose a weekday.");
        return;
      }
    } else {
      if (!form.trigger_slug) {
        toast.error("Select a Composio trigger.");
        return;
      }
      if (!form.connected_account_id) {
        toast.error("Select a connected account.");
        return;
      }
    }
    if (!form.target_prompt?.trim()) {
      toast.error("Enter the prompt to run.");
      return;
    }
    if (form.target_product === "aevora" && !form.target_conversation_id) {
      toast.error("Select an Aevora session.");
      return;
    }

    setBusy(true);
    try {
      const input: AutomationCreateInput = {
        name: form.name.trim(),
        description: form.description?.trim() || undefined,
        trigger_kind: form.trigger_kind,
        cadence: form.trigger_kind === "time" ? form.cadence : undefined,
        interval_seconds:
          form.trigger_kind === "time" && form.cadence === "interval"
            ? form.interval_seconds
            : undefined,
        timezone: form.trigger_kind === "time" ? form.timezone : undefined,
        run_time:
          form.trigger_kind === "time" && form.cadence !== "interval"
            ? form.run_time
            : undefined,
        weekday:
          form.trigger_kind === "time" && form.cadence === "weekly"
            ? form.weekday
            : undefined,
        target_product: form.target_product,
        target_prompt: form.target_prompt.trim(),
        target_conversation_id: form.target_conversation_id || undefined,
        trigger_slug: form.trigger_kind === "event" ? form.trigger_slug : undefined,
        connected_account_id:
          form.trigger_kind === "event" ? form.connected_account_id : undefined,
        event_filter:
          form.trigger_kind === "event"
            ? { match: filterMatch, rules: filterRules }
            : undefined,
      };

      let saved = editingId
        ? await updateAutomation(editingId, input as never)
        : await createAutomation(input);

      if (
        !editingId &&
        confirmAfterCreate &&
        saved.trigger_kind === "event" &&
        saved.confirmation_state === "pending_confirmation"
      ) {
        const approved = await averqelConfirm(
          `Enable external trigger '${saved.name}' now? This will register the Composio webhook trigger and start running when matching events arrive.`,
        );
        if (approved) {
          saved = await confirmAutomation(saved.id);
        }
      }

      setAutomations((current) =>
        editingId
          ? current.map((item) => (item.id === saved.id ? saved : item))
          : [saved, ...current],
      );
      reset();
      setOpen(false);
      toast.success(
        editingId
          ? "Automation updated."
          : saved.status === "active" && confirmAfterCreate
            ? "Automation created and enabled."
            : "Automation created.",
      );
      void load();
    } catch (cause) {
      toast.error(
        cause instanceof Error ? cause.message : "Automation could not be saved.",
      );
    } finally {
      setBusy(false);
    }
  };

  const edit = (automation: Automation) => {
    setEditingId(automation.id);
    setForm({
      name: automation.name,
      description: automation.description ?? undefined,
      trigger_kind: automation.trigger_kind,
      cadence: automation.cadence ?? "interval",
      interval_seconds: automation.interval_seconds ?? 3600,
      timezone: automation.timezone ?? "UTC",
      run_time: automation.run_time ?? "09:00",
      weekday: automation.weekday ?? 0,
      target_product: automation.target_product,
      target_prompt: automation.target_prompt ?? "",
      target_conversation_id: automation.target_conversation_id ?? undefined,
      trigger_slug:
        automation.trigger_kind === "event"
          ? (automation.metadata_json.trigger_slug as string | undefined)
          : undefined,
      connected_account_id:
        automation.trigger_kind === "event"
          ? (automation.metadata_json.connected_account_id as string | undefined)
          : undefined,
      event_filter:
        automation.trigger_kind === "event"
          ? (automation.metadata_json.event_filter as AutomationEventFilter | undefined)
          : emptyFilter,
    });
    if (automation.trigger_kind === "event") {
      const meta = automation.metadata_json as Record<string, unknown>;
      setSelectedTrigger(null);
      setSelectedAccount(meta.connected_account_id as string | null);
      const filter = meta.event_filter as AutomationEventFilter | undefined;
      setFilterRules((filter?.rules ?? []).map((r) => ({ ...r })));
      setFilterMatch(filter?.match ?? "all");
    } else {
      setSelectedTrigger(null);
      setSelectedAccount(null);
      setFilterRules([]);
      setFilterMatch("all");
    }
    setOpen(true);
  };

  const toggle = async (automation: Automation) => {
    try {
      if (automation.status === "active") {
        await pauseAutomation(automation.id);
      } else {
        await resumeAutomation(automation.id);
      }
      setAutomations((current) =>
        current.map((item) =>
          item.id === automation.id
            ? { ...item, status: item.status === "active" ? "paused" : "active" }
            : item,
        ),
      );
      toast.success(
        automation.status === "active" ? "Automation paused." : "Automation resumed.",
      );
    } catch (cause) {
      toast.error(
        cause instanceof Error ? cause.message : "Automation could not be updated.",
      );
    }
  };

  const handleDelete = async (automation: Automation) => {
    const confirmed = await averqelConfirm(
      `Delete the automation "${automation.name}"? This cannot be undone.`,
    );
    if (!confirmed) return;
    try {
      await deleteAutomation(automation.id);
      setAutomations((current) => current.filter((item) => item.id !== automation.id));
      setRuns((current) => {
        const next = { ...current };
        delete next[automation.id];
        return next;
      });
      toast.success("Automation deleted.");
    } catch (cause) {
      toast.error(
        cause instanceof Error ? cause.message : "Automation could not be deleted.",
      );
    }
  };

  const handleRunNow = async (automation: Automation) => {
    try {
      const run = await runAutomationNow(automation.id);
      const itemRuns = runs[automation.id] ?? [];
      setRuns((current) => ({
        ...current,
        [automation.id]: [run, ...itemRuns].slice(0, 10),
      }));
      toast.success("Automation run queued.");
    } catch (cause) {
      toast.error(
        cause instanceof Error ? cause.message : "Automation run could not be queued.",
      );
    }
  };

  const handleConfirm = async (automation: Automation) => {
    const confirmed = await averqelConfirm(
      `Enable the event automation "${automation.name}"? This will register its Composio trigger and it will start running on events.`,
    );
    if (!confirmed) return;
    setConfirmId(automation.id);
    try {
      const saved = await confirmAutomation(automation.id);
      setAutomations((current) =>
        current.map((item) =>
          item.id === saved.id ? saved : item,
        ),
      );
      setConfirmId(null);
      setOpen(false);
      toast.success("Event automation enabled.");
    } catch (cause) {
      setConfirmId(null);
      toast.error(
        cause instanceof Error ? cause.message : "Event automation could not be enabled.",
      );
    }
  };

  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    try {
      const result = await listTriggerTypes({ limit: 200 });
      setCatalog(result.items);
    } catch {
      setCatalog([]);
    } finally {
      setCatalogLoading(false);
    }
  }, []);

  const loadAccounts = useCallback(async () => {
    try {
      const accounts = await listConnectedAccounts({ statuses: ["ACTIVE"] });
      setConnectedAccounts(accounts);
    } catch {
      setConnectedAccounts([]);
    }
  }, []);

  useEffect(() => {
    if (form.trigger_kind === "event") {
      const timer = window.setTimeout(() => {
        void loadCatalog();
        void loadAccounts();
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [form.trigger_kind, loadCatalog, loadAccounts]);

  const loadConversations = useCallback(
    async (product: AutomationTargetProduct) => {
      setConversationsLoading(true);
      try {
        setTargetConversations(await listTargetConversations(product));
      } catch {
        setTargetConversations([]);
      } finally {
        setConversationsLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      void loadConversations(form.target_product);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [open, form.target_product, loadConversations]);

  const handleAddFilterRule = () => {
    const newRule: AutomationEventFilterRule = {
      field: "",
      operator: "equals",
      value: "",
    };
    setFilterRules([...filterRules, newRule]);
  };

  const handleRemoveFilterRule = (index: number) => {
    setFilterRules(filterRules.filter((_, i) => i !== index));
  };

  const handleFilterFieldChange = (index: number, value: string) => {
    setFilterRules(
      filterRules.map((r, i) => (i === index ? { ...r, field: value } : r)),
    );
  };

  const handleFilterOperatorChange = (index: number, value: string) => {
    setFilterRules(
      filterRules.map((r, i) =>
        i === index ? { ...r, operator: value as AutomationEventFilterRule["operator"] } : r,
      ),
    );
  };

  const handleFilterValueChange = (index: number, value: string) => {
    setFilterRules(
      filterRules.map((r, i) => (i === index ? { ...r, value } : r)),
    );
  };

  const itemRuns = (id: string) => runs[id] ?? [];

  return (
    <div className="flex h-full flex-col gap-4 p-6">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-border pb-4">
        <div>
          <h1 className="text-xl font-bold text-foreground">Automations</h1>
          <p className="text-muted-foreground text-sm">
            Run Query, DeepSpace, or Aevora prompts on a time schedule or in response to
            Composio events.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            reset();
            setOpen(true);
          }}
          disabled={busy || loading}
          className="bg-primary text-primary-foreground hover:bg-primary/90 flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
        >
          <Plus size={16} /> Create automation
        </button>
      </div>

      {/* Plain-English automation creator */}
      <div className="border-border bg-surface-0/45 flex flex-col gap-2 rounded-xl border p-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Sparkles
            size={14}
            className="text-primary pointer-events-none absolute top-1/2 left-3 -translate-y-1/2"
          />
          <input
            type="text"
            aria-label="Describe an automation in plain English"
            value={plainEnglishPrompt}
            onChange={(e) => setPlainEnglishPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void handleDraftFromEnglish();
              }
            }}
            placeholder='Describe in plain English, e.g. "Every time I get an email from boss@acme.com, summarize it in DeepSpace"'
            className="border-border bg-background text-foreground placeholder:text-muted-foreground focus:border-primary w-full rounded-lg border py-2 pr-3 pl-9 text-xs outline-none"
          />
        </div>
        <button
          type="button"
          onClick={() => void handleDraftFromEnglish()}
          disabled={drafting || !plainEnglishPrompt.trim()}
          className="bg-primary/10 text-primary hover:bg-primary/20 border-primary/25 flex shrink-0 items-center justify-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Sparkles size={13} />
          {drafting ? "Drafting…" : "Draft with AI"}
        </button>
      </div>

      {loading ? (
        <div className="flex h-64 items-center justify-center text-muted-foreground text-xs">
          Loading automations…
        </div>
      ) : (
        <div className="grid gap-3">
          {automations.length === 0 && (
            <div className="col-span-full border-border border rounded-xl bg-surface-0/45 p-8 text-center">
              <p className="text-muted-foreground text-sm">
                No automations yet. Create one to run prompts on a schedule or event.
              </p>
            </div>
          )}
          {automations.map((automation) => (
            <div
              key={automation.id}
              className="border-border border rounded-xl bg-surface-0/45 p-4 text-xs"
            >
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 mb-2">
                <div className="flex items-center gap-3">
                  <div className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                    automation.trigger_kind === "event" ? "bg-amber/10 text-amber-400" : "bg-blue/10 text-blue-400"
                  }`}>
                    {automation.trigger_kind === "event" ? <Zap size={16} /> : <CalendarClock size={16} />}
                  </div>
                  <div>
                    <div className="font-semibold text-foreground">{automation.name}</div>
                    <div className="text-muted-foreground text-[10px]">
                      {formatScheduleDescription(automation)} · {automationTargetLabel(automation.target_product)}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      automation.status === "active"
                        ? "bg-emerald/10 text-emerald-500"
                        : automation.status === "paused"
                          ? "bg-amber/10 text-amber-500"
                          : "bg-slate/10 text-slate-500"
                    }`}
                  >
                    {automation.status === "pending_confirmation"
                      ? "Awaiting confirmation"
                      : automation.status}
                  </span>
                  {automation.trigger_kind === "event" &&
                    automation.confirmation_state === "pending_confirmation" && (
                    <button
                      type="button"
                      onClick={() => handleConfirm(automation)}
                      disabled={confirmId === automation.id}
                      className="text-xs font-semibold text-primary hover:bg-primary/10 rounded-lg px-2 py-1 transition-colors disabled:opacity-50"
                    >
                      Enable
                    </button>
                  )}
                </div>
              </div>
              <div className="flex items-center justify-between gap-2 mb-2">
                <p className="text-muted-foreground">
                  {automation.target_prompt
                    ? automation.target_prompt.slice(0, 120).replaceAll("\n", " ")
                    : "(no prompt)"}
                  {automation.target_prompt && automation.target_prompt.length > 120 && "…"}
                </p>
                <div className="flex items-center gap-1">
                  {automation.target_product === "deepspace" &&
                    automation.target_conversation_id && (
                      <Link
                        href={`/dashboard/deepspace?conversation=${automation.target_conversation_id}`}
                        prefetch={false}
                        className="text-xs text-primary/80 hover:text-primary flex items-center gap-1 px-2 py-1 rounded hover:bg-primary/5 transition-colors"
                        title="Open dedicated DeepSpace session"
                      >
                        <ExternalLink size={12} />
                        <span className="hidden sm:inline">Session</span>
                      </Link>
                    )}
                  <button
                    type="button"
                    onClick={() => void handleRunNow(automation)}
                    disabled={busy || automation.status !== "active"}
                    className="text-xs text-primary/70 hover:text-primary flex items-center gap-1 px-2 py-1 rounded hover:bg-primary/5 transition-colors disabled:opacity-50"
                    title="Run now"
                  >
                    <Play size={12} />
                  </button>
                  <button
                    type="button"
                    onClick={() => toggle(automation)}
                    className="text-xs text-muted-foreground hover:text-foreground flex items-center gap-1 px-2 py-1 rounded hover:bg-surface-2 transition-colors"
                    title={automation.status === "active" ? "Pause" : "Resume"}
                  >
                    {automation.status === "active" ? <Pause size={12} /> : <Play size={12} />}
                  </button>
                  <button
                    type="button"
                    onClick={() => edit(automation)}
                    className="text-xs text-muted-foreground hover:text-primary flex items-center gap-1 px-2 py-1 rounded hover:bg-primary/5 transition-colors"
                    title="Edit"
                  >
                    <Copy size={12} />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(automation)}
                    className="text-xs text-muted-foreground hover:text-rose-500 flex items-center gap-1 px-2 py-1 rounded hover:bg-rose-5 transition-colors"
                    title="Delete"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              </div>
              <div className="border border-surface-2 rounded-lg bg-surface-0/30 p-2">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[10px] font-semibold text-muted-foreground uppercase tracking-wider">
                    Run history
                  </span>
                </div>
                {itemRuns(automation.id).length === 0 ? (
                  <p className="text-muted-foreground text-[10px]">No runs yet.</p>
                ) : (
                  <div className="space-y-1">
                    {itemRuns(automation.id).map((run) => (
                      <div
                        key={run.id}
                        className="flex items-center justify-between gap-2 text-[10px]"
                      >
                        <div className="flex items-center gap-1.5">
                          <span className={`rounded-full px-1.5 py-0 text-[9px] ${
                            run.status === "completed"
                              ? "bg-emerald/10 text-emerald-600"
                              : run.status === "failed"
                                ? "bg-rose/10 text-rose-600"
                                : "bg-slate/10 text-slate-600"
                          }`}>
                            {formatRunStatus(run.status)}
                          </span>
                          <span className="text-muted-foreground">{run.trigger_source}</span>
                        </div>
                        <span className="text-muted-foreground truncate max-w-[200px]">
                          {new Date(run.created_at).toLocaleString()}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Create/Edit dialog */}
      {open && (
        <div
          className="fixed inset-0 z-[300] flex items-center justify-center p-4"
          role="presentation"
        >
          <motion.button
              type="button"
              aria-label="Close dialog"
              className="absolute inset-0 cursor-default bg-slate-950/55"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.12 }}
              onClick={() => setOpen(false)}
            />
            <motion.section
              role="dialog"
              aria-modal="true"
              aria-labelledby="automations-dialog-title"
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 4 }}
              transition={{ duration: 0.14 }}
              className="theme-panel border-primary/20 relative w-full max-w-2xl rounded-2xl border p-6 shadow-2xl bg-background"
            >
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h3 id="automations-dialog-title" className="text-base font-bold text-foreground">
                    {editingId ? "Edit automation" : "Create automation"}
                  </h3>
                  <p className="text-muted-foreground text-xs">
                    Configure when and where this automation runs.
                  </p>
                </div>
                <button
                  type="button"
                  aria-label="Close dialog"
                  onClick={() => setOpen(false)}
                  className="text-foreground/50 hover:bg-primary/10 hover:text-primary rounded-lg p-1.5 transition"
                >
                  <X size={17} />
                </button>
              </div>

              {draftNotice && (
                <div
                  data-testid="automation-draft-notice"
                  className="border-primary/25 bg-primary/5 mb-4 rounded-xl border p-3 text-xs"
                >
                  <p className="text-foreground font-semibold">{draftNotice.explanation}</p>
                  {draftNotice.needsConfirmation && (
                    <p className="text-primary mt-1 font-medium">
                      Saving creates a draft in &ldquo;Awaiting confirmation&rdquo;. Confirm to
                      enable the external trigger.
                    </p>
                  )}
                  {draftNotice.warnings.length > 0 && (
                    <ul className="text-muted-foreground mt-1.5 list-disc space-y-0.5 pl-4">
                      {draftNotice.warnings.map((warning) => (
                        <li key={warning}>{warning}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <form onSubmit={(e) => e.preventDefault()} className="space-y-4">
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                  <div className="lg:col-span-2 space-y-3">
                    <div>
                      <label className="block text-xs font-semibold text-foreground mb-1">
                        Name
                      </label>
                      <input
                        type="text"
                        value={form.name}
                        onChange={(e) => setField("name", e.target.value)}
                        placeholder="Automation name"
                        className="theme-input w-full rounded-xl border border-border px-3 py-2 text-sm focus-visible:border-primary focus-visible:ring-primary/35"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-foreground mb-1">
                        Prompt
                      </label>
                      <textarea
                        value={form.target_prompt ?? ""}
                        onChange={(e) => setField("target_prompt", e.target.value)}
                        placeholder="What should AverQel do when this automation runs?"
                        rows={3}
                        className="theme-input w-full rounded-xl border border-border px-3 py-2 text-sm focus-visible:border-primary focus-visible:ring-primary/35"
                      />
                    </div>
                  </div>

                  <div className="space-y-3">
                    <div>
                      <label className="block text-xs font-semibold text-foreground mb-1">
                        Trigger type
                      </label>
                      <div className="grid gap-2">
                        {["time", "event"].map((kind) => (
                          <button
                            key={kind}
                            type="button"
                            onClick={() => {
                              setField("trigger_kind", kind as "time" | "event");
                              if (kind === "time") {
                                setSelectedTrigger(null);
                                setSelectedAccount(null);
                                setFilterRules([]);
                                setFilterMatch("all");
                              }
                            }}
                            className={`w-full rounded-xl border px-3 py-2 text-left text-sm ${
                              form.trigger_kind === kind
                                ? "bg-primary/10 border-primary text-primary"
                                : "border-surface-2 text-foreground/70 hover:bg-surface-2"
                            }`}
                          >
                            <div className="flex items-center gap-2">
                              {kind === "time" ? <CalendarClock size={14} /> : <Zap size={14} />}
                              <span className="font-semibold">
                                {kind === "time" ? "Time schedule" : "Composio event"}
                              </span>
                            </div>
                          </button>
                        ))}
                      </div>
                    </div>

                    {form.trigger_kind === "time" && (
                      <>
                        <div>
                          <label className="block text-xs font-semibold text-foreground mb-1">
                            Cadence
                          </label>
                          <OptionSelect
                            value={form.cadence ?? "interval"}
                            options={cadenceOptions}
                            onChange={(value) => {
                              setField("cadence", value as AutomationCadence);
                              setField("interval_seconds", 3600);
                              setField("run_time", "09:00");
                              setField("weekday", 0);
                            }}
                          />
                        </div>
                        {form.cadence === "interval" && (
                          <div>
                            <label className="block text-xs font-semibold text-foreground mb-1">
                              Every (seconds)
                            </label>
                            <input
                              type="number"
                              min={60}
                              value={String(form.interval_seconds ?? 3600)}
                              onChange={(e) =>
                                setField("interval_seconds", Number(e.target.value) || 3600)
                              }
                              className="theme-input w-full rounded-xl border border-border px-3 py-2 text-sm"
                            />
                          </div>
                        )}
                        {(form.cadence === "hourly" || form.cadence === "daily" || form.cadence === "weekly") && (
                          <>
                            <div>
                              <label className="block text-xs font-semibold text-foreground mb-1">
                                Timezone
                              </label>
                              <input
                                type="text"
                                value={form.timezone ?? "UTC"}
                                onChange={(e) => setField("timezone", e.target.value)}
                                placeholder="UTC"
                                className="theme-input w-full rounded-xl border border-border px-3 py-2 text-sm"
                              />
                            </div>
                            <div>
                              <label className="block text-xs font-semibold text-foreground mb-1">
                                Run time (HH:MM)
                              </label>
                              <input
                                type="time"
                                value={form.run_time ?? "09:00"}
                                onChange={(e) => setField("run_time", e.target.value)}
                                className="theme-input w-full rounded-xl border border-border px-3 py-2 text-sm"
                              />
                            </div>
                            {form.cadence === "weekly" && (
                              <div>
                                <label className="block text-xs font-semibold text-foreground mb-1">
                                  Weekday
                                </label>
                                <OptionSelect
                                  value={String(form.weekday ?? 0)}
                                  options={weekdays.map((d, i) => ({ value: String(i), label: d }))}
                                  onChange={(value) => setField("weekday", Number(value))}
                                />
                              </div>
                            )}
                          </>
                        )}
                      </>
                    )}

                    {form.trigger_kind === "event" && (
                      <>
                        <div>
                          <label className="block text-xs font-semibold text-foreground mb-1">
                            Composio trigger
                          </label>
                          <div className="relative">
                            {catalogLoading ? (
                              <div className="flex h-10 items-center justify-center text-muted-foreground text-xs">
                                Loading triggers…
                              </div>
                            ) : (
                              <OptionSelect
                                value={selectedTrigger?.slug ?? ""}
                                options={catalog.map((t) => ({
                  value: t.slug,
                  label: `${t.name} (${t.toolkit.slug})`,
                }))}
                                onChange={(value) => {
                                  const trigger = catalog.find((t) => t.slug === value);
                                  setSelectedTrigger(trigger ?? null);
                                  setField("trigger_slug", value);
                                }}
                              />
                            )}
                            {selectedTrigger && (
                              <div className="mt-2 text-xs text-muted-foreground">
                                {selectedTrigger.description}
                                {selectedTrigger.requires_webhook_endpoint_setup && (
                                  <span className="text-amber-500 ml-2">
                                    (requires webhook endpoint setup)
                                  </span>
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                        <div>
                          <label className="block text-xs font-semibold text-foreground mb-1">
                            Connected account
                          </label>
                          <OptionSelect
                            value={selectedAccount ?? ""}
                            options={connectedAccounts.map((a) => ({
              value: a.connected_account_id,
              label: `${a.toolkit_name} (${a.status})`,
            }))}
                            onChange={(value) => {
                              setSelectedAccount(value);
                              setField("connected_account_id", value);
                            }}
                          />
                          {connectedAccounts.length === 0 && (
                            <p className="text-xs text-muted-foreground">
                              No connected Composio accounts. Connect one in MCP Servers.
                            </p>
                          )}
                        </div>
                        <div>
                          <label className="block text-xs font-semibold text-foreground mb-1">
                            Run only when (event filter)
                          </label>
                          <p className="text-xs text-muted-foreground mb-2">
                            Optionally filter which events trigger this automation.
                          </p>
                          <div className="flex items-center gap-2 mb-2">
                            <label className="text-[10px] font-semibold text-muted-foreground">
                              Match
                            </label>
                            <div className="flex gap-1">
                              {(["all", "any"] as const).map((mode) => (
                                <button
                                  key={mode}
                                  type="button"
                                  onClick={() => setFilterMatch(mode)}
                                  className={`rounded-lg px-2 py-1 text-[10px] ${
                                    filterMatch === mode
                                      ? "bg-primary text-primary-foreground"
                                      : "bg-surface-2 text-foreground/70 hover:bg-surface-2"
                                  }`}
                                >
                                  {mode === "all" ? "All" : "Any"}
                                </button>
                              ))}
                            </div>
                          </div>
                          <div className="space-y-2">
                            {filterRules.map((rule, index) => (
                              <div
                                key={index}
                                className="flex items-center gap-2"
                              >
                                <input
                                  type="text"
                                  placeholder="field path (e.g. status)"
                                  value={rule.field}
                                  onChange={(e) => handleFilterFieldChange(index, e.target.value)}
                                  className="theme-input flex-1 rounded-lg border border-border px-2 py-1.5 text-xs"
                                />
                                <OptionSelect
                                  value={rule.operator}
                                  options={operatorOptions}
                                  onChange={(val) => handleFilterOperatorChange(index, val)}
                                />
                                {rule.operator !== "exists" && rule.operator !== "not_exists" && (
                                  <input
                                    type="text"
                                    placeholder="value"
                                    value={String(rule.value ?? "")}
                                    onChange={(e) => handleFilterValueChange(index, e.target.value)}
                                    className="theme-input flex-1 rounded-lg border border-border px-2 py-1.5 text-xs"
                                  />
                                )}
                                <button
                                  type="button"
                                  onClick={() => handleRemoveFilterRule(index)}
                                  className="text-rose-400 hover:text-rose-500 p-1"
                                  aria-label="Remove filter rule"
                                >
                                  <X size={14} />
                                </button>
                              </div>
                            ))}
                            <button
                              type="button"
                              onClick={handleAddFilterRule}
                              className="text-xs text-primary/70 hover:text-primary flex items-center gap-1 px-2 py-1 rounded hover:bg-primary/5 transition-colors"
                            >
                              <Plus size={12} /> Add rule
                            </button>
                          </div>
                        </div>
                      </>
                    )}

                    <div>
                      <label className="block text-xs font-semibold text-foreground mb-1">
                        Target product
                      </label>
                      <div className="grid gap-2">
                        {targetOptions.map((opt) => (
                          <button
                            key={opt.value}
                            type="button"
                            onClick={() => {
                              setField("target_product", opt.value as AutomationTargetProduct);
                              setField("target_conversation_id", undefined);
                            }}
                            className={`w-full rounded-xl border px-3 py-2 text-left text-sm flex items-center gap-2 ${
                              form.target_product === opt.value
                                ? "bg-primary/10 border-primary text-primary"
                                : "border-surface-2 text-foreground/70 hover:bg-surface-2"
                            }`}
                          >
                            <opt.icon size={14} />
                            <span className="font-semibold">{opt.label}</span>
                          </button>
                        ))}
                      </div>
                      <div className="mt-3">
                        <label className="block text-xs font-semibold text-foreground mb-1">
                          {form.target_product === "aevora"
                            ? "Aevora session"
                            : form.target_product === "deepspace"
                              ? "DeepSpace conversation"
                              : "Query conversation (optional)"}
                        </label>
                        {conversationsLoading ? (
                          <div className="flex h-10 items-center justify-center text-muted-foreground text-xs">
                            Loading conversations…
                          </div>
                        ) : (
                          <OptionSelect
                            value={form.target_conversation_id ?? ""}
                            options={[
                              {
                                value: "",
                                label:
                                  form.target_product === "query"
                                    ? "New conversation every run"
                                    : form.target_product === "deepspace"
                                      ? "Auto-create dedicated DeepSpace session (recommended)"
                                      : "Select an Aevora session",
                              },
                              ...targetConversations.map((conversation) => ({
                                value: conversation.id,
                                label: conversation.label,
                              })),
                            ]}
                            onChange={(value) =>
                              setField("target_conversation_id", value || undefined)
                            }
                          />
                        )}
                        {!conversationsLoading &&
                          targetConversations.length === 0 &&
                          form.target_product === "aevora" && (
                            <p className="text-xs text-muted-foreground mt-1">
                              No Aevora sessions yet. Create one in Aevora first.
                            </p>
                          )}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setOpen(false)}
                    disabled={busy}
                    className="theme-pill px-4 py-2 text-xs font-bold"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => void save(false)}
                    disabled={busy}
                    className="bg-primary text-primary-foreground shadow-primary/20 flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-black shadow-lg transition hover:brightness-110 disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {busy ? (
                      <RefreshCw size={14} className="animate-spin" />
                    ) : (
                      <Save size={14} />
                    )}
                    {editingId ? "Save changes" : "Create automation"}
                  </button>
                  {!editingId && form.trigger_kind === "event" && (
                    <button
                      type="button"
                      onClick={() => void save(true)}
                      disabled={busy}
                      className="bg-emerald-600 text-white flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-black shadow-lg transition hover:brightness-110 disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      <Zap size={14} />
                      Save &amp; Enable
                    </button>
                  )}
                </div>
              </form>
            </motion.section>
        </div>
      )}
    </div>
  );
}

type AutomationRunType = {
  id: string;
  automation_id: string;
  trigger_source: string;
  request_id: string;
  status: string;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
};
