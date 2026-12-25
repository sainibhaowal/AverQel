"use client";

import { useMemo, useState } from "react";
import {
  BrainCircuit,
  Check,
  FileText,
  Globe,
  Search,
  ShieldCheck,
  Volume2,
  Wrench,
  X,
} from "lucide-react";
import { resolveBrowserApproval } from "@/lib/api/browser-api";
import { useBrowserApprovalExpiry } from "@/hooks/use-browser-approval-expiry";
import {
  useVoiceAssistant,
  type AevoraToolDisplayResult,
  type AevoraTranscriptEntry,
  type AevoraToolEvent,
} from "@/providers/VoiceAssistantContext";
import AevoraMarkdown from "./Markdown";
import { FileTree } from "./assistant-ui/file-tree";
import { ImageGeneration } from "./assistant-ui-media/image-generation";
import { LinkPreview } from "./assistant-ui/link-preview";
import { MemoryChips } from "./assistant-ui-media/memory-chips";
import { RunActivity as ActivityPanel, type RunActivityEntry } from "./assistant-ui/run-activity";
import { ToolCall } from "./assistant-ui/tool-call";
import { WebPreview } from "./assistant-ui/web-preview";
import { WebSearch } from "./assistant-ui/web-search";

const TURN_ACTIVE_ORB_STATES = new Set([
  "thinking",
  "speaking",
  "searching",
  "executing",
  "coding",
  "interrupting",
]);

function displayLabel(event: AevoraToolEvent) {
  if (event.name === "web_search") return "Search the web";
  if (event.name === "browser_task") return "Browser task";
  if (event.name === "read_url" || event.name === "web_fetch") return "Read web page";
  if (event.name.startsWith("aevora_")) return "Workspace tool";
  if (event.name.startsWith("mcp_")) return "Connected app tool";
  return event.name.replaceAll("_", " ");
}

function primaryIcon(event: AevoraToolEvent) {
  if (event.name === "web_search") return Search;
  if (event.name === "browser_task") return Globe;
  if (event.name === "read_url" || event.name === "web_fetch") return Globe;
  if (event.name.startsWith("aevora_")) return FileText;
  return Wrench;
}

