"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Sparkles, CheckSquare, Search, Mic, ArrowRight } from "lucide-react";
import { workspaceApi } from "@/lib/api/workspace-api";

export default function QuickAskPopupPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"deepspace" | "query" | "todo">("deepspace");
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function navigateToWorkspace(targetPath: string) {
    const isPopup =
      typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("popup") === "1";
    const openInMain = window.electron?.openInMain;
    if (isPopup && typeof openInMain === "function") {
      await openInMain(targetPath);
      return;
    }
    router.push(targetPath);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;
    setSubmitting(true);
    setStatus(null);
    try {
      if (mode === "todo") {
        await workspaceApi.createTodo({ title: trimmed, priority: "medium" });
        setInput("");
        setStatus(`Added "${trimmed}" to Workspace Todos.`);
      } else if (mode === "query") {
        await navigateToWorkspace(`/dashboard/query?q=${encodeURIComponent(trimmed)}`);
      } else {
        try {
          window.localStorage.setItem("averqel_deepspace_draft", trimmed);
        } catch {
          // Ignore storage errors
        }
        await navigateToWorkspace(`/dashboard/deepspace?prompt=${encodeURIComponent(trimmed)}`);
      }
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Action failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-[70vh] max-w-xl flex-col justify-center p-6">
      <div className="rounded-2xl border border-border bg-card/90 p-5 shadow-2xl space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <Sparkles size={16} className="text-primary" />
            <span>AverQel Quick Spotlight</span>
          </div>
          <span className="rounded-md border border-border px-2 py-0.5 text-[10px] text-muted-foreground">
            Ctrl/Cmd + Shift + Space
          </span>
        </div>

        <div className="flex gap-1.5">
          {[
            { id: "deepspace", label: "Ask DeepSpace", icon: Sparkles },
            { id: "query", label: "Grounded Query", icon: Search },
            { id: "todo", label: "Quick Todo", icon: CheckSquare },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setMode(id as "deepspace" | "query" | "todo")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                mode === id
                  ? "bg-primary text-primary-foreground"
                  : "border border-border bg-background text-muted-foreground"
              }`}
            >
              <Icon size={13} />
              {label}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="flex gap-2">
          <input
            type="text"
            autoFocus
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              mode === "todo"
                ? "Capture a quick task..."
                : mode === "query"
                  ? "Search documents with Grounded Query..."
                  : "Ask DeepSpace anything..."
            }
            className="flex-1 rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1 rounded-xl bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground"
          >
            Go <ArrowRight size={14} />
          </button>
        </form>

        {status && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs text-emerald-300">
            {status}
          </div>
        )}

        <div className="flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
          <span>Need hands-free voice? Say &quot;Hey Aevora&quot; or open Aevora.</span>
          <button
            type="button"
            onClick={() => void navigateToWorkspace("/dashboard/aevora")}
            className="inline-flex items-center gap-1 text-primary hover:underline"
          >
            <Mic size={12} /> Open Aevora
          </button>
        </div>
      </div>
    </div>
  );
}
