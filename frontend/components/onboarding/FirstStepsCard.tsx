"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Circle, Sparkles, X } from "lucide-react";

type OnboardingStep = {
  key: string;
  title: string;
  description: string;
  href: string;
  completed: boolean;
};

type OnboardingChecklist = {
  completed_count: number;
  total_count: number;
  progress_percent: number;
  all_completed: boolean;
  steps: OnboardingStep[];
};

const DISMISS_KEY = "averqel_first_steps_dismissed";

export function FirstStepsCard({ apiBase = "/api/v1" }: { apiBase?: string }) {
  const [data, setData] = useState<OnboardingChecklist | null>(null);
  const [dismissed, setDismissed] = useState(() => {
    if (typeof window === "undefined") return false;
    try {
      return window.localStorage.getItem(DISMISS_KEY) === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    if (dismissed) return;
    const controller = new AbortController();
    void fetch(`${apiBase}/onboarding/checklist`, {
      credentials: "include",
      signal: controller.signal,
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((json: OnboardingChecklist | null) => {
        if (json && Array.isArray(json.steps)) setData(json);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [apiBase, dismissed]);

  if (dismissed || !data || data.all_completed) return null;

  const dismiss = () => {
    setDismissed(true);
    try {
      window.localStorage.setItem(DISMISS_KEY, "1");
    } catch {
      // Ignore storage errors
    }
  };

  return (
    <section className="border-border bg-card rounded-2xl border p-5 shadow-sm">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          <Sparkles className="text-primary h-4 w-4" />
          <h3 className="text-foreground text-sm font-semibold">
            First steps ({data.completed_count}/{data.total_count})
          </h3>
        </div>
        <button
          type="button"
          onClick={dismiss}
          aria-label="Dismiss first steps checklist"
          className="text-muted-foreground hover:text-foreground rounded-lg p-1"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="bg-muted mb-4 h-1.5 w-full overflow-hidden rounded-full">
        <div
          className="bg-primary h-full transition-all duration-300"
          style={{ width: `${Math.min(100, Math.max(0, data.progress_percent))}%` }}
        />
      </div>
      <ul className="space-y-2">
        {data.steps.map((step) => (
          <li key={step.key}>
            <Link
              href={step.href}
              className="border-border hover:bg-muted/50 flex items-center justify-between gap-3 rounded-xl border px-3 py-2 transition"
            >
              <div className="flex items-center gap-2.5">
                {step.completed ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
                ) : (
                  <Circle className="text-muted-foreground h-4 w-4 shrink-0" />
                )}
                <div>
                  <div className="text-foreground text-xs font-medium">{step.title}</div>
                  <div className="text-muted-foreground text-[11px]">{step.description}</div>
                </div>
              </div>
              <ArrowRight className="text-muted-foreground h-3.5 w-3.5 shrink-0" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
