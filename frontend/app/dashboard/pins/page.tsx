"use client";

import { useCallback, useEffect, useState } from "react";
import { Bookmark, Plus, Search, Trash2 } from "lucide-react";
import { workspaceApi, type WorkspacePinItem } from "@/lib/api/workspace-api";

export default function WorkspacePinsPage() {
  const [items, setItems] = useState<WorkspacePinItem[]>([]);
  const [surface, setSurface] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [title, setTitle] = useState("");
  const [excerpt, setExcerpt] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await workspaceApi.listPins({
        surface: surface === "all" ? undefined : surface,
        search: search.trim() || undefined,
      });
      setItems(res.items);
    } finally {
      setLoading(false);
    }
  }, [search, surface]);

  useEffect(() => {
    queueMicrotask(() => {
      void load();
    });
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim() || !excerpt.trim()) return;
    await workspaceApi.createPin({
      source_surface: "deepspace",
      title: title.trim(),
      excerpt: excerpt.trim(),
    });
    setTitle("");
    setExcerpt("");
    await load();
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-foreground">
          <Bookmark size={22} /> Pinned Messages & Bookmarks
        </h1>
        <p className="text-sm text-muted-foreground">
          Important answers, research findings, and snippets pinned from DeepSpace, Grounded Query, and Aevora.
        </p>
      </div>

      <form onSubmit={handleCreate} className="space-y-2.5 rounded-xl border border-border bg-card/60 p-4">
        <input
          type="text"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Bookmark title"
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
          required
        />
        <textarea
          value={excerpt}
          onChange={(e) => setExcerpt(e.target.value)}
          placeholder="Pinned snippet or note..."
          rows={3}
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
          required
        />
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-medium text-primary-foreground"
        >
          <Plus size={14} /> Add Bookmark
        </button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-1.5">
          {["all", "deepspace", "query", "aevora"].map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setSurface(s)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize ${
                surface === s
                  ? "bg-primary text-primary-foreground"
                  : "border border-border bg-card text-muted-foreground"
              }`}
            >
              {s}
            </button>
          ))}
        </div>
        <div className="relative w-64">
          <Search
            size={14}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
          />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search pins..."
            className="w-full rounded-lg border border-border bg-background py-1.5 pl-8 pr-3 text-xs"
          />
        </div>
      </div>

      {loading ? (
        <div className="py-10 text-center text-sm text-muted-foreground">Loading pins...</div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          No pinned items yet. Pin any reply from DeepSpace or Grounded Query, or add one above.
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {items.map((pin) => (
            <div key={pin.id} className="rounded-xl border border-border bg-card/60 p-4 space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold text-foreground">{pin.title}</div>
                  <span className="mt-0.5 inline-block rounded-full border border-border px-2 py-0.5 text-[10px] uppercase text-muted-foreground">
                    {pin.source_surface}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void workspaceApi.deletePin(pin.id).then(load)}
                  className="rounded-lg p-1 text-muted-foreground hover:text-rose-400"
                  aria-label="Unpin"
                >
                  <Trash2 size={14} />
                </button>
              </div>
              <p className="whitespace-pre-wrap text-xs text-muted-foreground">{pin.excerpt}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
