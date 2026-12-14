"use client";

import { useMemo, useState } from "react";
import { BrainCircuit, FileText, Globe, Search, Volume2, Wrench } from "lucide-react";
import type {
  AevoraToolDisplayResult,
  AevoraTranscriptEntry,
  AevoraToolEvent,
} from "@/app/context/VoiceAssistantContext";
import AevoraMarkdown from "./Markdown";
import { FileTree } from "./assistant-ui/file-tree";
import { ImageGeneration } from "./assistant-ui-media/image-generation";
import { LinkPreview } from "./assistant-ui/link-preview";
import { MemoryChips } from "./assistant-ui-media/memory-chips";
import { RunActivity as ActivityPanel, type RunActivityEntry } from "./assistant-ui/run-activity";
import { ToolCall } from "./assistant-ui/tool-call";
import { WebPreview } from "./assistant-ui/web-preview";
import { WebSearch } from "./assistant-ui/web-search";

function displayLabel(event: AevoraToolEvent) {
  if (event.name === "web_search") return "Search the web";
  if (event.name === "read_url" || event.name === "web_fetch") return "Read web page";
  if (event.name.startsWith("aevora_")) return "Workspace tool";
  if (event.name.startsWith("mcp_")) return "Connected app tool";
  return event.name.replaceAll("_", " ");
}

function primaryIcon(event: AevoraToolEvent) {
  if (event.name === "web_search") return Search;
  if (event.name === "read_url" || event.name === "web_fetch") return Globe;
  if (event.name.startsWith("aevora_")) return FileText;
  return Wrench;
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
  const resultSummary = (event.error ?? resultText(result)) || "No result details were returned.";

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

      {result?.kind === "memory" && result.chips.length > 0 ? (
        <MemoryChips chips={result.chips} />
      ) : null}
    </ToolCall>
  );
}

export default function RunActivity({ entry }: { entry: AevoraTranscriptEntry }) {
  const [expandedActivityKey, setExpandedActivityKey] = useState("");
  const tools = useMemo(
    () =>
      entry.toolTimeline ??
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
    [entry.id, entry.toolTimeline, entry.tools],
  );
  const isRunning = tools.some((tool) => tool.status === "running");
  const hasError = tools.some((tool) => tool.status === "error");
  const status = isRunning ? "running" : hasError ? "error" : "complete";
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
              <AevoraMarkdown content={entry.thinking} messageId={`${entry.id}-thinking`} />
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
          />
        ) : null,
      )
    ) : (
      <>
        {entry.narration?.trim() ? renderNarration(entry.narration.trim()) : null}
        {entry.text ? <AevoraMarkdown content={entry.text} messageId={entry.id} /> : null}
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
            : hasError
              ? "Tool activity failed"
              : tools.length > 0
                ? "Aevora used tools"
                : "Aevora thought"
        }
        open={isRunning || expandedActivityKey === activityKey}
        onOpenChange={(nextOpen) => setExpandedActivityKey(nextOpen ? activityKey : "")}
        entries={entries}
      >
        {entry.blocks?.length || entry.narration?.trim() || entry.text ? (
          <div className="text-foreground/95 pt-1 text-sm leading-relaxed">{renderedTimeline}</div>
        ) : null}
      </ActivityPanel>
    </div>
  );
}
