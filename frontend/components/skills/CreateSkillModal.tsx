"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Github, Loader2, Plus, X } from "lucide-react";
import { skillsApi, type SkillDetail } from "@/lib/api/skills-api";

type CreateSkillModalProps = {
  open: boolean;
  onClose: () => void;
  onSaved: (skill: SkillDetail) => void;
};

export function CreateSkillModal({ open, onClose, onSaved }: CreateSkillModalProps) {
  const [tab, setTab] = useState<"custom" | "github">("custom");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("productivity");
  const [body, setBody] = useState("");
  const [githubUrl, setGithubUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const reset = () => {
    setName("");
    setDescription("");
    setCategory("productivity");
    setBody("");
    setGithubUrl("");
    setError(null);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const saved =
        tab === "github"
          ? await skillsApi.installFromGitHub(githubUrl.trim(), true)
          : await skillsApi.create({
              name: name.trim(),
              description: description.trim() || undefined,
              category: category.trim() || "general",
              body: body.trim(),
              enabled: true,
            });
      reset();
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save skill.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[9998] flex items-center justify-center bg-black/60 p-4">
      <div
        role="dialog"
        aria-label="Add skill"
        style={{ background: "var(--panel-strong)" }}
        className="border-glass-border w-full max-w-lg rounded-2xl border p-6 shadow-2xl"
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-foreground text-base font-bold">Add Agent Skill</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close add skill dialog"
            className="text-muted-foreground hover:text-foreground rounded-lg p-1.5"
          >
            <X size={16} />
          </button>
        </div>

        <div
          role="tablist"
          aria-label="Skill creation method"
          className="border-border bg-background/40 relative mb-4 grid grid-cols-2 gap-1 rounded-xl border p-1"
        >
          {([
            { id: "custom" as const, label: "Custom SKILL.md", icon: Plus },
            { id: "github" as const, label: "Install from GitHub", icon: Github },
          ]).map(({ id, label, icon: Icon }) => {
            const active = tab === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setTab(id);
                  setError(null);
                }}
                className={`relative z-10 inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition-colors ${
                  active
                    ? "text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="add-skill-tab-slider"
                    transition={{ type: "spring", stiffness: 460, damping: 34 }}
                    className="bg-primary absolute inset-0 -z-10 rounded-lg shadow-sm"
                  />
                )}
                <Icon size={14} /> {label}
              </button>
            );
          })}
        </div>

        <form onSubmit={(event) => void handleSubmit(event)} className="space-y-3">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={tab}
              initial={{ opacity: 0, x: tab === "custom" ? -10 : 10 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: tab === "custom" ? 10 : -10 }}
              transition={{ duration: 0.16, ease: "easeOut" }}
              className="space-y-3"
            >
              {tab === "custom" ? (
                <>
                  <input
                    required
                    placeholder="Skill name (e.g. Weekly Exec Summary)"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    className="border-border bg-background text-foreground w-full rounded-lg border px-3 py-2 text-xs"
                  />
                  <div className="grid gap-3 sm:grid-cols-2">
                    <input
                      placeholder="Short description"
                      value={description}
                      onChange={(event) => setDescription(event.target.value)}
                      className="border-border bg-background text-foreground w-full rounded-lg border px-3 py-2 text-xs"
                    />
                    <input
                      placeholder="Category (e.g. productivity)"
                      value={category}
                      onChange={(event) => setCategory(event.target.value)}
                      className="border-border bg-background text-foreground w-full rounded-lg border px-3 py-2 text-xs"
                    />
                  </div>
                  <textarea
                    required
                    rows={7}
                    placeholder="Markdown instructions executed when this skill matches a task…"
                    value={body}
                    onChange={(event) => setBody(event.target.value)}
                    className="border-border bg-background text-foreground w-full rounded-lg border px-3 py-2 font-mono text-xs"
                  />
                </>
              ) : (
                <div className="space-y-2">
                  <input
                    required
                    type="url"
                    placeholder="https://github.com/owner/repo/blob/main/skills/my-skill/SKILL.md"
                    value={githubUrl}
                    onChange={(event) => setGithubUrl(event.target.value)}
                    className="border-border bg-background text-foreground w-full rounded-lg border px-3 py-2 text-xs"
                  />
                  <p className="text-muted-foreground text-[11px] leading-relaxed">
                    Supports HTTPS links on <code>github.com</code> and{" "}
                    <code>raw.githubusercontent.com</code> pointing to a <code>SKILL.md</code> file.
                  </p>
                </div>
              )}
            </motion.div>
          </AnimatePresence>

          {error && (
            <p className="text-destructive text-xs" role="alert">
              {error}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="border-border text-foreground rounded-lg border px-3 py-2 text-xs font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50"
            >
              {submitting && <Loader2 size={13} className="animate-spin" />}
              {tab === "github" ? "Install skill" : "Create skill"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
