"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import toast from "react-hot-toast";
import { BookOpen, Plus, RefreshCw, Search } from "lucide-react";
import AverQelLoading from "@/components/ui/AverQelLoading";
import DashboardSectionHeader from "@/components/ui/DashboardSectionHeader";
import { skillsApi, type SkillDetail, type SkillSummary } from "@/lib/api/skills-api";
import { CreateSkillModal } from "./CreateSkillModal";
import { SkillCard } from "./SkillCard";
import { SkillDetailDrawer } from "./SkillDetailDrawer";

type SourceFilter = "all" | "builtin" | "custom" | "github";

export function SkillsWorkspace() {
  const [items, setItems] = useState<SkillSummary[]>([]);
  const [enabledCount, setEnabledCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busySlug, setBusySlug] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const [modalOpen, setModalOpen] = useState(false);
  const [selectedSkill, setSelectedSkill] = useState<SkillDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const response = await skillsApi.list();
      setItems(response.items);
      setEnabledCount(response.enabled_count);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Could not load skills.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((skill) => {
      if (sourceFilter !== "all" && skill.source !== sourceFilter) return false;
      if (!q) return true;
      return (
        skill.name.toLowerCase().includes(q) ||
        skill.description.toLowerCase().includes(q) ||
        skill.category.toLowerCase().includes(q) ||
        skill.tags.some((tag) => tag.toLowerCase().includes(q))
      );
    });
  }, [items, query, sourceFilter]);

  const handleToggle = async (skill: SkillSummary) => {
    setBusySlug(skill.slug);
    try {
      const updated = await skillsApi.update(skill.slug, { enabled: !skill.enabled });
      setItems((current) =>
        current.map((item) => (item.slug === skill.slug ? updated : item)),
      );
      setEnabledCount((count) => (updated.enabled ? count + 1 : Math.max(0, count - 1)));
      toast.success(`${updated.name} ${updated.enabled ? "enabled" : "disabled"}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not update skill.");
    } finally {
      setBusySlug(null);
    }
  };

  const handleInspect = async (skill: SkillSummary) => {
    setDetailLoading(true);
    setSelectedSkill(null);
    try {
      setSelectedSkill(await skillsApi.get(skill.slug));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load SKILL.md.");
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDelete = async (skill: SkillSummary) => {
    setBusySlug(skill.slug);
    try {
      await skillsApi.remove(skill.slug);
      setItems((current) => current.filter((item) => item.slug !== skill.slug));
      if (skill.enabled) setEnabledCount((count) => Math.max(0, count - 1));
      toast.success(`Deleted ${skill.name}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete skill.");
    } finally {
      setBusySlug(null);
    }
  };

  return (
    <div className="dashboard-theme-scope w-full min-w-0 space-y-6">
      <DashboardSectionHeader
        title="Agent Skills"
        subtitle="Reusable SKILL.md recipes automatically surfaced to DeepSpace and Aevora"
        icon={BookOpen}
      />

      <div className="theme-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1">
            <Search
              size={14}
              className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 -translate-y-1/2"
            />
            <input
              type="search"
              aria-label="Search skills"
              placeholder="Search skills, categories, or tags…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="border-border bg-background text-foreground w-full rounded-lg border py-2 pr-3 pl-9 text-xs"
            />
          </div>
          <div className="border-border bg-background/40 relative flex flex-wrap gap-1 rounded-xl border p-1">
            {(["all", "builtin", "custom", "github"] as SourceFilter[]).map((key) => {
              const active = sourceFilter === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setSourceFilter(key)}
                  className={`relative z-10 cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium capitalize transition-colors ${
                    active ? "text-primary" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="skills-source-filter-slider"
                      transition={{ type: "spring", stiffness: 460, damping: 34 }}
                      className="border-primary/40 bg-primary/12 absolute inset-0 -z-10 rounded-lg border"
                    />
                  )}
                  {key === "builtin" ? "Built-in" : key === "github" ? "GitHub" : key}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-muted-foreground text-xs tabular-nums">
            {enabledCount} / {items.length} enabled
          </span>
          <button
            type="button"
            onClick={() => setModalOpen(true)}
            className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold"
          >
            <Plus size={14} /> Add Skill
          </button>
        </div>
      </div>

      {loading ? (
        <div className="theme-panel rounded-2xl">
          <AverQelLoading label="Loading skills…" size="section" />
        </div>
      ) : loadError ? (
        <section className="theme-panel space-y-3 rounded-2xl p-6" role="alert">
          <p className="text-foreground text-sm font-bold">Could not load skills</p>
          <p className="text-muted-foreground text-xs">{loadError}</p>
          <button
            type="button"
            onClick={() => void load()}
            className="border-border text-foreground inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <RefreshCw size={14} /> Try again
          </button>
        </section>
      ) : filtered.length === 0 ? (
        <div className="theme-panel text-muted-foreground rounded-2xl px-6 py-16 text-center text-sm">
          No skills match your filter.
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((skill) => (
            <SkillCard
              key={skill.slug}
              skill={skill}
              busy={busySlug === skill.slug}
              onToggle={(target) => void handleToggle(target)}
              onInspect={(target) => void handleInspect(target)}
              onDelete={(target) => void handleDelete(target)}
            />
          ))}
        </div>
      )}

      <CreateSkillModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSaved={() => {
          toast.success("Skill saved.");
          void load();
        }}
      />
      <SkillDetailDrawer
        skill={selectedSkill}
        loading={detailLoading}
        onClose={() => setSelectedSkill(null)}
      />
    </div>
  );
}
