import { fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ThemeProvider } from "@/app/context/ThemeContext";
import AevoraMarkdown from "@/app/dashboard/aevora/_components/Markdown";
import DeepSpaceMarkdownRenderer from "@/app/dashboard/deepspace/_components/DeepSpaceMarkdownRenderer";
import MarkdownRenderer from "@/app/dashboard/query/_components/MarkdownRenderer";
import { buildRichWidgetHtml } from "@/app/dashboard/_components/RichCodePreviews";

const { saveAevoraFileMock } = vi.hoisted(() => ({ saveAevoraFileMock: vi.fn() }));

vi.mock("@/app/dashboard/aevora/_lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/dashboard/aevora/_lib/api")>();
  return { ...actual, saveAevoraFile: saveAevoraFileMock };
});

const surfaces = [
  {
    name: "DeepSpace",
    widgetTestId: "deepspace-widget-block",
    iframeTitle: "DeepSpace Interactive Widget",
    render: (content: string, streaming = false) =>
      render(<DeepSpaceMarkdownRenderer content={content} streaming={streaming} />, {
        wrapper: ThemeProvider,
      }),
  },
  {
    name: "Grounded Query",
    widgetTestId: "query-widget-block",
    iframeTitle: "Query Interactive Widget",
    render: (content: string, streaming = false) =>
      render(<MarkdownRenderer content={content} streaming={streaming} />),
  },
  {
    name: "Aevora",
    widgetTestId: "aevora-widget-block",
    iframeTitle: "Aevora Interactive Widget",
    render: (content: string, streaming = false) =>
      render(<AevoraMarkdown content={content} streaming={streaming} />),
  },
];

afterEach(() => {
  vi.clearAllMocks();
});

describe("rich widget preview security", () => {
  it("adds a restrictive CSP to HTML fragments and complete HTML documents", () => {
    const sources = [
      buildRichWidgetHtml("<button>Self-contained</button>", "fragment", "resize"),
      buildRichWidgetHtml(
        "<!doctype html><html><head><title>Widget</title></head><body>Self-contained</body></html>",
        "document",
        "resize",
      ),
    ];

    for (const srcdoc of sources) {
      expect(srcdoc).toContain("connect-src 'none'");
      expect(srcdoc).toContain("frame-src 'none'");
      expect(srcdoc.indexOf("Content-Security-Policy")).toBeLessThan(srcdoc.indexOf("<script>"));
    }
  });

  it("centers standalone SVG previews with balanced padding and overflow visible", () => {
    const svgDoc = buildRichWidgetHtml(
      '<svg width="140" height="140" viewBox="0 0 140 140"><circle cx="70" cy="70" r="40" /></svg>',
      "svg-preview",
      "resize",
    );

    expect(svgDoc).toContain("align-items: center");
    expect(svgDoc).toContain("justify-content: center");
    expect(svgDoc).toContain("min-height: max(220px, 100vh)");
    expect(svgDoc).toContain("overflow: visible");
  });
});

