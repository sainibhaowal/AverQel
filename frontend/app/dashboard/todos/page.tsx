"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Circle,
  Plus,
  Search,
  Trash2,
  Calendar,
  Flag,
  FolderKanban,
} from "lucide-react";
import {
  workspaceApi,
  type TodoPriority,
  type TodoStatus,
  type WorkspaceTodoItem,
} from "@/lib/workspace-api";

const PRIORITY_BADGE: Record<TodoPriority, string> = {
  urgent: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  high: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  medium: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  low: "border-slate-500/40 bg-slate-500/15 text-slate-300",
};

export default function WorkspaceTodosPage() {
  const [items, setItems] = useState<WorkspaceTodoItem[]>([]);
  const [counts, setCounts] = useState({ total: 0, pending: 0, in_progress: 0, completed: 0 });
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState<TodoPriority>("medium");
  const [project, setProject] = useState("");
  const [dueAt, setDueAt] = useState("");
  const [saving, setSaving] = useState(false);

  const loadTodos = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await workspaceApi.listTodos({
        status: statusFilter === "all" ? undefined : statusFilter,
        search: search.trim() || undefined,
      });
      setItems(data.items);
      setCounts(data.counts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load todos");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    queueMicrotask(() => {
      void loadTodos();
    });
  }, [loadTodos]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    try {
      setSaving(true);
      await workspaceApi.createTodo({
        title: title.trim(),
        description: description.trim() || undefined,
        priority,
        project: project.trim() || undefined,
        due_at: dueAt ? new Date(dueAt).toISOString() : null,
      });
      setTitle("");
      setDescription("");
      setProject("");
      setDueAt("");
      await loadTodos();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create todo");
    } finally {
      setSaving(false);
    }
  }

  async function toggleStatus(item: WorkspaceTodoItem) {
    const nextStatus: TodoStatus = item.status === "completed" ? "pending" : "completed";
    await workspaceApi.updateTodo(item.id, { status: nextStatus });
    await loadTodos();
  }

  async function removeTodo(id: string) {
    await workspaceApi.deleteTodo(id);
    await loadTodos();
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-foreground">Workspace Todos</h1>
          <p className="text-sm text-muted-foreground">
            Persistent tasks synced across DeepSpace, Aevora, Inbox triage, and Daily Briefing.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="rounded-full border border-border px-3 py-1">
            Open: {counts.pending + counts.in_progress}
          </span>
          <span className="rounded-full border border-border px-3 py-1">
            Completed: {counts.completed}
          </span>
        </div>
      </div>

      <form
        onSubmit={handleCreate}
        className="space-y-3 rounded-xl border border-border bg-card/70 p-4"
      >
        <div className="flex flex-wrap gap-3">
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Add a persistent task (or ask DeepSpace / Aevora to create one)..."
            className="min-w-[240px] flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary/40"
            required
          />
          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value as TodoPriority)}
            className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
          >
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
          </select>
          <input
            type="text"
            value={project}
            onChange={(e) => setProject(e.target.value)}
            placeholder="Project (optional)"
            className="w-40 rounded-lg border border-border bg-background px-3 py-2 text-sm"
          />
          <input
            type="datetime-local"
            value={dueAt}
            onChange={(e) => setDueAt(e.target.value)}
            className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90 disabled:opacity-50"
          >
            <Plus size={16} />
            Add Task
          </button>
        </div>
        <input
          type="text"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Notes or details (optional)"
          className="w-full rounded-lg border border-border bg-background px-3 py-1.5 text-xs"
        />
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-1.5">
          {["all", "pending", "in_progress", "completed"].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize transition ${
                statusFilter === st
                  ? "bg-primary text-primary-foreground"
                  : "border border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              {st.replace("_", " ")}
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
            placeholder="Search tasks..."
            className="w-full rounded-lg border border-border bg-background py-1.5 pl-8 pr-3 text-xs"
          />
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-12 text-center text-sm text-muted-foreground">Loading tasks...</div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          No tasks match the current filter. Create one above or ask DeepSpace / Aevora to add a task.
        </div>
      ) : (
        <div className="space-y-2.5">
          {items.map((item) => {
            const done = item.status === "completed";
            return (
              <div
                key={item.id}
                className="flex items-start justify-between gap-3 rounded-xl border border-border bg-card/60 p-4 transition hover:border-border/80"
              >
                <div className="flex items-start gap-3">
                  <button
                    type="button"
                    onClick={() => void toggleStatus(item)}
                    aria-label={done ? "Mark pending" : "Mark completed"}
                    className="mt-0.5 text-muted-foreground hover:text-primary"
                  >
                    {done ? (
                      <CheckCircle2 size={18} className="text-emerald-400" />
                    ) : (
                      <Circle size={18} />
                    )}
                  </button>
                  <div className="space-y-1">
                    <p
                      className={`text-sm font-medium ${
                        done ? "text-muted-foreground line-through" : "text-foreground"
                      }`}
                    >
                      {item.title}
                    </p>
                    {item.description && (
                      <p className="text-xs text-muted-foreground">{item.description}</p>
                    )}
                    <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px]">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 capitalize ${
                          PRIORITY_BADGE[item.priority]
                        }`}
                      >
                        <Flag size={10} />
                        {item.priority}
                      </span>
                      {item.project && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5 text-muted-foreground">
                          <FolderKanban size={10} />
                          {item.project}
                        </span>
                      )}
                      {item.due_at && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5 text-muted-foreground">
                          <Calendar size={10} />
                          {new Date(item.due_at).toLocaleString()}
                        </span>
                      )}
                      <span className="rounded-full bg-muted px-2 py-0.5 text-muted-foreground">
                        via {item.source}
                      </span>
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void removeTodo(item.id)}
                  aria-label="Delete task"
                  className="rounded-lg p-1.5 text-muted-foreground hover:bg-rose-500/10 hover:text-rose-400"
                >
                  <Trash2 size={15} />
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
