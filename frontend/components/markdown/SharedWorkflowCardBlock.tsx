"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Copy, Eye, Workflow } from "lucide-react";

import {
  WorkflowCard,
  type WorkflowCardProps,
  type WorkflowStep,
} from "@/components/ui/workflow-card";

export interface ParsedWorkflowPayloadItem
  extends Omit<WorkflowCardProps, "onAction" | "onClick" | "isLoading"> {
  id: string;
}

export interface ParsedWorkflowPayload {
  title?: string;
  workflows: ParsedWorkflowPayloadItem[];
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function normalizeWorkflow(
  raw: unknown,
  index: number,
): ParsedWorkflowPayloadItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const item = raw as Record<string, unknown>;

  const title = asString(item.title) ?? asString(item.name);
  if (!title) return null;

  const rawSteps = Array.isArray(item.steps) ? item.steps : [];
  const steps: WorkflowStep[] = rawSteps
    .map((rawStep, stepIdx): WorkflowStep | null => {
      if (!rawStep || typeof rawStep !== "object" || Array.isArray(rawStep)) {
        return null;
      }
      const s = rawStep as Record<string, unknown>;
      const stepTitle = asString(s.title) ?? asString(s.name);
      if (!stepTitle) return null;
      return {
        id: asString(s.id) ?? `step-${stepIdx}`,
        title: stepTitle,
        description: asString(s.description),
        toolCategory: asString(s.toolCategory ?? s.tool_category ?? s.category) ?? "general",
      };
    })
    .filter((s): s is WorkflowStep => s !== null);

  if (steps.length === 0) {
    steps.push({
      id: "step-0",
      title: "Execute workflow",
      toolCategory: "general",
    });
  }

  const rawVariant = asString(item.variant);
  const variant: WorkflowCardProps["variant"] =
    rawVariant === "user" || rawVariant === "suggestion"
      ? rawVariant
      : "explore";

  return {
    id: asString(item.id) ?? `workflow-${index}`,
    title,
    description: asString(item.description),
    steps,
    totalExecutions: asNumber(item.totalExecutions ?? item.total_executions) ?? 0,
    isActivated:
      typeof item.isActivated === "boolean"
        ? item.isActivated
        : typeof item.is_activated === "boolean"
          ? item.is_activated
          : false,
    triggerLabel: asString(item.triggerLabel ?? item.trigger_label),
    variant,
    actionLabel: asString(item.actionLabel ?? item.action_label),
  };
}

export function parseWorkflowPayload(
  source: string,
): ParsedWorkflowPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (Array.isArray(parsed)) {
    const workflows = parsed
      .map((item, idx) => normalizeWorkflow(item, idx))
      .filter((item): item is ParsedWorkflowPayloadItem => item !== null);
    return workflows.length > 0 ? { workflows } : null;
  }

  if (parsed && typeof parsed === "object") {
    const record = parsed as Record<string, unknown>;
    if (Array.isArray(record.workflows)) {
      const workflows = record.workflows
        .map((item, idx) => normalizeWorkflow(item, idx))
        .filter((item): item is ParsedWorkflowPayloadItem => item !== null);
      if (workflows.length === 0) return null;
      return {
        title: asString(record.title),
        workflows,
      };
    }

    const single = normalizeWorkflow(record, 0);
    if (single) {
      return {
        title: asString(record.blockTitle) ?? asString(record.header),
        workflows: [single],
      };
    }
  }

  return null;
}

export interface SharedWorkflowCardBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedWorkflowCardBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedWorkflowCardBlockProps) {
  const payload = useMemo(() => parseWorkflowPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const [runningIds, setRunningIds] = useState<Record<string, boolean>>({});
  const [extraRuns, setExtraRuns] = useState<Record<string, number>>({});
  const timersRef = useRef<number[]>([]);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      for (const timerId of timersRef.current) {
        window.clearTimeout(timerId);
      }
      timersRef.current = [];
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering workflow automation...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      const timerId = window.setTimeout(() => setCopied(false), 1600);
      timersRef.current.push(timerId);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  const handleRunWorkflow = (workflowId: string) => {
    setRunningIds((prev) => ({ ...prev, [workflowId]: true }));
    const timerId = window.setTimeout(() => {
      setRunningIds((prev) => ({ ...prev, [workflowId]: false }));
      setExtraRuns((prev) => ({
        ...prev,
        [workflowId]: (prev[workflowId] ?? 0) + 1,
      }));
    }, 500);
    timersRef.current.push(timerId);
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-workflow-card-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <Workflow className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>{payload.title ?? "Workflow Automation"}</span>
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
            aria-label="Copy workflow JSON"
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
        <div className="grid grid-cols-1 gap-3 p-3.5 md:grid-cols-2">
          {payload.workflows.map((wf) => (
            <WorkflowCard
              key={wf.id}
              title={wf.title}
              description={wf.description}
              steps={wf.steps}
              totalExecutions={(wf.totalExecutions ?? 0) + (extraRuns[wf.id] ?? 0)}
              isActivated={wf.isActivated || (extraRuns[wf.id] ?? 0) > 0}
              triggerLabel={wf.triggerLabel}
              variant={wf.variant}
              actionLabel={wf.actionLabel}
              isLoading={Boolean(runningIds[wf.id])}
              onAction={() => handleRunWorkflow(wf.id)}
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
