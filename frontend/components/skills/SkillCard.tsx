"use client";

import { Eye, Trash2 } from "lucide-react";
import type { SkillSummary } from "@/lib/api/skills-api";

type SkillCardProps = {
  skill: SkillSummary;
  busy: boolean;
  onToggle: (skill: SkillSummary) => void;
  onInspect: (skill: SkillSummary) => void;
  onDelete: (skill: SkillSummary) => void;
};

const SOURCE_BADGE: Record<SkillSummary["source"], string> = {
  builtin: "border-primary/25 bg-primary/10 text-primary",
  github: "border-cyan-500/25 bg-cyan-500/10 text-cyan-600 dark:text-cyan-300",
  custom: "border-emerald-500/25 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300",
};

const SOURCE_LABEL: Record<SkillSummary["source"], string> = {
  builtin: "Built-in",
  github: "GitHub",
  custom: "Custom",
};

export function SkillCard({ skill, busy, onToggle, onInspect, onDelete }: SkillCardProps) {
  return (
    <article className="theme-panel flex h-full flex-col gap-3 rounded-2xl p-5 transition-colors">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-foreground truncate text-sm font-bold tracking-tight">
              {skill.name}
            </h3>
            <span
              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${SOURCE_BADGE[skill.source]}`}
            >
              {SOURCE_LABEL[skill.source]}
            </span>
          </div>
          <p className="text-muted-foreground mt-0.5 text-[11px] font-medium capitalize">
            {skill.category} · v{skill.version}
          </p>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={skill.enabled}
          aria-label={`Enable ${skill.name}`}
          disabled={busy}
          onClick={() => onToggle(skill)}
          className={`focus-visible:ring-primary/40 relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus-visible:ring-2 focus-visible:outline-none disabled:opacity-50 ${
            skill.enabled ? "border-primary bg-primary" : "border-border bg-background/80"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 rounded-full bg-white shadow-sm transition-transform ${
              skill.enabled ? "translate-x-6" : "translate-x-1"
            }`}
          />
        </button>
      </div>

      <p className="text-muted-foreground line-clamp-3 text-xs leading-relaxed">
        {skill.description}
      </p>

      {skill.tags.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {skill.tags.slice(0, 4).map((tag) => (
            <span
              key={tag}
              className="border-border bg-background/40 text-muted-foreground rounded-md border px-2 py-0.5 text-[10px]"
            >
              #{tag}
            </span>
          ))}
        </div>
      )}

      <div className="border-border/60 mt-auto flex items-center justify-between gap-2 border-t pt-3">
        <button
          type="button"
          onClick={() => onInspect(skill)}
          className="text-foreground hover:bg-background/60 inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors"
        >
          <Eye size={13} />
          View SKILL.md
        </button>
        {!skill.is_builtin && (
          <button
            type="button"
            disabled={busy}
            aria-label={`Delete ${skill.name}`}
            onClick={() => onDelete(skill)}
            className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs transition-colors disabled:opacity-50"
          >
            <Trash2 size={13} />
            Delete
          </button>
        )}
      </div>
    </article>
  );
}
