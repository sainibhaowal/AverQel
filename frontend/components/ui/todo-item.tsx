"use client";

import type { FC } from "react";
import { Calendar, CheckCircle2, Circle } from "lucide-react";

import { cn } from "@/lib/utils";

export type TodoPriority = "high" | "medium" | "low";

export interface TodoSubtask {
  id: string;
  title: string;
  completed: boolean;
}

export interface TodoItemData {
  id: string;
  title: string;
  completed: boolean;
  priority?: TodoPriority;
  dueDate?: string;
  subtasks?: TodoSubtask[];
}

export interface TodoItemProps {
  item: TodoItemData;
  onToggle: (id: string) => void;
  onToggleSubtask?: (itemId: string, subtaskId: string) => void;
  className?: string;
}

const PRIORITY_STYLES: Record<TodoPriority, string> = {
  high: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
  medium: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  low: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
};

export const TodoItem: FC<TodoItemProps> = ({
  item,
  onToggle,
  onToggleSubtask,
  className,
}) => {
  return (
    <div
      className={cn(
        "rounded-xl border border-slate-900/10 bg-surface-1/75 p-3 transition-colors dark:border-white/10 dark:bg-zinc-900/75",
        className,
      )}
      data-todo-item="true"
    >
      <div className="flex items-start justify-between gap-2.5">
        <button
          type="button"
          onClick={() => onToggle(item.id)}
          aria-pressed={item.completed}
          className="flex min-w-0 flex-1 items-start gap-2.5 text-left"
        >
          {item.completed ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
          ) : (
            <Circle className="mt-0.5 h-4 w-4 shrink-0 text-slate-400 dark:text-zinc-500" />
          )}
          <span
            className={cn(
              "text-sm font-medium leading-snug",
              item.completed
                ? "line-through text-slate-400 dark:text-zinc-500"
                : "text-slate-900 dark:text-zinc-100",
            )}
          >
            {item.title}
          </span>
        </button>

        <div className="flex shrink-0 items-center gap-1.5">
          {item.priority && (
            <span
              className={cn(
                "rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase",
                PRIORITY_STYLES[item.priority],
              )}
            >
              {item.priority}
            </span>
          )}
          {item.dueDate && (
            <span className="inline-flex items-center gap-1 rounded-full border border-slate-900/10 px-2 py-0.5 text-[10px] font-medium text-slate-500 dark:border-white/10 dark:text-zinc-400">
              <Calendar className="h-2.5 w-2.5" />
              {item.dueDate}
            </span>
          )}
        </div>
      </div>

      {item.subtasks && item.subtasks.length > 0 && (
        <div className="mt-2 ml-6 space-y-1 border-l border-slate-900/10 pl-3 dark:border-white/10">
          {item.subtasks.map((sub) => (
            <button
              key={sub.id}
              type="button"
              onClick={() => onToggleSubtask?.(item.id, sub.id)}
              aria-pressed={sub.completed}
              className="flex w-full items-center gap-2 py-0.5 text-left text-xs"
            >
              {sub.completed ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
              ) : (
                <Circle className="h-3.5 w-3.5 shrink-0 text-slate-400 dark:text-zinc-500" />
              )}
              <span
                className={cn(
                  sub.completed
                    ? "line-through text-slate-400 dark:text-zinc-500"
                    : "text-slate-700 dark:text-zinc-300",
                )}
              >
                {sub.title}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
