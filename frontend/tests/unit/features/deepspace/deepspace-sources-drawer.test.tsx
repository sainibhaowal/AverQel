import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import DeepSpaceSourcesDrawer, {
  extractNativeResearchSummary,
  stripDeepSpaceSourcesSection,
} from "@/app/dashboard/deepspace/_components/DeepSpaceSourcesDrawer";

describe("DeepSpaceSourcesDrawer", () => {
  it("shows a compact source tile and opens fetched details in a right-side drawer", async () => {
    render(
      <DeepSpaceSourcesDrawer
        placement="footer"
        content="> *Native web research · 4 searches · 20 results considered · 2 pages fetched · 2 pages blocked*"
        timeline={[
          {
            id: "source-step",
            stepId: "source-step",
            turnIndex: 1,
            phase: "exploring",
            type: "tool_call",
            title: "Search",
            status: "completed",
            startedAt: new Date().toISOString(),
            toolName: "web_search",
            toolOutput: JSON.stringify({
              citations: [
                {
                  title: "Official source",
                  url: "https://example.com/official",
                  snippet: "A verified search result.",
                  favicon: "https://cdn.example.com/official-icon.png",
                  published_date: "2026-11-28",
                },
              ],
            }),
          },
          {
            id: "read-step",
            stepId: "read-step",
            turnIndex: 1,
            phase: "exploring",
            type: "tool_call",
            title: "Read page",
            status: "completed",
            startedAt: new Date().toISOString(),
            toolName: "url_read",
            toolOutput: JSON.stringify({
              url: "https://example.com/official",
              title: "Official source",
              text: "The complete fetched source text.",
              retrieval_status: "read_full",
              retrieval_method: "static_reader",
            }),
          },
        ]}
      />,
    );

    const sourceButton = screen.getByRole("button", { name: "Open 1 source" });
    expect(sourceButton.parentElement).toHaveClass("shrink-0");
    fireEvent.click(sourceButton);

    expect(screen.getByRole("dialog", { name: "Sources" })).toBeInTheDocument();
    expect(
      screen.getByText(/Native web research · 4 searches · 20 results considered/),
    ).toBeInTheDocument();
    expect(screen.getByText("A verified search result.")).toBeInTheDocument();
    expect(screen.getByText("The complete fetched source text.")).toBeInTheDocument();
    expect(screen.getAllByTestId("deepspace-source-icon")[0]).toHaveAttribute(
      "src",
      "https://cdn.example.com/official-icon.png",
    );
    expect(screen.getByRole("link", { name: /Official source/ })).toHaveAttribute(
      "href",
      "https://example.com/official",
    );

    fireEvent.click(screen.getByRole("button", { name: "Close sources" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Sources" })).not.toBeInTheDocument();
    });
  });

  it("does not render a source tile when no research tool produced a URL", () => {
    render(
      <DeepSpaceSourcesDrawer
        timeline={[
          {
            id: "progress-step",
            stepId: "progress-step",
            turnIndex: 1,
            phase: "exploring",
            type: "tool_call",
            title: "Progress",
            status: "completed",
            startedAt: new Date().toISOString(),
            toolName: "todo_write",
            toolOutput: "No sources here.",
          },
        ]}
      />,
    );

    expect(screen.queryByRole("button", { name: /Open .*source/ })).not.toBeInTheDocument();
  });

  it("uses a saved Markdown Sources section as a reload-safe fallback", () => {
    render(
      <DeepSpaceSourcesDrawer
        content={
          "Answer text.\n\n### Sources\n[R1] [Saved source](https://example.com/saved) — read in full"
        }
      />,
    );

    expect(screen.getByRole("button", { name: "Open 1 source" })).toBeInTheDocument();
    expect(
      stripDeepSpaceSourcesSection(
        "Answer text.\n\n> *Native web research · 4 searches · 20 results considered*\n\n### Sources\n[R1] [Saved source](https://example.com/saved)",
      ),
    ).toBe("Answer text.");
    expect(
      extractNativeResearchSummary("> *Native web research · 4 searches · 20 results considered*"),
    ).toBe("Native web research · 4 searches · 20 results considered");
  });

  it("uses a colorful profile icon when the provider has no usable favicon", () => {
    render(
      <DeepSpaceSourcesDrawer
        content={"### Sources\n[R1] [Saved source](https://example.com/saved)"}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Open 1 source" }));
    expect(screen.getByRole("img", { name: "example.com icon" })).toBeInTheDocument();
    expect(screen.queryByTestId("deepspace-source-icon")).not.toBeInTheDocument();
  });
});
