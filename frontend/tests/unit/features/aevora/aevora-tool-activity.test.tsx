import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AevoraTranscriptEntry } from "@/app/context/VoiceAssistantContext";
import AevoraMessageSources from "@/app/dashboard/aevora/_components/AevoraMessageSources";
import AevoraRunActivity from "@/app/dashboard/aevora/_components/AevoraRunActivity";
import { collectAevoraSourceCollections } from "@/app/dashboard/aevora/_lib/sources";

const entry: AevoraTranscriptEntry = {
  id: "assistant-search-1",
  role: "assistant",
  text: "Here are the results.",
  timestamp: "12:30 PM",
  toolTimeline: [
    {
      id: "search-1",
      name: "web_search",
      phase: "searching",
      status: "done",
      startedAt: 1,
      request: "Batpol",
      displayResult: {
        kind: "web_search",
        query: "Batpol",
        results: [
          {
            title: "BATPOL | Ville de Fribourg",
            url: "https://www.ville-fribourg.ch/batpol",
            snippet: "The Batpol page for Fribourg.",
            source: "Ville de Fribourg",
          },
          {
            title: "BATPOL Fribourg - Pirmin Jung",
            url: "https://www.pirminjung.ch/batpol",
            snippet: "The Batpol project overview.",
            source: "Pirmin Jung",
          },
        ],
      },
    },
  ],
};

describe("Aevora tool activity presentation", () => {
  it("keeps completed tools collapsed and shows clickable result rows in one call card", () => {
    render(<AevoraRunActivity entry={entry} />);

    const activity = screen.getByRole("button", { name: "Aevora used tools" });
    expect(activity).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: /Search the web/ })).not.toBeInTheDocument();

    fireEvent.click(activity);
    const toolCall = screen.getByRole("button", { name: /Search the web.*Batpol/ });
    expect(screen.getAllByRole("button", { name: /Search the web/ })).toHaveLength(1);
    expect(screen.queryByText("Activity timeline · 1 step")).not.toBeInTheDocument();
    expect(screen.queryByText("Sources:")).not.toBeInTheDocument();

    fireEvent.click(toolCall);
    expect(screen.getByText("Found 2 sources for “Batpol”.")).toBeInTheDocument();
    expect(document.querySelector('[data-slot="web-search"]')).toBeInTheDocument();
    const expandedTool = document.querySelector('[data-slot="tool-call"]');
    expect(expandedTool?.querySelector('[data-slot="tool-call-request"]')).toBeInTheDocument();
    expect(expandedTool?.querySelector('[data-slot="tool-call-result"]')).toBeInTheDocument();
    expect(expandedTool?.querySelectorAll('[data-slot="tool-call-row"]')).toHaveLength(2);
    expect(expandedTool?.querySelector("hr")).toBeNull();
    expect(screen.getAllByRole("link")).toHaveLength(2);
    expect(
      screen.getByRole("link", { name: "BATPOL | Ville de Fribourg (www.ville-fribourg.ch)" }),
    ).toHaveAttribute("href", "https://www.ville-fribourg.ch/batpol");
    expect(document.querySelectorAll('[data-slot="link-preview"]')).toHaveLength(0);
  });

  it("shows every unique source and opens the source workspace from the compact row", () => {
    const collection = collectAevoraSourceCollections([
      { ...entry, id: "user-1", role: "user" },
      entry,
    ]).get(entry.id);
    const onOpen = vi.fn();
    render(<AevoraMessageSources collection={collection} onOpen={onOpen} />);

    const sourceRow = screen.getByRole("button", { name: "Open 2 sources" }).parentElement;
    expect(sourceRow).not.toBeNull();
    const sourceButtons = within(sourceRow as HTMLElement).getAllByRole("button", {
      name: /Open source/,
    });
    expect(sourceButtons).toHaveLength(2);
    fireEvent.click(sourceButtons[1]);
    expect(onOpen).toHaveBeenCalledWith("https://www.pirminjung.ch/batpol");
  });

  it("aggregates many searches under the final assistant entry of each user turn", () => {
    const searches = Array.from({ length: 7 }, (_, index) => ({
      id: `assistant-${index}`,
      role: "assistant" as const,
      text: index === 6 ? "Final answer" : "Searching…",
      timestamp: "12:30 PM",
      toolTimeline: [
        {
          id: `search-${index}`,
          name: "web_search",
          phase: "searching" as const,
          status: "done" as const,
          startedAt: index,
          displayResult: {
            kind: "web_search" as const,
            query: `query ${index}`,
            results: [
              {
                title: `Result ${index}`,
                url: `https://example.com/${index}`,
                snippet: `Snippet ${index}`,
              },
            ],
          },
        },
      ],
    }));
    const user = { id: "user-1", role: "user" as const, text: "Research", timestamp: "12:30 PM" };
    const nextUser = { ...user, id: "user-2", text: "Another question" };
    const nextAssistant = { ...entry, id: "assistant-next" };
    const collections = collectAevoraSourceCollections([
      user,
      ...searches,
      nextUser,
      nextAssistant,
    ]);

    expect(collections.has("assistant-0")).toBe(false);
    expect(collections.get("assistant-6")?.sources).toHaveLength(7);
    expect(collections.get("assistant-6")?.searches).toBe(7);
    expect(collections.get("assistant-next")?.sources).toHaveLength(2);
  });
});
