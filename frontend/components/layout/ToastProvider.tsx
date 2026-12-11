"use client";

import { AlertCircle, Check, Loader2, Sparkles, X } from "lucide-react";
import toast, { Toaster, resolveValue, type Toast } from "react-hot-toast";

function ToastBadge({ type }: { type: Toast["type"] }) {
  if (type === "success") {
    return (
      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400">
        <Check size={13} strokeWidth={2.5} />
      </span>
    );
  }
  if (type === "error") {
    return (
      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-rose-500/15 text-rose-400">
        <AlertCircle size={13} strokeWidth={2.5} />
      </span>
    );
  }
  if (type === "loading") {
    return (
      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sky-500/15 text-sky-400">
        <Loader2 size={13} className="animate-spin" />
      </span>
    );
  }
  return (
    <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
      <Sparkles size={13} />
    </span>
  );
}

function splitToastMessage(raw: React.ReactNode): { title: React.ReactNode; detail: string | null } {
  if (typeof raw !== "string") {
    return { title: raw, detail: null };
  }
  const trimmed = raw.trim();
  const newlineIdx = trimmed.indexOf("\n");
  if (newlineIdx > 0) {
    return {
      title: trimmed.slice(0, newlineIdx).trim(),
      detail: trimmed.slice(newlineIdx + 1).trim() || null,
    };
  }
  if (trimmed.length > 52) {
    const dotIdx = trimmed.indexOf(". ");
    if (dotIdx > 8 && dotIdx < trimmed.length - 4) {
      return {
        title: trimmed.slice(0, dotIdx + 1).trim(),
        detail: trimmed.slice(dotIdx + 2).trim(),
      };
    }
  }
  return { title: raw, detail: null };
}

export default function ToastProvider({ children }: { children: React.ReactNode }) {
  return (
    <>
      <Toaster
        position="top-right"
        containerStyle={{
          top: "calc(var(--averqel-desktop-chrome-height, 0px) + 16px)",
        }}
        gutter={10}
      >
        {(t) => {
          const resolved = resolveValue(t.message, t);
          const { title, detail } = splitToastMessage(resolved);
          const statusNote =
            detail ??
            (t.type === "error"
              ? "Action failed — review details or retry."
              : t.type === "success"
                ? "Completed successfully."
                : t.type === "loading"
                  ? "Processing request…"
                  : "AverQel workspace notification.");

          return (
            <div
              role="status"
              aria-live={t.type === "error" ? "assertive" : "polite"}
              className={`group pointer-events-auto w-auto max-w-sm cursor-pointer rounded-full border border-white/10 bg-[#141923]/95 px-3.5 py-2 text-[13px] text-slate-100 shadow-2xl backdrop-blur-xl transition-all duration-200 ease-out hover:rounded-[18px] hover:border-white/20 ${
                t.type === "error"
                  ? "ring-1 ring-rose-500/25"
                  : t.type === "success"
                    ? "ring-1 ring-emerald-500/20"
                    : ""
              } ${
                t.visible
                  ? "translate-y-0 scale-100 opacity-100"
                  : "-translate-y-2 scale-95 opacity-0"
              }`}
            >
              <div className="flex items-center gap-2.5">
                <ToastBadge type={t.type} />
                <div className="min-w-0 flex-1 truncate font-semibold leading-snug group-hover:whitespace-normal">
                  {title}
                </div>
                {t.type !== "loading" && (
                  <button
                    type="button"
                    onClick={() => toast.dismiss(t.id)}
                    aria-label="Dismiss notification"
                    className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-slate-400 transition hover:bg-white/10 hover:text-white"
                  >
                    <X size={12} />
                  </button>
                )}
              </div>
              <div className="max-h-0 overflow-hidden opacity-0 transition-all duration-200 ease-out group-hover:max-h-24 group-hover:opacity-100">
                <div className="mt-2 border-t border-white/10 pt-2 text-xs text-slate-300/80">
                  {statusNote}
                </div>
              </div>
            </div>
          );
        }}
      </Toaster>
      {children}
    </>
  );
}
