"use client";

import { ExternalLink, X } from "lucide-react";
import type { SkillDetail } from "@/lib/api/skills-api";

type SkillDetailDrawerProps = {
  skill: SkillDetail | null;
  loading: boolean;
  onClose: () => void;
};

export function SkillDetailDrawer({ skill, loading, onClose }: SkillDetailDrawerProps) {
  if (!skill && !loading) return null;

  return (
    <div className="fixed inset-0 z-[9998] flex justify-end bg-black/55" onClick={onClose}>
      <aside
        role="dialog"
        aria-label={skill ? `${skill.name} details` : "Skill details"}
        onClick={(event) => event.stopPropagation()}
        style={{ background: "var(--panel-strong)" }}
        className="border-glass-border flex h-full w-full max-w-xl flex-col border-l shadow-2xl"
      >
        <div className="border-glass-border flex items-start justify-between gap-4 border-b px-6 py-5">
          <div className="min-w-0">
            <h2 className="text-foreground truncate text-base font-bold">
              {skill?.name ?? "Loading skill…"}
            </h2>
            {skill && (
              <p className="text-muted-foreground mt-1 text-xs">
                {skill.slug} · {skill.category} · v{skill.version}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close skill details"
            className="text-muted-foreground hover:text-foreground rounded-lg p-2 transition hover:bg-white/5"
          >
            <X size={16} />
          </button>
        </div>

        <div className="custom-scrollbar flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {loading ? (
            <p className="text-muted-foreground text-sm">Loading SKILL.md…</p>
          ) : skill ? (
            <>
              <p className="text-foreground/90 text-sm leading-relaxed">{skill.description}</p>
              {skill.source_url && (
                <a
                  href={skill.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary inline-flex items-center gap-1.5 text-xs font-medium hover:underline"
                >
                  <ExternalLink size={12} />
                  View source on GitHub
                </a>
              )}
              <div>
                <h3 className="text-muted-foreground mb-2 text-[11px] font-bold tracking-wider uppercase">
                  SKILL.md Recipe
                </h3>
                <pre className="border-border bg-background/60 text-foreground/90 overflow-x-auto rounded-xl border p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap">
                  {skill.content_md}
                </pre>
              </div>
            </>
          ) : null}
        </div>
      </aside>
    </div>
  );
}
