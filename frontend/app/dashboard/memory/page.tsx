"use client";

import { useCallback, useEffect, useState } from "react";
import { Brain, Plus, Search, Trash2, Save, Pencil, X } from "lucide-react";
import {
  workspaceApi,
  type WorkspaceMemoryItem,
  type WorkspaceMemoryPreferences,
} from "@/lib/api/workspace-api";
import { RoundedSelect } from "@/components/ui/compact-select";

const SCOPE_OPTIONS = [
  { value: "user" as const, label: "User (Persistent)", dotClassName: "bg-primary" },
  { value: "session" as const, label: "Session Only", dotClassName: "bg-amber-400" },
];

export default function WorkspaceMemoryPage() {
  const [items, setItems] = useState<WorkspaceMemoryItem[]>([]);
  const [prefs, setPrefs] = useState<WorkspaceMemoryPreferences>({
    automatic_capture_enabled: true,
    review_inferred_memories: false,
    memory_retrieval_enabled: true,
  });
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [keyInput, setKeyInput] = useState("");
  const [valueInput, setValueInput] = useState("");
  const [scopeInput, setScopeInput] = useState<"user" | "session">("user");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingValue, setEditingValue] = useState("");

  const loadMemories = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await workspaceApi.listMemories({ search: search.trim() || undefined });
      setItems(data.items);
      setPrefs(data.preferences);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load memories");
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    queueMicrotask(() => {
      void loadMemories();
    });
  }, [loadMemories]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!keyInput.trim() || !valueInput.trim()) return;
    await workspaceApi.createMemory({
      key: keyInput.trim(),
      value: valueInput.trim(),
      scope: scopeInput,
    });
    setKeyInput("");
    setValueInput("");
    await loadMemories();
  }

  async function saveEdit(id: string) {
    if (!editingValue.trim()) return;
    await workspaceApi.updateMemory(id, { value: editingValue.trim() });
    setEditingId(null);
    await loadMemories();
  }

  async function togglePref(field: keyof WorkspaceMemoryPreferences) {
    const next = { ...prefs, [field]: !prefs[field] };
    setPrefs(next);
    await workspaceApi.updateMemoryPreferences({ [field]: next[field] });
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-foreground">
          <Brain size={22} /> User Memory Manager
        </h1>
        <p className="text-sm text-muted-foreground">
          Inspect, edit, search, or delete facts remembered by DeepSpace and Aevora across sessions.
        </p>
      </div>

      <div className="grid gap-3 rounded-xl border border-border bg-card/60 p-4 sm:grid-cols-3">
        {(
          [
            ["memory_retrieval_enabled", "Use Memory in Replies"],
            ["automatic_capture_enabled", "Auto-Capture Preferences"],
            ["review_inferred_memories", "Review Inferred Memories"],
          ] as const
        ).map(([field, label]) => {
          const enabled = prefs[field];
          return (
            <button
              key={field}
              type="button"
              role="switch"
              aria-checked={enabled}
              onClick={() => void togglePref(field)}
              className="flex items-center justify-between gap-3 rounded-lg border border-border/60 bg-background/50 px-3 py-2 text-left text-xs transition hover:border-primary/40"
            >
              <span className="font-medium text-foreground">{label}</span>
              <span
                className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors ${
                  enabled
                    ? "border-primary bg-primary"
                    : "border-border bg-muted"
                }`}
              >
                <span
                  className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform ${
                    enabled ? "translate-x-4" : "translate-x-0.5"
                  }`}
                />
              </span>
            </button>
          );
        })}
      </div>

      <form
        onSubmit={handleCreate}
        className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card/60 p-4"
      >
        <input
          type="text"
          value={keyInput}
          onChange={(e) => setKeyInput(e.target.value)}
          placeholder="Key (e.g. role, timezone)"
          className="w-60 rounded-xl border border-border bg-background px-3.5 py-2 text-sm"
          required
        />
        <input
          type="text"
          value={valueInput}
          onChange={(e) => setValueInput(e.target.value)}
          placeholder="Fact or preference to remember..."
          className="min-w-[240px] flex-1 rounded-xl border border-border bg-background px-3.5 py-2 text-sm"
          required
        />
        <RoundedSelect
          ariaLabel="Memory scope"
          value={scopeInput}
          onChange={setScopeInput}
          options={SCOPE_OPTIONS}
        />
        <button
          type="submit"
          className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
        >
          <Plus size={15} /> Save Memory
        </button>
      </form>

      <div className="relative w-72">
        <Search
          size={14}
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
        />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search memories..."
          className="w-full rounded-xl border border-border bg-background py-2 pl-8 pr-3 text-xs"
        />
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-10 text-center text-sm text-muted-foreground">Loading memories...</div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          No memories stored yet. Save one above or ask DeepSpace / Aevora to remember a preference.
        </div>
      ) : (
        <div className="space-y-2.5">
          {items.map((item) => (
            <div key={item.id} className="rounded-xl border border-border bg-card/60 p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-mono font-semibold text-primary">{item.key}</span>
                    <span className="rounded-full border border-border px-2 py-0.5 text-[10px] uppercase text-muted-foreground">
                      {item.scope}
                    </span>
                    {item.source && (
                      <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                        via {item.source}
                      </span>
                    )}
                  </div>
                  {editingId === item.id ? (
                    <div className="mt-2 flex gap-2">
                      <input
                        type="text"
                        value={editingValue}
                        onChange={(e) => setEditingValue(e.target.value)}
                        className="flex-1 rounded-xl border border-border bg-background px-3 py-1.5 text-sm"
                      />
                      <button
                        type="button"
                        onClick={() => void saveEdit(item.id)}
                        className="inline-flex items-center gap-1 rounded-xl bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground"
                      >
                        <Save size={13} /> Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="inline-flex items-center gap-1 rounded-xl border border-border px-2.5 py-1.5 text-xs text-muted-foreground hover:text-foreground"
                      >
                        <X size={13} />
                      </button>
                    </div>
                  ) : (
                    <p className="text-sm text-foreground">{item.value}</p>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(item.id);
                      setEditingValue(item.value);
                    }}
                    className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                    aria-label="Edit memory"
                  >
                    <Pencil size={14} />
                  </button>
                  <button
                    type="button"
                    onClick={() => void workspaceApi.deleteMemory(item.id).then(loadMemories)}
                    className="rounded-lg p-1.5 text-muted-foreground hover:bg-rose-500/10 hover:text-rose-400"
                    aria-label="Delete memory"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
