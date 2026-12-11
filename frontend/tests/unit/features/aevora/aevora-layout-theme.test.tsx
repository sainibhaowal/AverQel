import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

import AevoraMarkdown from "@/app/dashboard/aevora/_components/Markdown";
import {
  copyAevoraPath,
  createAevoraSession,
  renameAevoraPath,
  updateAevoraSession,
} from "@/app/dashboard/aevora/_lib/api";

vi.mock("@/lib/api", () => ({
  fetchWithAuth: vi.fn(async () => ({
    ok: true,
    status: 200,
    json: async () => ({
      session_id: "s-1",
      title: "Test",
      pinned: false,
      provider_id: null,
      model: null,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      messages: [],
    }),
  })),
}));

describe("Aevora theme-aware Markdown/Widget and API contracts", () => {
  it("uses theme-aware classes on callouts, code blocks, kbd, and widget blocks for light & dark modes", () => {
    const sample = [
      "> [!NOTE]",
      "> Theme-aware callout",
      "",
      "> [!CARD] Cost per Query **$0.008**",
      "> Target: < $0.01",
      "",
      "Press `kbd:Ctrl+K` or check `pill:ok:Online` and `inline_code`.",
      "",
      "```ts",
      "const x = 1;",
      "```",
      "",
      "```widget",
      "<div>Hello</div>",
      "```",
    ].join("\n");

    const { container } = render(<AevoraMarkdown content={sample} />);

    const callout = container.querySelector("[data-callout-kind='NOTE']");
    expect(callout?.className).toContain("border-glass-border");
    expect(callout?.className).not.toContain("border-white/10");

    const cardCallout = container.querySelector("[data-callout-kind='CARD']");
    expect(cardCallout).not.toBeNull();
    expect(cardCallout?.textContent).not.toContain("[!CARD]");
    expect(cardCallout?.textContent).toContain("Cost per Query");

    const pre = container.querySelector("pre");
    expect(pre?.className).toContain("border-glass-border");
    expect(pre?.className).toContain("dark:bg-black/35");

    const kbd = container.querySelector("kbd");
    expect(kbd?.className).toContain("border-glass-border");
    expect(kbd?.className).not.toContain("border-white/20");

    const widget = screen.getByTestId("aevora-widget-block");
    expect(widget.className).toContain("border-glass-border");
    expect(widget.className).toContain("dark:bg-black/30");
  });

  it("sends backend-compatible payloads for sessions and workspace path operations", async () => {
    const { fetchWithAuth } = await import("@/lib/api");
    const mockFetch = vi.mocked(fetchWithAuth);
    mockFetch.mockClear();

    await createAevoraSession({
      title: "Session A",
      provider_id: "prov-1",
      model: "gemini-4-live",
    });
    expect(mockFetch).toHaveBeenLastCalledWith(
      "/voice/aevora/sessions",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          title: "Session A",
          provider_id: "prov-1",
          model: "gemini-4-live",
        }),
      }),
    );

    await updateAevoraSession("s-1", {
      title: "Updated",
      pinned: true,
      provider_id: "prov-2",
      model: "sonic-preview",
      messages: [],
    });
    expect(mockFetch).toHaveBeenLastCalledWith(
      "/voice/aevora/sessions/s-1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          title: "Updated",
          pinned: true,
          provider_id: "prov-2",
          model: "sonic-preview",
          messages: [],
        }),
      }),
    );

    await renameAevoraPath("a.txt", "b.txt");
    expect(mockFetch).toHaveBeenLastCalledWith(
      "/voice/aevora/files/rename",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ src: "a.txt", dst: "b.txt" }),
      }),
    );

    await copyAevoraPath("b.txt", "c.txt");
    expect(mockFetch).toHaveBeenLastCalledWith(
      "/voice/aevora/files/copy",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ src: "b.txt", dst: "c.txt" }),
      }),
    );
  });
});