function formatApprovalExpiry(value?: string | null) {
  if (!value) return "";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? ""
    : parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function BrowserApprovalCard({ event }: { event: AevoraToolEvent }) {
  const voice = useVoiceAssistant();
  const pending = event.pendingApproval;
  const [busy, setBusy] = useState(false);
  const [resolution, setResolution] = useState<"approved" | "denied" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { expired: isExpired, checking: isCheckingExpiry } = useBrowserApprovalExpiry(
    pending?.expires_at,
  );
  if (!pending) return null;
  const isHandoff = pending.approval_kind === "browser_handoff" || pending.action === "handoff";
  const expiryLabel = formatApprovalExpiry(pending.expires_at);

  const decide = async (decision: "approved" | "denied") => {
    setBusy(true);
    setError(null);
    try {
      const result = await resolveBrowserApproval(pending.approval_id, decision, {
        product: "aevora",
        conversationId: voice?.activeSessionId ?? undefined,
      });
      setResolution(decision);
      const resumePrompt = result.resume_prompt?.trim();
      if (resumePrompt) {
        voice?.sendLiveText(resumePrompt);
      } else if (decision === "approved") {
        voice?.sendLiveText(
          isHandoff
            ? "The human completed the browser handoff step. Continue the browser task; observe the page before your next action."
            : `Browser access to ${pending.site || "the requested site"} was approved. Continue the browser task from where it paused.`,
        );
      } else {
        voice?.sendLiveText(
          "The browser request was denied by the user. Stop the browser workflow and ask how to proceed.",
        );
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to resolve that browser approval.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      data-testid="aevora-browser-approval"
      className="rounded-2xl border border-amber-400/25 bg-amber-400/[0.07] p-4"
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 rounded-lg border border-amber-300/20 bg-amber-300/10 p-2 text-amber-200">
          <ShieldCheck size={16} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-amber-100">
            {isHandoff ? "Human handoff required" : "Browser approval required"}
          </div>
          <p className="mt-1 text-xs leading-relaxed text-amber-100/70">
            {pending.message ||
              (isHandoff
                ? "Aevora needs you to take over in the isolated browser."
                : "Aevora wants to open and interact with this site in the isolated browser.")}
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[10px] font-semibold tracking-wide uppercase">
            <span className="rounded-full border border-amber-300/25 bg-amber-300/10 px-2.5 py-0.5 text-amber-100">
              Isolated browser
            </span>
            {pending.site ? (
              <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 font-mono text-amber-100/85 normal-case">
                {pending.site}
              </span>
            ) : null}
            <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 font-mono text-amber-100/85 normal-case">
              {pending.action || "open"}
            </span>
            {expiryLabel ? (
              <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-amber-100/85">
                {isExpired ? "Expired" : `Expires ${expiryLabel}`}
              </span>
            ) : null}
          </div>
          {Object.keys(pending.tool_input ?? {}).length ? (
            <pre className="mt-3 max-h-36 overflow-auto rounded-lg border border-white/10 bg-black/20 p-2 text-[10px] leading-5 whitespace-pre-wrap text-amber-50/65">
              {JSON.stringify(pending.tool_input, null, 2)}
            </pre>
          ) : null}
          {resolution ? (
            <p className="mt-3 text-xs font-semibold text-emerald-200">
              {resolution === "approved"
                ? isHandoff
                  ? "Handoff confirmed — Aevora will continue."
                  : "Site approved — Aevora will continue."
                : "Denied — Aevora will stop this browser request."}
            </p>
          ) : isExpired ? (
            <p className="mt-3 text-xs font-semibold text-rose-200">
              This browser approval has expired. Ask Aevora to request it again.
            </p>
          ) : (
            <div className="mt-3 flex gap-2">
              <button
                type="button"
                disabled={busy || isCheckingExpiry}
                onClick={() => void decide("approved")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-400/15 px-3 py-1.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-400/25 disabled:cursor-wait disabled:opacity-50"
              >
                <Check size={13} /> {isHandoff ? "Handoff done" : "Approve site"}
              </button>
              <button
                type="button"
                disabled={busy || isCheckingExpiry}
                onClick={() => void decide("denied")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-xs font-semibold text-white/65 transition hover:bg-white/10 disabled:cursor-wait disabled:opacity-50"
              >
                <X size={13} /> {isHandoff ? "Cancel handoff" : "Deny"}
              </button>
            </div>
          )}
          {error ? <p className="mt-2 text-xs font-semibold text-rose-200">{error}</p> : null}
        </div>
      </div>
    </div>
  );
}

function resultText(result: AevoraToolDisplayResult | undefined) {
  if (!result) return "";
  if (result.kind === "web_search")
    return `Found ${result.results.length} sources for “${result.query}”.`;
  if (result.kind === "web_page") {
    const text = result.content.trim();
    return `${result.title || result.url}${text ? ` — ${text.slice(0, 320)}` : ""}`;
  }
  if (result.kind === "file_change") {
    return `${result.folder ? "Updated folder" : "Updated file"}: ${result.path}`;
  }
  if (result.kind === "image_generation") return `Generated an image from “${result.prompt}”.`;
  if (result.kind === "browser") {
    if (result.blocked_site)
      return `Navigation to ${result.blocked_site} was blocked because that site is not approved.`;
    const heading = result.title || result.url || result.site || "Browser page";
    const detail = result.text.trim() ? ` — ${result.text.trim().slice(0, 320)}` : "";
    const elementNote = result.elements.length
      ? ` (${result.elements.length} interactive elements)`
      : "";
    return `${heading}${elementNote}${detail}`;
  }
  return `Updated ${result.chips.length} memory ${result.chips.length === 1 ? "item" : "items"}.`;
}

function safeWebOrigin(url: string) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" ? parsed.host : "";
  } catch {
    return "";
  }
}

function ToolEventDetails({ event }: { event: AevoraToolEvent }) {
  const [callOpen, setCallOpen] = useState(false);
  const result = event.displayResult;
  const resultSummary =
    (event.pendingApproval
      ? event.pendingApproval.message || "Waiting for your browser approval."
      : (event.error ?? resultText(result))) || "No result details were returned.";

  return (
    <ToolCall
      icon={primaryIcon(event)}
      label={displayLabel(event)}
      activeLabel={`${displayLabel(event)}…`}
      query={event.request || event.name}
      request={event.request || "No public arguments were included."}
      result={resultSummary}
      running={event.status === "running"}
      failed={event.status === "error"}
      open={callOpen}
      onOpenChange={setCallOpen}
    >
      {result?.kind === "web_search" ? (
        <WebSearch
          query={result.query}
          results={result.results.map((source) => {
            let domain = source.source;
            try {
              domain = new URL(source.url).host || domain;
            } catch {
              // Keep the search provider's source label when a URL has no valid host.
            }
            return { title: source.title, domain: domain || "Web", url: source.url };
          })}
          visibleResults={result.results.length}
          searching={event.status === "running"}
          cycle={event.startedAt}
        />
      ) : null}

      {result?.kind === "web_page" ? (
        <div className="space-y-2">
          <WebPreview
            origin={safeWebOrigin(result.url) || result.url}
            loading={event.status === "running"}
            onOpenExternal={() => {
              if (safeWebOrigin(result.url)) {
                window.open(result.url, "_blank", "noopener,noreferrer");
              }
            }}
          >
            <pre className="max-h-72 overflow-auto p-3 text-xs leading-relaxed break-words whitespace-pre-wrap">
              {result.content || result.title || result.url}
              {result.truncated ? "\n\n[Page text shortened]" : ""}
            </pre>
          </WebPreview>
          {result.links.length ? (
            <div className="space-y-1.5">
              {result.links.slice(0, 4).map((link) => (
                <LinkPreview
                  key={`${event.id}-${link.url}`}
                  href={link.url}
                  title={link.title}
                  layout="compact"
                />
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {result?.kind === "file_change" ? (
        <FileTree
          nodes={[
            {
              path: result.path,
              name: result.path.split("/").at(-1) || result.path,
              depth: 0,
              kind: result.folder ? "folder" : "file",
            },
          ]}
          visibleCount={5}
        />
      ) : null}

      {result?.kind === "image_generation" && result.image_url ? (
        <LinkPreview
          href={result.image_url}
          title={result.prompt}
          description="Generated image"
          image={result.image_url}
          imageAlt={result.prompt}
          siteName={safeWebOrigin(result.image_url)}
        />
      ) : null}

      {(event.name === "image_generation" || event.name === "generate_image") &&
      event.status === "running" &&
      result?.kind !== "image_generation" ? (
        <ImageGeneration prompt={event.request || "Creating image"} generating />
      ) : null}

      {result?.kind === "browser" ? (
        <div className="space-y-2">
          {result.blocked_site ? (
            <p className="rounded-lg border border-rose-400/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              Navigation to {result.blocked_site} was blocked because that site is not approved
              for this browser session.
            </p>
          ) : null}
          {result.dialog ? (
            <p className="rounded-lg border border-amber-400/25 bg-amber-400/10 px-3 py-2 text-xs text-amber-100">
              Page dialog: {result.dialog}
            </p>
          ) : null}
          <WebPreview
            origin={safeWebOrigin(result.url) || result.site || result.url}
            loading={event.status === "running"}
            className="w-full max-w-none"
            onOpenExternal={() => {
              if (safeWebOrigin(result.url)) {
                window.open(result.url, "_blank", "noopener,noreferrer");
              }
            }}
          >
            <pre className="max-h-[28rem] min-h-40 overflow-auto p-3 text-xs leading-relaxed break-words whitespace-pre-wrap">
              {[result.title, result.text].filter(Boolean).join("\n\n") ||
                result.url ||
                result.site}
              {result.remaining_actions > 0
                ? `\n\n[${result.remaining_actions} browser actions remaining]`
                : ""}
            </pre>
          </WebPreview>
          {result.elements.length ? (
            <ul className="space-y-1">
              {result.elements.slice(0, 12).map((element) => (
                <li
                  key={`${event.id}-${element.ref}`}
                  className="text-muted-foreground flex items-center gap-2 text-xs"
                >
                  <span className="font-mono font-semibold">{element.ref}</span>
                  <span className="min-w-0 truncate">
                    {element.label || element.role || element.tag || "Element"}
                    {element.input_type ? ` · ${element.input_type}` : ""}
                    {element.required ? " · required" : ""}
                  </span>
                  {element.href ? (
                    <a
                      href={element.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="shrink-0 text-emerald-300 hover:underline"
                    >
                      Open
                    </a>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {result?.kind === "memory" && result.chips.length > 0 ? (
        <MemoryChips chips={result.chips} />
      ) : null}
    </ToolCall>
  );
}

export default function RunActivity({ entry }: { entry: AevoraTranscriptEntry }) {
  const voice = useVoiceAssistant();
  const [expandedActivityKey, setExpandedActivityKey] = useState("");
  const tools = useMemo<AevoraToolEvent[]>(
    () =>
      entry.toolTimeline ??
      entry.toolEvents ??
      entry.tools?.map((name, index) => ({
        id: `${entry.id}-legacy-${index}`,
        name,
        phase:
          name === "web_search" || name === "read_url" || name === "web_fetch"
            ? ("searching" as const)
            : ("executing" as const),
        status: "done" as const,
        startedAt: 0,
      })) ??
      [],
    [entry.id, entry.toolEvents, entry.toolTimeline, entry.tools],
  );
  const isRunning = tools.some((tool) => tool.status === "running");
  // Only the live (last) transcript entry can still be streaming. Orb/tool
  // state is the truthful in-flight signal Aevora exposes per turn.
  const isLastEntry = voice?.transcriptLog.at(-1)?.id === entry.id;
  const isEntryStreaming = Boolean(
    isLastEntry &&
    (isRunning ||
      voice?.activeTool ||
      (voice?.orbState && TURN_ACTIVE_ORB_STATES.has(voice.orbState))),
  );
  const hasError = tools.some((tool) => tool.status === "error");
  const pendingApprovals = tools.filter((tool) => tool.status === "pending_approval");
  const hasPendingApproval = pendingApprovals.length > 0;
  const status = isRunning
    ? "running"
    : hasPendingApproval
      ? "requires-action"
      : hasError
        ? "error"
        : "complete";
  const hasThinking = Boolean(entry.thinking?.trim());
  const activityKey = [entry.thinking ? "thinking" : "", ...tools.map((tool) => tool.id)]
    .filter(Boolean)
    .join("|");
  const entries = useMemo<RunActivityEntry[]>(() => {
    const items: RunActivityEntry[] = [];
    if (entry.thinking?.trim()) {
      items.push({
        id: `${entry.id}-thinking`,
        kind: "commentary",
        label: "Internal thinking",
        content: (
          <div className="border-border/60 bg-surface-1/50 rounded-xl border px-3 py-2.5 text-xs">
            <div className="text-muted-foreground mb-1.5 flex items-center gap-1.5 font-mono text-[10px] font-semibold tracking-wider uppercase">
              <BrainCircuit size={12} className="text-emerald-400" />
              <span>Internal Thinking</span>
            </div>
            <div className="max-h-56 overflow-y-auto pr-1">
              <AevoraMarkdown
                content={entry.thinking}
                messageId={`${entry.id}-thinking`}
              />
            </div>
          </div>
        ),
      });
    }
    for (const event of tools) {
      items.push({
        id: event.id,
        kind: "tool",
        label: `${displayLabel(event)} ${event.status}`,
        content: <ToolEventDetails event={event} />,
      });
    }
    return items;
  }, [entry.id, entry.thinking, tools]);

  const renderNarration = (text: string, key?: string) => (
    <div
      key={key}
      className="border-border/50 bg-muted/25 text-muted-foreground/80 my-2 flex items-start gap-2 rounded-xl border px-3 py-2 text-xs leading-relaxed italic"
    >
      <Volume2 className="mt-0.5 h-3.5 w-3.5 shrink-0 opacity-70" />
      <span>{text}</span>
    </div>
  );

  const renderedTimeline =
    entry.blocks && entry.blocks.length > 0 ? (
      entry.blocks.map((block, idx) =>
        block.kind === "narration" ? (
          block.text.trim() ? (
            renderNarration(block.text.trim(), `${entry.id}-nar-${idx}`)
          ) : null
        ) : block.text ? (
          <AevoraMarkdown
            key={`${entry.id}-md-${idx}`}
            content={block.text}
            messageId={`${entry.id}-${idx}`}
            streaming={isEntryStreaming}
          />
        ) : null,
      )
    ) : (
      <>
        {entry.narration?.trim() ? renderNarration(entry.narration.trim()) : null}
        {entry.text ? (
          <AevoraMarkdown
            content={entry.text}
            messageId={entry.id}
            streaming={isEntryStreaming}
          />
        ) : null}
      </>
    );

  if (tools.length === 0 && !hasThinking) {
    return (
      <div className="text-foreground/95 pl-7 text-sm leading-relaxed">{renderedTimeline}</div>
    );
  }

  return (
    <div className="pl-7">
      <ActivityPanel
        status={status}
        statusLabel={
          isRunning
            ? "Aevora is using tools"
            : hasPendingApproval
              ? pendingApprovals.some(
                  (tool) =>
                    tool.pendingApproval?.approval_kind === "browser_handoff" ||
                    tool.pendingApproval?.action === "handoff",
                )
                ? "Human handoff required"
                : "Browser approval required"
              : hasError
                ? "Tool activity failed"
                : tools.length > 0
                  ? "Aevora used tools"
                  : "Aevora thought"
        }
        open={isRunning || hasPendingApproval || expandedActivityKey === activityKey}
        onOpenChange={(nextOpen) => setExpandedActivityKey(nextOpen ? activityKey : "")}
        entries={entries}
        attention={
          hasPendingApproval ? (
            <div className="space-y-2">
              {pendingApprovals.map((tool) => (
                <BrowserApprovalCard key={tool.id} event={tool} />
              ))}
            </div>
          ) : undefined
        }
      >
        {entry.blocks?.length || entry.narration?.trim() || entry.text ? (
          <div className="text-foreground/95 pt-1 text-sm leading-relaxed">{renderedTimeline}</div>
        ) : null}
      </ActivityPanel>
    </div>
  );
}