describe.each(surfaces)(
  "$name rich Markdown parity",
  ({ render: renderMarkdown, widgetTestId, iframeTitle }) => {
    it("renders plain and quoted callouts, collapsibles, status aliases, and keycaps", () => {
      const view = renderMarkdown(
        "[!TIP] Plain tip\n\n> [!NOTE]\n> Quoted note\n\n> [!IMPORTANT]\n> Important detail\n\n> [!WARNING]\n> Quoted warning\n\n> [!CAUTION]\n> Caution detail\n\n> [!COLLAPSE] More details\n> Hidden explanation\n\n`pill:done:Complete` `badge:success:Ready` `pill:warn:Review` `badge:error:Failed` `pill:info:FYI` `kbd:Ctrl+K`",
      );

      expect(view.container.querySelector('[data-callout-kind="TIP"]')).toHaveTextContent(
        "Plain tip",
      );
      expect(view.container.querySelector('[data-callout-kind="NOTE"]')).toHaveTextContent(
        "Quoted note",
      );
      expect(view.container.querySelector('[data-callout-kind="IMPORTANT"]')).toHaveTextContent(
        "Important detail",
      );
      expect(view.container.querySelector('[data-callout-kind="WARNING"]')).toHaveTextContent(
        "Quoted warning",
      );
      expect(view.container.querySelector('[data-callout-kind="CAUTION"]')).toHaveTextContent(
        "Caution detail",
      );
      expect(
        view.container.querySelector('details[data-callout-kind="DETAILS"]'),
      ).toHaveTextContent("Hidden explanation");
      expect(view.container.querySelector('[data-status-pill="done"]')).toHaveTextContent(
        "Complete",
      );
      expect(view.container.querySelector('[data-status-pill="success"]')).toHaveTextContent(
        "Ready",
      );
      expect(view.container.querySelector('[data-status-pill="warn"]')).toHaveTextContent("Review");
      expect(view.container.querySelector('[data-status-pill="error"]')).toHaveTextContent(
        "Failed",
      );
      expect(view.container.querySelector('[data-status-pill="info"]')).toHaveTextContent("FYI");
      expect(view.container.querySelector("kbd")).toHaveTextContent("Ctrl+K");
    });

    it.each([
      ["widget", "<button>Interactive</button>"],
      ["ui", "<button>Interactive</button>"],
      ["generative-ui", "<button>Interactive</button>"],
      ["svg", '<svg width="40" height="20"><rect width="40" height="20" /></svg>'],
      ["xml", '<svg width="40" height="20"><rect width="40" height="20" /></svg>'],
    ])("previews the %s fence in its own sandboxed widget", (language, source) => {
      const view = renderMarkdown(`\`\`\`${language}\n${source}\n\`\`\``);
      const iframe = view.container.querySelector(`iframe[title="${iframeTitle}"]`);

      expect(view.getByTestId(widgetTestId)).toBeInTheDocument();
      expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
      expect(iframe).toHaveAttribute("srcdoc", expect.stringContaining("connect-src 'none'"));
      expect(iframe).toHaveAttribute("srcdoc", expect.stringContaining("frame-src 'none'"));
    });

    it("keeps incomplete widgets behind the shared streaming placeholder", () => {
      const view = renderMarkdown("```widget\n<button>Still building</button>", true);

      expect(view.getByText("Building interactive widget…")).toBeInTheDocument();
      expect(view.queryByTestId(widgetTestId)).not.toBeInTheDocument();
    });

    it("keeps preview, code, copy, download, and fullscreen controls on its own widget", () => {
      const view = renderMarkdown("```widget\n<button>Control check</button>\n```");

      expect(view.getByRole("button", { name: "Download widget (.html)" })).toBeInTheDocument();
      expect(
        view.getByRole("button", { name: "Save widget to Aevora Workspace" }),
      ).toBeInTheDocument();
      expect(view.getByRole("button", { name: "Expand widget fullscreen" })).toBeInTheDocument();
      expect(view.getByRole("button", { name: "Copy widget source" })).toBeInTheDocument();
      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.getByTestId(widgetTestId)).toHaveTextContent("<button>Control check</button>");
      expect(
        view.getByTestId(widgetTestId).querySelector('pre code span[style*="color"]'),
      ).toBeTruthy();
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.container.querySelector(`iframe[title="${iframeTitle}"]`)).toBeInTheDocument();
      fireEvent.click(view.getByRole("button", { name: "Expand widget fullscreen" }));
      expect(view.getByRole("dialog")).toBeInTheDocument();
    });

    it("saves widget HTML to Aevora Workspace and reports success", async () => {
      saveAevoraFileMock.mockResolvedValueOnce({ filename: "widget.html", content: "<html />" });
      const view = renderMarkdown("```widget\n<button>Persist me</button>\n```");

      fireEvent.click(view.getByRole("button", { name: "Save widget to Aevora Workspace" }));

      await waitFor(() => {
        expect(saveAevoraFileMock).toHaveBeenCalledWith(
          expect.stringMatching(/^widget-\d+\.html$/),
          expect.stringContaining("<button>Persist me</button>"),
        );
      });
      expect(await view.findByText("Saved")).toBeInTheDocument();
    });

    it("shows a retryable error when workspace saving fails", async () => {
      saveAevoraFileMock.mockRejectedValueOnce(new Error("workspace unavailable"));
      const view = renderMarkdown("```widget\n<button>Retry me</button>\n```");

      fireEvent.click(view.getByRole("button", { name: "Save widget to Aevora Workspace" }));

      expect(await view.findByRole("alert")).toHaveTextContent(
        "Could not save widget to Aevora Workspace. Try again.",
      );
      expect(view.getByRole("button", { name: "Save widget to Aevora Workspace" })).toBeEnabled();
    });

    it("reports an unsuccessful workspace response and allows another save", async () => {
      saveAevoraFileMock.mockResolvedValueOnce(null);
      const view = renderMarkdown("```widget\n<button>Retry after response</button>\n```");

      fireEvent.click(view.getByRole("button", { name: "Save widget to Aevora Workspace" }));

      expect(await view.findByRole("alert")).toHaveTextContent(
        "Could not save widget to Aevora Workspace. Try again.",
      );
      expect(view.getByRole("button", { name: "Save widget to Aevora Workspace" })).toBeEnabled();
    });

    it("renders diff, ASCII diagram, syntax-highlighted code, and GFM tables", () => {
      const source = [
        "```diff",
        "@@ -1 +1 @@",
        "-old value",
        "+new value",
        "```",
        "",
        "```text",
        "┌──────────┐",
        "│ SERVICE  │",
        "└────┬─────┘",
        "     ↓",
        "┌──────────┐",
        "│ STORAGE  │",
        "└──────────┘",
        "```",
        "",
        "```typescript",
        'const state = "ready";',
        "```",
        "",
        "| Name | State |",
        "| --- | --- |",
        "| Widget | Ready |",
      ].join("\n");
      const view = renderMarkdown(source);

      expect(view.getByTestId("diff-preview")).toHaveTextContent("+new value");
      expect(view.getByTestId("ascii-diagram-preview")).toHaveTextContent("SERVICE");
      expect(
        view.container.querySelector(
          'pre[data-testid="highlighted-code-block"] code span[style*="color"]',
        ) ??
          view.container.querySelector(
            'pre code[data-code-language="typescript"] span[style*="color"]',
          ),
      ).toBeTruthy();
      expect(view.getByRole("table")).toHaveTextContent("Widget");
    });

    it("renders syntax-highlighted tokens when switching a widget to its Code view", () => {
      const view = renderMarkdown(
        "```widget\n<!DOCTYPE html>\n<html><head><style>body { padding: 2rem; }</style></head><body><h1>Counter</h1></body></html>\n```",
      );

      const widget = view.getByTestId(widgetTestId);
      fireEvent.click(view.getByRole("button", { name: "Code" }));

      expect(widget.querySelector('pre code span[style*="color"]')).toBeTruthy();
    });
  },
);
