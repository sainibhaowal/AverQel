"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Sparkles, Plus, Check, Trash2, Play, ArrowRight } from "lucide-react";
import { workspaceApi, type WorkspacePersonaItem } from "@/lib/api/workspace-api";
import { RoundedSelect } from "@/components/ui/compact-select";

const PERSONA_KIND_OPTIONS = [
  { value: "persona" as const, label: "Custom Persona", dotClassName: "bg-primary" },
  { value: "playbook" as const, label: "Reusable Playbook", dotClassName: "bg-emerald-400" },
];

export default function WorkspacePersonasPage() {
  const router = useRouter();
  const [items, setItems] = useState<WorkspacePersonaItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [kind, setKind] = useState<"persona" | "playbook">("persona");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [stepsText, setStepsText] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await workspaceApi.listPersonas();
      setItems(res.items);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => {
      void load();
    });
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !instructions.trim()) return;
    await workspaceApi.createPersona({
      kind,
      name: name.trim(),
      description: description.trim() || undefined,
      system_instructions: instructions.trim(),
      steps:
        kind === "playbook"
          ? stepsText
              .split("\n")
              .map((s) => s.trim())
              .filter(Boolean)
          : [],
      default_mode: "both",
      is_active: kind === "persona",
    });
    setName("");
    setDescription("");
    setInstructions("");
    setStepsText("");
    await load();
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-foreground">
          <Sparkles size={22} /> Personas & Playbooks
        </h1>
        <p className="text-sm text-muted-foreground">
          Switch DeepSpace and Aevora assistant personas or create repeatable multi-step playbooks.
        </p>
      </div>

      <form onSubmit={handleCreate} className="space-y-3 rounded-xl border border-border bg-card/60 p-4">
        <div className="flex flex-wrap gap-3">
          <RoundedSelect
            ariaLabel="Persona or playbook type"
            value={kind}
            onChange={setKind}
            options={PERSONA_KIND_OPTIONS}
          />
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Name (e.g. Executive Assistant, Release Reviewer)"
            className="min-w-[220px] flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm"
            required
          />
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Short description"
            className="min-w-[220px] flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm"
          />
        </div>
        <textarea
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          placeholder="System instructions for DeepSpace & Aevora..."
          rows={3}
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
          required
        />
        {kind === "playbook" && (
          <textarea
            value={stepsText}
            onChange={(e) => setStepsText(e.target.value)}
            placeholder="Playbook steps (one per line)..."
            rows={3}
            className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs"
          />
        )}
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-medium text-primary-foreground"
        >
          <Plus size={14} /> Save {kind === "persona" ? "Persona" : "Playbook"}
        </button>
      </form>

      {loading ? (
        <div className="py-10 text-center text-sm text-muted-foreground">Loading personas...</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {items.map((item) => (
            <div
              key={item.id}
              className={`rounded-xl border p-4 space-y-2 ${
                item.is_active
                  ? "border-primary bg-primary/5"
                  : "border-border bg-card/60"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-foreground">{item.name}</span>
                    <span className="rounded-full border border-border px-2 py-0.5 text-[10px] uppercase text-muted-foreground">
                      {item.kind}
                    </span>
                    {item.is_builtin && (
                      <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                        Built-in
                      </span>
                    )}
                  </div>
                  {item.description && (
                    <p className="mt-1 text-xs text-muted-foreground">{item.description}</p>
                  )}
                </div>
                {!item.is_builtin && (
                  <button
                    type="button"
                    onClick={() => void workspaceApi.deletePersona(item.id).then(load)}
                    className="rounded-lg p-1 text-muted-foreground hover:text-rose-400"
                    aria-label="Delete"
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>

              <p className="rounded-lg bg-background/60 p-2.5 text-xs text-muted-foreground">
                {item.system_instructions}
              </p>

              {item.steps && item.steps.length > 0 && (
                <ol className="list-decimal space-y-1 pl-5 text-xs text-muted-foreground">
                  {item.steps.map((step, i) => (
                    <li key={i}>{step}</li>
                  ))}
                </ol>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => void workspaceApi.activatePersona(item.id).then(load)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    item.is_active
                      ? "bg-emerald-500/20 text-emerald-300"
                      : "border border-border bg-background hover:bg-muted"
                  }`}
                >
                  {item.is_active ? (
                    <>
                      <Check size={13} /> Active
                    </>
                  ) : (
                    <>
                      <Play size={13} /> {item.kind === "playbook" ? "Activate Playbook" : "Set Active"}
                    </>
                  )}
                </button>
                {item.kind === "playbook" && (
                  <button
                    type="button"
                    onClick={() => {
                      const prompt = [
                        `Run playbook "${item.name}": ${item.system_instructions}`,
                        ...(item.steps || []).map((s, idx) => `${idx + 1}. ${s}`),
                      ].join("\n");
                      try {
                        window.localStorage.setItem("averqel_deepspace_draft", prompt);
                      } catch {
                        // Ignore storage errors
                      }
                      router.push(`/dashboard/deepspace?prompt=${encodeURIComponent(prompt)}`);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-primary/40 bg-primary/10 px-3 py-1.5 text-xs font-medium text-primary hover:bg-primary/20"
                  >
                    Run in DeepSpace <ArrowRight size={13} />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
