"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, ListTodo } from "lucide-react";

import {
  TodoItem,
  type TodoItemData,
  type TodoPriority,
  type TodoSubtask,
} from "@/components/ui/todo-item";

export interface ParsedTodoPayload {
  title?: string;
  items: TodoItemData[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asPriority(value: unknown): TodoPriority | undefined {
  return value === "high" || value === "medium" || value === "low"
    ? value
    : undefined;
}

function normalizeTodo(raw: unknown, index: number): TodoItemData | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;
  const title = asString(item.title) ?? asString(item.label) ?? asString(item.text);
  if (!title) return null;

  const rawSubs = Array.isArray(item.subtasks) ? item.subtasks : [];
  const subtasks: TodoSubtask[] = rawSubs
    .map((s, sIdx): TodoSubtask | null => {
      if (!s || typeof s !== "object" || Array.isArray(s)) return null;
      const rec = s as Record<string, unknown>;
      const sTitle = asString(rec.title) ?? asString(rec.label);
      if (!sTitle) return null;
      return {
        id: asString(rec.id) ?? `sub-${index}-${sIdx}`,
        title: sTitle,
        completed: Boolean(rec.completed ?? rec.done),
      };
    })
    .filter((s): s is TodoSubtask => s !== null);

  return {
    id: asString(item.id) ?? `todo-${index}`,
    title,
    completed: Boolean(item.completed ?? item.done),
    priority: asPriority(item.priority),
    dueDate: asString(item.dueDate ?? item.due_date),
    subtasks: subtasks.length > 0 ? subtasks : undefined,
  };
}

export function parseTodoPayload(source: string): ParsedTodoPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const items = parsed
      .map((item, idx) => normalizeTodo(item, idx))
      .filter((item): item is TodoItemData => item !== null);
    return items.length > 0 ? { items } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    const rawList = Array.isArray(record.items)
      ? record.items
      : Array.isArray(record.todos)
        ? record.todos
        : Array.isArray(record.tasks)
          ? record.tasks
          : null;
    if (rawList) {
      const items = rawList
        .map((item, idx) => normalizeTodo(item, idx))
        .filter((item): item is TodoItemData => item !== null);
      if (items.length === 0) return null;
      return {
        title: asString(record.title),
        items,
      };
    }

    const single = normalizeTodo(record, 0);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        items: [single],
      };
    }
  }

  return null;
}

export interface SharedTodoBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedTodoBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedTodoBlockProps) {
  const payload = useMemo(() => parseTodoPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const [completedMap, setCompletedMap] = useState<Record<string, boolean>>({});
  const [subtaskMap, setSubtaskMap] = useState<Record<string, boolean>>({});
  const copyTimerRef = useRef<number | null>(null);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering checklist...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const effectiveItems = payload.items.map((item) => ({
    ...item,
    completed: completedMap[item.id] ?? item.completed,
    subtasks: item.subtasks?.map((sub) => ({
      ...sub,
      completed: subtaskMap[`${item.id}:${sub.id}`] ?? sub.completed,
    })),
  }));

  const doneCount = effectiveItems.filter((item) => item.completed).length;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-todo-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <ListTodo className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Checklist"}</span>
          <span className="rounded-full border border-border/70 bg-surface-1/75 px-2 py-0.5 text-[10px] font-medium text-slate-600 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-400">
            {doneCount} / {effectiveItems.length} done
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-border/80 bg-surface-1/75 p-0.5 dark:border-white/12 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Code2 className="h-3 w-3" />
              <span>Code</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-border/80 bg-surface-1/75 px-2 py-0 text-[11px] leading-none font-medium text-slate-700 transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy checklist JSON"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {viewMode === "preview" ? (
        <div className="flex flex-col gap-2.5 p-3.5">
          {effectiveItems.map((item) => (
            <TodoItem
              key={item.id}
              item={item}
              onToggle={(id) =>
                setCompletedMap((prev) => ({
                  ...prev,
                  [id]: !item.completed,
                }))
              }
              onToggleSubtask={(itemId, subId) => {
                const sub = item.subtasks?.find((s) => s.id === subId);
                setSubtaskMap((prev) => ({
                  ...prev,
                  [`${itemId}:${subId}`]: !(sub?.completed ?? false),
                }));
              }}
            />
          ))}
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
