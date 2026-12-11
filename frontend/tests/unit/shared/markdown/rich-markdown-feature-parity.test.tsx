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

    it("renders interactive calendar event cards with Preview/Code toggle and action state transitions", async () => {
      const calendarJson = JSON.stringify({
        title: "Upcoming Agenda",
        events: [
          {
            title: "Team Sync",
            startTime: "9:00 AM",
            endTime: "10:00 AM",
            location: "Conference Room A",
            eventColor: "#3b82f6",
          },
          {
            title: "Schedule Meeting",
            startTime: "Tomorrow, 10:00 AM",
            eventColor: "#22c55e",
            label: "New Event",
            variant: "action",
            completedLabel: "Confirmed",
            isDotted: true,
          },
          {
            title: "Cancel Appointment",
            startTime: "Friday, 2:00 PM",
            eventColor: "#ef4444",
            variant: "action",
            buttonColor: "danger",
            actionLabel: "Cancel",
            completedLabel: "Cancelled",
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`calendar\n${calendarJson}\n\`\`\``);

      expect(view.getByText("Upcoming Agenda")).toBeInTheDocument();
      expect(view.getByText("3 events")).toBeInTheDocument();
      expect(view.getByText("Team Sync")).toBeInTheDocument();
      expect(view.getByText("9:00 AM - 10:00 AM")).toBeInTheDocument();
      expect(view.getByText("Conference Room A")).toBeInTheDocument();
      expect(view.getByText("New Event")).toBeInTheDocument();

      // Trigger action button and verify idle -> loading -> completed
      const confirmBtn = view.getByRole("button", { name: "Confirm" });
      fireEvent.click(confirmBtn);
      expect(confirmBtn).toBeDisabled();

      await waitFor(() => {
        expect(view.getByRole("button", { name: "Confirmed" })).toBeDisabled();
      });

      // Toggle Code / Preview
      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Team Sync"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("Team Sync")).toBeInTheDocument();
    });

    it("renders component preview tooltips on hover/focus with fallback and Preview/Code toggle", async () => {
      const previewJson = JSON.stringify({
        title: "Component Library",
        items: [
          {
            componentName: "todo-item",
            label: "Hover me: Todo Item",
            side: "right",
          },
          {
            componentName: "unknown-widget",
            label: "Hover me: Unknown",
            side: "top",
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`component-preview\n${previewJson}\n\`\`\``);

      expect(view.getByText("Component Library")).toBeInTheDocument();
      const todoBtn = view.getByRole("button", { name: "Hover me: Todo Item" });
      fireEvent.mouseEnter(todoBtn.parentElement!);
      expect(view.getByRole("tooltip")).toHaveTextContent("Review Q3 roadmap");
      fireEvent.mouseLeave(todoBtn.parentElement!);
      await waitFor(() => {
        expect(view.queryByRole("tooltip")).not.toBeInTheDocument();
      });

      const unknownBtn = view.getByRole("button", { name: "Hover me: Unknown" });
      fireEvent.focus(unknownBtn.parentElement!);
      expect(view.getByRole("tooltip")).toHaveTextContent("Preview not found");

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"todo-item"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByRole("button", { name: "Hover me: Todo Item" })).toBeInTheDocument();
    });

    it("renders interactive email compose cards with recipient editing, subject/body edit, and Preview/Code toggle", async () => {
      const emailJson = JSON.stringify({
        to: ["team@example.com", "alice@example.com"],
        subject: "Action Required: Project Update",
        body: "Hi team,\n\nPlease review the update by EOD.",
        draft_id: "draft-123",
        thread_id: "thread-456",
      });

      const view = renderMarkdown(`\`\`\`email\n${emailJson}\n\`\`\``);

      expect(view.getAllByText("Email Draft").length).toBeGreaterThanOrEqual(1);
      expect(view.getByText("Reply")).toBeInTheDocument();
      expect(view.getByText("team@example.com")).toBeInTheDocument();
      expect(view.getByText("alice@example.com")).toBeInTheDocument();
      expect(view.getByText("Action Required: Project Update")).toBeInTheDocument();

      // Edit subject inline
      fireEvent.click(view.getByRole("button", { name: "Edit subject" }));
      const subjectInput = view.getByLabelText("Email subject");
      fireEvent.change(subjectInput, { target: { value: "Updated Project Update" } });
      fireEvent.click(view.getByRole("button", { name: "Save subject" }));
      expect(view.getByText("Updated Project Update")).toBeInTheDocument();

      // Open recipient modal and add a validated recipient
      fireEvent.click(view.getByRole("button", { name: "Edit Recipients" }));
      const modalInput = view.getByPlaceholderText("Add email...");
      fireEvent.change(modalInput, { target: { value: "invalid-email" } });
      fireEvent.click(view.getByRole("button", { name: "Add recipient email" }));
      expect(view.getByText("Invalid email address")).toBeInTheDocument();

      fireEvent.change(modalInput, { target: { value: "bob@example.com" } });
      fireEvent.click(view.getByRole("button", { name: "Add recipient email" }));
      fireEvent.click(view.getByRole("button", { name: /Done \(3\)/ }));
      expect(view.getByText("bob@example.com")).toBeInTheDocument();

      // Code / Preview toggle
      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent("Action Required: Project Update");
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByRole("button", { name: "Send Draft" })).toBeEnabled();
    });

    it("renders file preview cards with smart type badges, image thumbnails, upload progress, remove, and Preview/Code toggle", () => {
      const filesJson = JSON.stringify({
        title: "Attached Files",
        files: [
          {
            id: "1",
            url: "https://example.com/photo.jpg",
            name: "photo.jpg",
            type: "image/jpeg",
          },
          {
            id: "2",
            url: "#",
            name: "document.pdf",
            type: "application/pdf",
          },
          {
            id: "3",
            url: "#",
            name: "spreadsheet.xlsx",
            type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            isUploading: true,
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`files\n${filesJson}\n\`\`\``);

      expect(view.getByText("Attached Files")).toBeInTheDocument();
      expect(view.getByText("3 files")).toBeInTheDocument();
      expect(view.getByAltText("photo.jpg")).toBeInTheDocument();
      expect(view.getByText("document.pdf")).toBeInTheDocument();
      expect(view.getByText("PDF")).toBeInTheDocument();
      expect(view.getByText("SPREADSHEET")).toBeInTheDocument();
      expect(view.getByLabelText("Uploading spreadsheet.xlsx")).toBeInTheDocument();

      // Remove a file
      fireEvent.click(view.getByRole("button", { name: "Remove document.pdf" }));
      expect(view.queryByText("document.pdf")).not.toBeInTheDocument();
      expect(view.getByText("2 files")).toBeInTheDocument();

      // Code / Preview toggle
      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"document.pdf"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("SPREADSHEET")).toBeInTheDocument();
    });

    it("renders interactive link previews on hover for external markdown links", async () => {
      const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          data: {
            title: "GAIA Repository",
            description: "Open-source AI assistant UI components.",
            publisher: "GitHub",
            image: { url: "https://example.com/preview.png" },
            logo: { url: "https://example.com/favicon.ico" },
          },
        }),
      } as Response);

      try {
        const view = renderMarkdown(
          "Check out [GAIA repository](https://github.com/theexperiencecompany/gaia) for details.",
        );

        const link = view.getByRole("link", { name: "GAIA repository" });
        fireEvent.mouseEnter(link);

        const tooltip = await view.findByRole("tooltip");
        await waitFor(() => {
          expect(tooltip).toHaveTextContent("GAIA Repository");
        });
        expect(tooltip).toHaveTextContent("Open-source AI assistant UI components.");
        expect(tooltip).toHaveTextContent("GitHub");
      } finally {
        fetchSpy.mockRestore();
      }
    });

    it("renders interactive nested menus with submenu drill-down, selection feedback, and Preview/Code toggle", () => {
      const menuJson = JSON.stringify({
        title: "Workspace Menu",
        triggerLabel: "Open Menu",
        sections: [
          {
            title: "Resources",
            showDivider: true,
            items: [
              { key: "docs", label: "Documentation" },
              {
                key: "download",
                label: "Download",
                hasSubmenu: true,
                submenuItems: [
                  { key: "linux", label: "Linux" },
                  { key: "windows", label: "Windows" },
                ],
              },
            ],
          },
          {
            items: [{ key: "logout", label: "Sign Out", variant: "danger" }],
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`menu\n${menuJson}\n\`\`\``);

      expect(view.getByText("Workspace Menu")).toBeInTheDocument();
      fireEvent.click(view.getByRole("button", { name: "Open Menu" }));

      expect(view.getByRole("menuitem", { name: "Documentation" })).toBeInTheDocument();
      const downloadItem = view.getByRole("menuitem", { name: "Download" });
      fireEvent.mouseEnter(downloadItem);
      expect(view.getByRole("menuitem", { name: "Linux" })).toBeInTheDocument();

      fireEvent.click(view.getByRole("menuitem", { name: "Linux" }));
      expect(view.getByText("Selected: Linux")).toBeInTheDocument();

      // Code / Preview toggle
      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Documentation"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByRole("button", { name: "Open Menu" })).toBeInTheDocument();
    });

    it("renders notification cards with mark-as-read, action execution, and Preview/Code toggle", () => {
      const notifJson = JSON.stringify({
        title: "QelConnect Alerts",
        notifications: [
          {
            id: "notif-1",
            title: "New message from Alex",
            body: "Can we schedule a quick call?",
            status: "unread",
            createdAt: "2026-12-08T01:00:00Z",
            actions: [
              { id: "reply", label: "Reply", type: "modal", style: "primary" },
              { id: "archive", label: "Archive", type: "api_call" },
            ],
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`notification\n${notifJson}\n\`\`\``);

      expect(view.getByText("QelConnect Alerts")).toBeInTheDocument();
      expect(view.getByText("New message from Alex")).toBeInTheDocument();
      expect(view.getByText("Can we schedule a quick call?")).toBeInTheDocument();

      const replyBtn = view.getByRole("button", { name: "Reply" });
      fireEvent.click(replyBtn);
      expect(replyBtn).toBeDisabled();

      fireEvent.click(view.getByRole("button", { name: "Mark as read" }));
      expect(view.queryByRole("button", { name: "Mark as read" })).not.toBeInTheDocument();

      // Code / Preview toggle
      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"New message from Alex"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("New message from Alex")).toBeInTheDocument();
    });

    it("renders multi-series radar charts with axis values, legend, and Preview/Code toggle", () => {
      const radarJson = JSON.stringify({
        title: "Performance",
        angleKey: "skill",
        valueKeys: ["you", "team"],
        data: [
          { skill: "Speed", you: 82, team: 70 },
          { skill: "Accuracy", you: 91, team: 75 },
          { skill: "Reliability", you: 76, team: 80 },
        ],
      });

      const view = renderMarkdown(`\`\`\`radar\n${radarJson}\n\`\`\``);

      expect(view.getByText("Performance")).toBeInTheDocument();
      expect(view.getByRole("img", { name: "Performance" })).toBeInTheDocument();
      expect(view.getByText("82 / 70")).toBeInTheDocument();
      expect(view.getByText("Speed")).toBeInTheDocument();
      expect(view.getByText("you")).toBeInTheDocument();
      expect(view.getByText("team")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"angleKey": "skill"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByRole("img", { name: "Performance" })).toBeInTheDocument();
    });

    it("renders 3D raised CTA buttons with dynamic contrast and Preview/Code toggle", () => {
      const ctaJson = JSON.stringify({
        title: "Quick Launch",
        buttons: [
          { label: "Bright Yellow", color: "#facc15", size: "sm" },
          { label: "Deep Blue", color: "#1d4ed8", size: "lg" },
        ],
      });

      const view = renderMarkdown(`\`\`\`cta\n${ctaJson}\n\`\`\``);

      expect(view.getByText("Quick Launch")).toBeInTheDocument();
      const yellowBtn = view.getByRole("button", { name: "Bright Yellow" });
      const blueBtn = view.getByRole("button", { name: "Deep Blue" });

      expect(yellowBtn).toHaveStyle({ color: "#000000" });
      expect(blueBtn).toHaveStyle({ color: "#ffffff" });

      fireEvent.click(yellowBtn);
      expect(view.getByText("Triggered: Bright Yellow")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Bright Yellow"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByRole("button", { name: "Deep Blue" })).toBeInTheDocument();
    });

    it("renders compact KPI StatRow tiles with units, trends, and Preview/Code toggle", () => {
      const kpiJson = JSON.stringify({
        title: "Growth KPIs",
        items: [
          {
            title: "Active Users",
            value: "12,480",
            trend: "up",
            trendLabel: "+12.4%",
          },
          {
            title: "Churn Rate",
            value: "3.2",
            unit: "%",
            trend: "down",
            trendLabel: "-0.8%",
          },
          {
            title: "Avg. Session",
            value: "4m 32s",
            trend: "neutral",
            trendLabel: "No change",
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`kpi\n${kpiJson}\n\`\`\``);

      expect(view.getByText("Growth KPIs")).toBeInTheDocument();
      expect(view.getByText("3 KPIs")).toBeInTheDocument();
      expect(view.getByText("Active Users")).toBeInTheDocument();
      expect(view.getByText("12,480")).toBeInTheDocument();
      expect(view.getByText("+12.4%")).toBeInTheDocument();
      expect(view.getByText("%")).toBeInTheDocument();
      expect(view.getByText("No change")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Active Users"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("12,480")).toBeInTheDocument();
    });

    it("renders TwitterCard social posts with verified badge, quoted post, interactive engagement, and Preview/Code toggle", () => {
      const tweetJson = JSON.stringify({
        author: {
          name: "GAIA",
          handle: "trygaia",
          avatar: "https://example.com/avatar.png",
          verified: true,
        },
        content: "We just shipped 6 new components!",
        timestamp: "2025-12-15T08:55:00Z",
        likes: 142,
        retweets: 38,
        replies: 12,
        quoted: {
          author: {
            name: "AverQel",
            handle: "averqel",
            avatar: "",
          },
          content: "Seamless rich UI blocks across every surface.",
        },
      });

      const view = renderMarkdown(`\`\`\`tweet\n${tweetJson}\n\`\`\``);

      expect(view.getByText("GAIA")).toBeInTheDocument();
      expect(view.getByText("@trygaia")).toBeInTheDocument();
      expect(view.getByLabelText("Verified account")).toBeInTheDocument();
      expect(view.getByText("We just shipped 6 new components!")).toBeInTheDocument();
      expect(view.getByText("Seamless rich UI blocks across every surface.")).toBeInTheDocument();

      const likeBtn = view.getByRole("button", { name: "Like" });
      expect(likeBtn).toHaveTextContent("142");
      fireEvent.click(likeBtn);
      expect(likeBtn).toHaveTextContent("143");

      const retweetBtn = view.getByRole("button", { name: "Retweet" });
      expect(retweetBtn).toHaveTextContent("38");
      fireEvent.click(retweetBtn);
      expect(retweetBtn).toHaveTextContent("39");

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"trygaia"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("GAIA")).toBeInTheDocument();
    });

    it("renders interactive WeatherCard with unit switching, forecast, details, and Preview/Code toggle", () => {
      const weatherJson = JSON.stringify({
        name: "Tokyo",
        location: { city: "Tokyo", country: "Japan", region: null },
        weather: [
          { id: 501, main: "Rain", description: "moderate rain", icon: "10d" },
        ],
        main: {
          temp: 20,
          feels_like: 19,
          temp_min: 16,
          temp_max: 22,
          pressure: 1010,
          humidity: 80,
        },
        visibility: 7000,
        wind: { speed: 5.5, deg: 240 },
        dt: 1699641600,
        sys: { country: "JP", sunrise: 1699566000, sunset: 1699604400 },
        timezone: 32400,
        forecast: [
          {
            date: "2024-11-11",
            timestamp: 1699728000,
            temp_min: 15,
            temp_max: 21,
            humidity: 68,
            weather: { main: "Clear", description: "clear sky", icon: "01d" },
          },
        ],
      });

      const view = renderMarkdown(`\`\`\`weather\n${weatherJson}\n\`\`\``);

      expect(view.getByText("Tokyo")).toBeInTheDocument();
      expect(view.getByText("20°")).toBeInTheDocument();
      expect(view.getByText("moderate rain")).toBeInTheDocument();
      expect(view.getByText("Weekly Forecast")).toBeInTheDocument();

      // Switch Celsius -> Fahrenheit
      fireEvent.click(view.getByRole("button", { name: "Temperature settings" }));
      fireEvent.click(view.getByRole("button", { name: "°F" }));
      expect(view.getByText("68°")).toBeInTheDocument();

      // Expand Additional Information
      fireEvent.click(view.getByRole("button", { name: "Additional Information" }));
      expect(view.getByText("5.5 m/s")).toBeInTheDocument();
      expect(view.getByText("80%")).toBeInTheDocument();
      expect(view.getByText("7.0 km")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Tokyo"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("20°")).toBeInTheDocument();
    });

    it("renders WorkflowCard automations with tool categories, stats, Run action, and Preview/Code toggle", async () => {
      const workflowJson = JSON.stringify({
        title: "Daily Engineering Report",
        description: "Automated summary of Linear issues posted to Notion and Slack.",
        variant: "user",
        isActivated: true,
        triggerLabel: "9:00 AM Daily",
        totalExecutions: 1234,
        steps: [
          { id: "1", title: "Fetch Linear Issues", toolCategory: "linear" },
          { id: "2", title: "Summarize in Notion", toolCategory: "notion" },
          { id: "3", title: "Send to Slack", toolCategory: "slack" },
        ],
      });

      const view = renderMarkdown(`\`\`\`workflow\n${workflowJson}\n\`\`\``);

      expect(view.getByText("Daily Engineering Report")).toBeInTheDocument();
      expect(view.getByText("Active")).toBeInTheDocument();
      expect(view.getByText("9:00 AM Daily")).toBeInTheDocument();
      expect(view.getByText("1.2K runs")).toBeInTheDocument();

      const runBtn = view.getByRole("button", { name: "Run" });
      fireEvent.click(runBtn);
      expect(runBtn).toBeDisabled();

      await waitFor(() => {
        expect(view.getByRole("button", { name: "Run" })).toBeEnabled();
      });

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Daily Engineering Report"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("1.2K runs")).toBeInTheDocument();
    });

    it("renders GoalCard with progress bar, expandable milestones, and Preview/Code toggle", () => {
      const goalJson = JSON.stringify({
        title: "Q4 Launch Readiness",
        current: 68,
        target: 100,
        unit: "%",
        status: "on_track",
        targetDate: "Dec 20",
        milestones: [
          { id: "m1", title: "API Freeze", completed: true },
          { id: "m2", title: "Load Tests", completed: false },
        ],
      });

      const view = renderMarkdown(`\`\`\`goal\n${goalJson}\n\`\`\``);

      expect(view.getByText("Q4 Launch Readiness")).toBeInTheDocument();
      expect(view.getByText("On Track")).toBeInTheDocument();
      expect(view.getByText("68%")).toBeInTheDocument();
      expect(view.getByText("Target: Dec 20")).toBeInTheDocument();
      expect(view.getByText("API Freeze")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Q4 Launch Readiness"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("68%")).toBeInTheDocument();
    });

    it("renders interactive Todo checklists with completion counter, priority, subtasks, and Preview/Code toggle", () => {
      const todoJson = JSON.stringify({
        title: "Launch Checklist",
        items: [
          {
            id: "t1",
            title: "Verify migrations",
            completed: false,
            priority: "high",
            dueDate: "Today",
            subtasks: [{ id: "s1", title: "Run isolated tests", completed: true }],
          },
          { id: "t2", title: "Update release notes", completed: true, priority: "low" },
        ],
      });

      const view = renderMarkdown(`\`\`\`todo\n${todoJson}\n\`\`\``);

      expect(view.getByText("Launch Checklist")).toBeInTheDocument();
      expect(view.getByText("1 / 2 done")).toBeInTheDocument();
      expect(view.getByText("high")).toBeInTheDocument();
      expect(view.getByText("Today")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Verify migrations" }));
      expect(view.getByText("2 / 2 done")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Verify migrations"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("2 / 2 done")).toBeInTheDocument();
    });

    it("renders radial GaugeChart meters with score, thresholds, and Preview/Code toggle", () => {
      const gaugeJson = JSON.stringify({
        title: "System Health",
        value: 84,
        max: 100,
        unit: "%",
        label: "Reliability Score",
        subtitle: "All checks passing",
      });

      const view = renderMarkdown(`\`\`\`gauge\n${gaugeJson}\n\`\`\``);

      expect(view.getByText("System Health")).toBeInTheDocument();
      expect(view.getByRole("img", { name: "Reliability Score" })).toBeInTheDocument();
      expect(view.getByText("84")).toBeInTheDocument();
      expect(view.getByText("All checks passing")).toBeInTheDocument();

      fireEvent.click(view.getByRole("button", { name: "Code" }));
      expect(view.container.querySelector("pre code")).toHaveTextContent('"Reliability Score"');
      fireEvent.click(view.getByRole("button", { name: "Preview" }));
      expect(view.getByText("84")).toBeInTheDocument();
    });

    it("renders AuthorTooltip popover on hover over TwitterCard author", () => {
      const tweetJson = JSON.stringify({
        author: {
          name: "GAIA",
          handle: "trygaia",
          avatar: "",
          verified: true,
          role: "Open Source UI",
          bio: "Building interactive AI components.",
        },
        content: "Author tooltip test post",
        timestamp: "2025-12-15T08:55:00Z",
      });

      const view = renderMarkdown(`\`\`\`tweet\n${tweetJson}\n\`\`\``);
      const authorTrigger = view.getByText("GAIA").closest("[tabindex='0']");
      expect(authorTrigger).toBeTruthy();
      fireEvent.mouseEnter(authorTrigger!);

      const tooltip = view.getByRole("tooltip");
      expect(tooltip).toHaveTextContent("Open Source UI");
      expect(tooltip).toHaveTextContent("Building interactive AI components.");
    });

    it("normalizes dashboard/kpi_dashboard infographic JSON into a rendered infographic block", () => {
      const legacyInfographicJson = JSON.stringify({
        title: "Generative AI / LLM Infographic",
        type: "infographic",
        layout: "dashboard",
        system_flow: ["Data Sources", "Ingestion", "Metric Calculation"],
        kpi_dashboard: [
          { category: "Adoption", title: "Active Teams", value: "84%" },
          { category: "Latency", title: "P95 Latency", value: "210ms" },
        ],
      });

      const view = renderMarkdown(`\`\`\`infographic\n${legacyInfographicJson}\n\`\`\``);
      expect(view.getByText("Generative AI / LLM Infographic")).toBeInTheDocument();
      expect(view.getByText("Active Teams")).toBeInTheDocument();
      expect(view.getByText("84%")).toBeInTheDocument();
      expect(view.getByText("P95 Latency")).toBeInTheDocument();
      expect(view.getByText("210ms")).toBeInTheDocument();
    });
  },
);
