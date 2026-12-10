"use client";

import { useCallback, useEffect, useState } from "react";
import { Brain, Plus, Search, Trash2, Save } from "lucide-react";
import {
  workspaceApi,
  type WorkspaceMemoryItem,
  type WorkspaceMemoryPreferences,
} from "@/lib/workspace-api";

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
      scope: "user",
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
        ).map(([field, label]) => (
          <label key={field} className="flex cursor-pointer items-center justify-between gap-2 text-xs">
            <span className="text-foreground">{label}</span>
            <input
              type="checkbox"
              checked={prefs[field]}
              onChange={() => void togglePref(field)}
              className="h-4 w-4 accent-primary"
            />
          </label>
        ))}
      </div>

      <form onSubmit={handleCreate} className="flex flex-wrap gap-3 rounded-xl border border-border bg-card/60 p-4">
        <input
          type="text"
          value={keyInput}
          onChange={(e) => setKeyInput(e.target.value)}
          placeholder="Key (e.g. preferred_language)"
          className="w-56 rounded-lg border border-border bg-background px-3 py-2 text-sm"
          required
        />
        <input
          type="text"
          value={valueInput}
          onChange={(e) => setValueInput(e.target.value)}
          placeholder="Fact or preference to remember..."
          className="min-w-[240px] flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm"
          required
        />
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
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
          className="w-full rounded-lg border border-border bg-background py-1.5 pl-8 pr-3 text-xs"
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
          No memories stored yet.
        </div>
      ) : (
        <div className="space-y-2.5">
          {items.map((item) => (
            <div key={item.id} className="rounded-xl border border-border bg-card/60 p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex-1 space-y-1">
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-mono font-semibold text-primary">{item.key}</span>
                    <span className="rounded-full border border-border px-2 py-0.5 text-[10px] text-muted-foreground">
                      {item.scope}
                    </span>
                  </div>
                  {editingId === item.id ? (
                    <div className="mt-2 flex gap-2">
                      <input
                        type="text"
                        value={editingValue}
                        onChange={(e) => setEditingValue(e.target.value)}
                        className="flex-1 rounded-lg border border-border bg-background px-3 py-1.5 text-sm"
                      />
                      <button
                        type="button"
                        onClick={() => void saveEdit(item.id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-primary px-3 py-1.5 text-xs text-primary-foreground"
                      >
                        <Save size={13} /> Save
                      </button>
                    </div>
                  ) : (
                    <p
                      onClick={() => {
                        setEditingId(item.id);
                        setEditingValue(item.value);
                      }}
                      className="cursor-pointer text-sm text-foreground hover:underline"
                      title="Click to edit"
                    >
                      {item.value}
                    </p>
                  )}
                </div>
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
          ))}
        </div>
      )}
    </div>
  );
}
