import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";

import DeepSpaceMarkdownRenderer from "@/app/dashboard/deepspace/_components/DeepSpaceMarkdownRenderer";
import DeepSpaceRichContent from "@/app/dashboard/deepspace/_components/DeepSpaceRichContent";
import { ThemeProvider } from "@/app/context/ThemeContext";
import { normalizeMarkdown } from "@/app/dashboard/deepspace/_lib/markdown";
import type { StructuredBlock } from "@/app/dashboard/deepspace/_lib/deepspace-stream";

vi.mock("mermaid", () => ({
  default: {
    initialize: vi.fn(),
    parse: vi.fn(async () => ({})),
    render: vi.fn(async (_id: string, source: string) => {
      const label = source.includes("C") ? "C" : "B";
      return { svg: `<svg data-diagram="${label}"><text>${label}</text></svg>` };
    }),
  },
}));

describe("DeepSpace markdown streaming", () => {
  it("renders headings and emphasis before the response finishes", () => {
    render(
      <DeepSpaceMarkdownRenderer
        streaming
        content={"## Live heading\n\nThis is **already visible** while tokens are arriving."}
      />,
    );

    expect(screen.getByText("Live heading").tagName.toLowerCase()).toBe("h2");
    expect(screen.getByText("already visible").tagName.toLowerCase()).toBe("strong");
  });

  it("renders Markdown used inside request cards instead of exposing syntax", () => {
    render(
      <DeepSpaceMarkdownRenderer
        compact
        content={
          "Here are options:\n\n- **Research the AI market** — latest trends\n- **Track Alphabet/Google** — follow earnings"
        }
      />,
    );

    expect(screen.getByText("Research the AI market").tagName.toLowerCase()).toBe("strong");
    expect(screen.getByText("Track Alphabet/Google").tagName.toLowerCase()).toBe("strong");
    expect(screen.queryByText(/\*\*Research the AI market\*\*/)).not.toBeInTheDocument();
    expect(screen.getByRole("list")).toBeInTheDocument();
  });

  it("renders long HTML in an adjustable, internally scrollable preview and keeps its code editable", () => {
    const htmlSource = Array.from(
      { length: 40 },
      (_, index) => `<section data-row="${index}">Generated content</section>`,
    ).join("\n");
    render(<DeepSpaceMarkdownRenderer content={`\`\`\`html\n${htmlSource}\n\`\`\``} />);

    expect(screen.getByTestId("deepspace-html-preview")).toBeInTheDocument();
    expect(screen.getByTitle("DeepSpace HTML preview")).toHaveAttribute(
      "srcdoc",
      expect.stringContaining('<section data-row="39">Generated content</section>'),
    );
    expect(screen.getByLabelText("HTML source editor")).toHaveValue(htmlSource);
    const heightControl = screen.getByLabelText("Preview height");
    fireEvent.change(heightControl, { target: { value: "520" } });
    expect(screen.getByTitle("DeepSpace HTML preview")).toHaveStyle({ height: "520px" });
  });

  it("edits HTML live, opens an in-app expanded view, and saves the document to Library", async () => {
    const onSaveHtmlArtifact = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`html\n<h1>First heading</h1>\n\`\`\``}
        messageId="message-html"
        onSaveHtmlArtifact={onSaveHtmlArtifact}
      />,
    );

    const editor = screen.getByRole("textbox", { name: "HTML source editor" });
    fireEvent.change(editor, { target: { value: "<h1>Updated heading</h1>" } });
    expect(screen.getByTitle("DeepSpace HTML preview")).toHaveAttribute(
      "srcdoc",
      expect.stringContaining("Updated heading"),
    );
    expect(screen.getByRole("button", { name: "Download HTML" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export HTML preview as PNG" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export HTML preview as PDF" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Expand HTML preview" }));
    expect(screen.getByRole("dialog", { name: "Expanded HTML preview" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close expanded HTML preview" }));

    fireEvent.click(
      screen.getByRole("button", { name: "Save HTML artifact to DeepSpace Library" }),
    );
    await waitFor(() => expect(onSaveHtmlArtifact).toHaveBeenCalledTimes(1));
    expect(onSaveHtmlArtifact).toHaveBeenCalledWith(
      "deepspace-html-message-html.html",
      expect.stringContaining("Updated heading"),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Saved HTML artifact to DeepSpace Library.",
    );
  });

  it("colors variables and numbers in non-markup code fences", () => {
    const { container } = render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`typescript
const result = value + 42;
\`\`\``}
      />,
    );

    const styledSpans = Array.from(
      container.querySelectorAll('pre code[data-code-language="typescript"] span[style*="color"]'),
    );

    expect(styledSpans.some((span) => span.textContent === "result")).toBe(true);
    expect(styledSpans.some((span) => span.textContent === "value")).toBe(true);
    expect(styledSpans.some((span) => span.textContent === "42")).toBe(true);
  });

  it("reuses completed Mermaid output without reusing stale diagram data", async () => {
    const mermaidFence = (source: string) => `\`\`\`mermaid\n${source}\n\`\`\``;
    const initialSource = "flowchart LR\nA --> B";
    const view = render(<DeepSpaceMarkdownRenderer content={mermaidFence(initialSource)} />, {
      wrapper: ThemeProvider,
    });

    await waitFor(() =>
      expect(view.container.querySelector('[data-visual-export-source="diagram"]')).toBeTruthy(),
    );
    const firstSvg = view.container.querySelector('[data-visual-export-source="diagram"]');

    view.rerender(
      <DeepSpaceMarkdownRenderer
        content={`${mermaidFence(initialSource)}\n\nThe deployment step follows.`}
      />,
    );
    expect(view.container.querySelector('[data-visual-export-source="diagram"]')).toBe(firstSvg);

    view.rerender(<DeepSpaceMarkdownRenderer content="The diagram is temporarily hidden." />);
    view.rerender(<DeepSpaceMarkdownRenderer content={mermaidFence(initialSource)} />);
    expect(view.container.querySelector('[data-visual-export-source="diagram"]')).toBeTruthy();

    view.rerender(<DeepSpaceMarkdownRenderer content={mermaidFence("flowchart LR\nA --> C")} />);
    await waitFor(() =>
      expect(
        view.container.querySelector('[data-visual-export-source="diagram"]'),
      ).toHaveTextContent("C"),
    );
  });

  it("gives Mermaid export options a visible hover and keyboard-focus state", async () => {
    render(<DeepSpaceMarkdownRenderer content={"```mermaid\nflowchart LR\nA --> B\n```"} />, {
      wrapper: ThemeProvider,
    });

    fireEvent.click(await screen.findByRole("button", { name: "Export Mermaid diagram" }));

    for (const label of ["Mermaid (.mmd)", "SVG", "PNG", "PDF"]) {
      expect(screen.getByRole("button", { name: label })).toHaveClass(
        "enabled:hover:bg-primary/10",
        "enabled:hover:text-primary",
        "focus-visible:ring-2",
        "transition-colors",
      );
    }
  });

  it("offers a rounded-square save action for Mermaid diagram artifacts", async () => {
    const onSaveVisualArtifact = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceMarkdownRenderer
        content={"```mermaid\nflowchart LR\nA --> B\n```"}
        messageId="mermaid-message"
        onSaveVisualArtifact={onSaveVisualArtifact}
      />,
      { wrapper: ThemeProvider },
    );

    const saveButton = screen.getByRole("button", { name: "Save diagram artifact" });
    expect(saveButton).toHaveClass("visual-export-action");
    fireEvent.click(saveButton);

    await waitFor(() => expect(onSaveVisualArtifact).toHaveBeenCalledOnce());
    expect(onSaveVisualArtifact).toHaveBeenCalledWith(
      expect.objectContaining({
        type: "diagram",
        block_id: expect.stringMatching(/^deepspace-mermaid-/),
        source: "mermaid",
        source_mermaid: "flowchart LR\nA --> B",
        source_markdown: "```mermaid\nflowchart LR\nA --> B\n```",
        schema_version: 1,
        revision: 0,
      }),
    );
    await waitFor(() => expect(saveButton).toHaveTextContent("Saved"));
  });

  it("shows Mermaid artifact save failures inline", async () => {
    const onSaveVisualArtifact = vi.fn().mockRejectedValue(new Error("Library is unavailable."));
    render(
      <DeepSpaceMarkdownRenderer
        content={"```mermaid\nflowchart LR\nA --> B\n```"}
        onSaveVisualArtifact={onSaveVisualArtifact}
      />,
      { wrapper: ThemeProvider },
    );

    fireEvent.click(screen.getByRole("button", { name: "Save diagram artifact" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Library is unavailable.");
  });

  it("keeps the Save artifact action on structured Mermaid diagram export controls", async () => {
    const onSaveVisualArtifact = vi.fn().mockResolvedValue(undefined);
    const diagram: StructuredBlock = {
      id: "saved-mermaid-diagram",
      type: "diagram",
      title: "Service flow",
      diagram_type: "mermaid_flowchart",
      source: "mermaid",
      syntax: "flowchart LR\nAPI --> Database",
    };
    render(<DeepSpaceRichContent blocks={[diagram]} onSaveVisualArtifact={onSaveVisualArtifact} />);

    fireEvent.click(screen.getByRole("button", { name: "Save diagram artifact" }));

    await waitFor(() => expect(onSaveVisualArtifact).toHaveBeenCalledWith(diagram));
  });

  it("keeps a rich diagram edit open when chat persistence is unavailable", async () => {
    const diagram: StructuredBlock = {
      id: "unpersisted-mermaid-diagram",
      type: "diagram",
      title: "Release plan",
      diagram_type: "mermaid_gantt",
      source: "mermaid",
      syntax:
        "gantt\n  title Launch\n  dateFormat YYYY-MM-DD\n  section Build\n  API :api, 2026-01-01, 3d",
    };
    render(<DeepSpaceRichContent blocks={[diagram]} />);

    fireEvent.click(screen.getByRole("button", { name: /edit structured/i }));
    fireEvent.change(screen.getByDisplayValue("API"), { target: { value: "Public API" } });
    fireEvent.click(screen.getByRole("button", { name: /save structured/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This diagram changed in another session.",
    );
    expect(screen.getByRole("button", { name: /save structured/i })).toBeInTheDocument();
  });

  it("keeps card edits open and reports a rejected revision save", async () => {
    const onVisualBlockChange = vi.fn().mockResolvedValue(false);
    const card: StructuredBlock = {
      id: "conflicted-card",
      type: "card",
      title: "Original title",
      content: "Card content.",
    };
    render(
      <DeepSpaceRichContent
        blocks={[card]}
        messageId="card-message"
        onVisualBlockChange={onVisualBlockChange}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit card" }));
    const editor = screen.getByRole("textbox", { name: "Edit card fields as JSON" });
    fireEvent.change(editor, {
      target: { value: JSON.stringify({ ...card, title: "Updated title" }, null, 2) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save card" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This card changed in another session.",
    );
    expect(screen.getByRole("textbox", { name: "Edit card fields as JSON" })).toBeInTheDocument();
    expect(onVisualBlockChange).toHaveBeenCalledWith(
      "card-message",
      expect.objectContaining({ title: "Updated title", revision: 1 }),
    );
  });

  it("shows Library save failures on the card and does not claim success", async () => {
    const onSaveVisualArtifact = vi
      .fn()
      .mockRejectedValue(new Error("The Library rejected this visual."));
    const card: StructuredBlock = {
      id: "library-failed-card",
      type: "card",
      title: "Library card",
      content: "Card content.",
    };
    render(<DeepSpaceRichContent blocks={[card]} onSaveVisualArtifact={onSaveVisualArtifact} />);

    fireEvent.click(screen.getByRole("button", { name: "Save card to Library" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The Library rejected this visual.");
    expect(screen.queryByText("Saved to Library.")).not.toBeInTheDocument();
  });

  it("does not offer a Library save action when no save handler exists", () => {
    const card: StructuredBlock = {
      id: "card-without-library-handler",
      type: "card",
      title: "Card without Library access",
      content: "Card content.",
    };
    render(<DeepSpaceRichContent blocks={[card]} />);

    expect(screen.queryByRole("button", { name: "Save card to Library" })).not.toBeInTheDocument();
  });

  it("renders streamed table rows instead of waiting for completion", () => {
    render(
      <DeepSpaceMarkdownRenderer
        streaming
        content={"| Name | Score |\n| --- | --- |\n| Alpha | 92 |\n| Beta | 88 |"}
      />,
    );

    expect(screen.getByText("Name").tagName.toLowerCase()).toBe("th");
    expect(screen.getByText("Alpha")).toBeInTheDocument();
    expect(screen.getByText("Beta")).toBeInTheDocument();
  });

  it("renders compact provider tables as a real table while streaming", () => {
    render(
      <DeepSpaceMarkdownRenderer
        streaming
        content={
          "| Game | Release | Genre | |------|---------| | **Avowed** | Feb 18, 2025 | RPG (Game Pass) | | **Monster Hunter Wilds** | Feb 28, 2025 | Action |"
        }
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Avowed")).toBeInTheDocument();
    expect(screen.getByText("Monster Hunter Wilds")).toBeInTheDocument();
  });

  it("promotes an abbreviated-separator table as rows arrive during streaming", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer
        streaming
        content={normalizeMarkdown("| Component | Detail | |---|")}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.queryByRole("cell", { name: "Core architecture" })).not.toBeInTheDocument();

    view.rerender(
      <DeepSpaceMarkdownRenderer
        streaming
        content={normalizeMarkdown(
          "| Component | Detail | |---| | Core architecture | Transformer + Mixture-of-Experts (MoE) |",
        )}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Component" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Core architecture" })).toBeInTheDocument();

    view.rerender(
      <DeepSpaceMarkdownRenderer
        streaming
        content={normalizeMarkdown(
          "| Component | Detail | |---| | Core architecture | Transformer + Mixture-of-Experts (MoE) | | How MoE works | A router selectively activates experts for each input. |",
        )}
      />,
    );

    expect(screen.getByRole("cell", { name: "How MoE works" })).toBeInTheDocument();
  });

  it("renders a table after its heading and introduction as soon as the separator arrives", () => {
    const prefix =
      "## Google — TPU-Centric AI Architecture\n\nGoogle builds its AI stack around custom TPU silicon and the AI Hypercomputer system design:\n\n";
    const view = render(
      <DeepSpaceMarkdownRenderer
        streaming
        content={`${prefix}| TPU System | Purpose | Key Specs |\n|---|`}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "Google — TPU-Centric AI Architecture" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "TPU System" })).toBeInTheDocument();

    view.rerender(
      <DeepSpaceMarkdownRenderer
        streaming
        content={`${prefix}| TPU System | Purpose | Key Specs | |---| | TPU 8t | Large-scale`}
      />,
    );

    expect(screen.getByRole("cell", { name: "TPU 8t" })).toBeInTheDocument();

    view.rerender(
      <DeepSpaceMarkdownRenderer
        streaming
        content={`${prefix}| TPU System | Purpose | Key Specs | |---| | TPU 8t | Large-scale foundation model training | Up to 2.7× better training performance |`}
      />,
    );

    expect(
      screen.getByRole("cell", { name: "Large-scale foundation model training" }),
    ).toBeInTheDocument();
  });

  it("saves a Markdown table to Library as an editable visual artifact", async () => {
    const onSaveVisualArtifact = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceMarkdownRenderer
        messageId="message-1"
        onSaveVisualArtifact={onSaveVisualArtifact}
        content={"| Name | Score |\n| --- | --- |\n| Alpha | 92 |"}
      />,
    );

    expect(screen.getByRole("button", { name: "Copy table" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Export table" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Save table to Library" }));

    await waitFor(() =>
      expect(onSaveVisualArtifact).toHaveBeenCalledWith(
        expect.objectContaining({
          id: expect.stringMatching(/^deepspace-table-message-1-/),
          type: "table",
          title: "Markdown table",
          headers: ["Name", "Score"],
          rows: [["Alpha", "92"]],
        }),
      ),
    );
  });

  it("saves a structured chat table to Library using its canonical block", async () => {
    const onSaveVisualArtifact = vi.fn().mockResolvedValue(undefined);
    const block = {
      id: "chat-table-1",
      type: "table" as const,
      title: "Scores",
      headers: ["Name", "Score"],
      rows: [["Alpha", "92"]],
    };
    render(<DeepSpaceRichContent blocks={[block]} onSaveVisualArtifact={onSaveVisualArtifact} />);

    fireEvent.click(screen.getByRole("button", { name: "Save table to Library" }));

    await waitFor(() => expect(onSaveVisualArtifact).toHaveBeenCalledWith(block));
  });

  it("renders compact science comparison tables after history reload", () => {
    render(
      <DeepSpaceMarkdownRenderer
        streaming={false}
        content={
          "| Feature | Positron + Electron | Antiproton + Proton | |--------------------|--------------------| | Complexity | Simple — both are fundamental | Complex — both are composite | | Products | Clean: 2 gamma rays | Messy: pions, kaons, gamma rays | | Energy | 1.022 MeV total | ~1.88 GeV total | | Real-world use | PET scans (medical imaging) | Cancer therapy research, physics experiments |"
        }
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Positron + Electron")).toBeInTheDocument();
    expect(screen.getByText("Cancer therapy research, physics experiments")).toBeInTheDocument();
  });

  it("recovers provider tables with a short separator and joined rows", () => {
    render(
      <DeepSpaceMarkdownRenderer
        streaming={false}
        content={
          "| Application | Status | Impact | |-------------|--------|\n| **PET Imaging** | ✅ Widely used | Detects cancer, Alzheimer's, heart disease | | **Antiproton Therapy** | 🔬 Experimental | Potentially 4-5x more effective than protons | | **Targeted Radionuclides** | 🔬 Research | Next-gen cancer treatments | | **FLASH Therapy** | 🏥 Clinical trials | Ultra-precise radiation delivery |"
        }
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("PET Imaging")).toBeInTheDocument();
    expect(screen.getByText("FLASH Therapy")).toBeInTheDocument();
  });

  it("renders completed Markdown structure immediately as live content changes", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer content="Recent AI developments." streaming={true} />,
    );

    view.rerender(
      <DeepSpaceMarkdownRenderer
        content={"Recent AI developments.\n\n### Major research\n\n- **Robotics:** New capability."}
        streaming={true}
      />,
    );

    expect(screen.getByRole("heading", { name: "Major research" })).toBeInTheDocument();
    expect(screen.getByRole("list")).toBeInTheDocument();
    expect(screen.getByText("Robotics:")).toBeInTheDocument();
  });

  it("repairs a heading boundary as soon as its trailing whitespace arrives", () => {
    const view = render(<DeepSpaceMarkdownRenderer content="Summary.###" streaming={true} />);

    view.rerender(
      <DeepSpaceMarkdownRenderer content="Summary.### Live heading" streaming={true} />,
    );

    expect(screen.getByText("Summary.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Live heading" })).toBeInTheDocument();
  });

  it("keeps internal-thinking sections in one ordered list across detail bullets", () => {
    const { container } = render(
      <DeepSpaceMarkdownRenderer
        compact
        streaming
        content={
          "1. Analyze User Input:\n• First detail\n• Second detail\n1. Identify My Capabilities:\n• Third detail\n1. Formulate Response:\n• Final detail"
        }
      />,
    );

    expect(container.querySelectorAll("ol")).toHaveLength(1);
    expect(container.querySelector("ol")?.children).toHaveLength(3);
    expect(container.querySelectorAll("ol > li > ul")).toHaveLength(3);
  });

  it("treats currency and narrow non-breaking spaces as text, not inline LaTeX", () => {
    render(
      <DeepSpaceMarkdownRenderer
        content={"Voice sessions cost $0.05 / min. Premium input costs $5\u202f/\u202fM tokens."}
      />,
    );

    expect(screen.getByText(/Voice sessions cost \$0\.05/)).toBeInTheDocument();
    expect(screen.getByText(/Premium input costs \$5/)).toBeInTheDocument();
  });

  it("promotes chart fences into an editable visual chart", () => {
    render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`chart
{"title":"Quarterly revenue","chart_type":"line","equation":"y = mx + b","series":[{"label":"Q1","value":12},{"label":"Q2","value":19},{"label":"Q3","value":26}]}
\`\`\``}
      />,
    );

    expect(screen.getByText("Quarterly revenue")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit data" })).toBeInTheDocument();
    expect(screen.getByText("Equation")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download chart data" })).toBeInTheDocument();
  });

  it.each(["json", ""])("renders chart JSON from a %s fence", (language) => {
    const fence = String.fromCharCode(96).repeat(3);
    const payload = {
      title: "y = 2x + 1",
      chart_type: "line",
      equation: "y = 2x + 1",
      x_label: "x",
      y_label: "y",
      series: Array.from({ length: 21 }, (_, x) => ({ label: String(x), value: 2 * x + 1 })),
    };
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={`${fence}${language}\n${JSON.stringify(payload, null, 2)}\n${fence}`}
      />,
    );

    expect(screen.getByRole("heading", { name: "y = 2x + 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit data" })).toBeInTheDocument();
    expect(screen.getByText("Equation")).toBeInTheDocument();
    expect(screen.queryByText(/\"chart_type\": \"line\"/)).not.toBeInTheDocument();
    expect(view.container.querySelector('[data-axis-label="x"]')).toHaveTextContent("x");
    expect(view.container.querySelector('[data-axis-label="y"]')).toHaveTextContent("y");
  });

  it("keeps the chart payload view at a stable height with internal scrolling", () => {
    const payload = {
      title: "Stable payload chart",
      chart_type: "line",
      series: [
        { label: "A", value: 1 },
        { label: "B", value: 2 },
      ],
    };
    const fence = String.fromCharCode(96).repeat(3);
    const view = render(
      <DeepSpaceMarkdownRenderer content={`${fence}chart\n${JSON.stringify(payload)}\n${fence}`} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Payload" }));

    const payloadCard = screen.getByText("Raw payload").parentElement?.parentElement;
    expect(payloadCard).toHaveClass("min-h-[28rem]", "sm:min-h-[32rem]");
    expect(view.container.querySelector("pre")).toHaveClass(
      "max-h-[24rem]",
      "sm:max-h-[28rem]",
      "overflow-auto",
    );
  });

  it("shows rejected chart Library saves beside the chart controls", async () => {
    const onSaveVisualArtifact = vi.fn().mockRejectedValue(new Error("Library is unavailable."));
    const fence = String.fromCharCode(96).repeat(3);
    render(
      <DeepSpaceMarkdownRenderer
        onSaveVisualArtifact={onSaveVisualArtifact}
        content={`${fence}chart\n${JSON.stringify({
          id: "chart-library-error",
          title: "Revenue",
          chart_type: "line",
          series: [
            { label: "Q1", value: 10 },
            { label: "Q2", value: 12 },
          ],
        })}\n${fence}`}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Save chart artifact" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Library is unavailable.");
    expect(screen.queryByText("Saved to Library.")).not.toBeInTheDocument();
  });

  it("keeps recalculated chart values in sync through save and visual re-render", async () => {
    const savedBlocks: StructuredBlock[] = [];
    const onVisualBlockChange = vi.fn((_messageId: string, block: StructuredBlock) => {
      savedBlocks.push(block);
      return true;
    });
    const onSaveVisualArtifact = vi.fn().mockResolvedValue(undefined);
    const fence = String.fromCharCode(96).repeat(3);
    const initial = {
      id: "equation-chart-1",
      type: "chart",
      title: "Equation trend",
      chart_type: "line",
      equation: "y = 2*x + 1",
      x_label: "x",
      y_label: "y",
      series: Array.from({ length: 21 }, (_, x) => ({ label: String(x), value: 2 * x + 1 })),
    };
    const renderSavedBlock = (block: object) =>
      `${fence}chart\n${JSON.stringify(block, null, 2)}\n${fence}`;
    const view = render(
      <DeepSpaceMarkdownRenderer
        messageId="assistant-chart"
        onVisualBlockChange={onVisualBlockChange}
        onSaveVisualArtifact={onSaveVisualArtifact}
        content={renderSavedBlock(initial)}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Payload" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit data" }));
    fireEvent.change(screen.getByLabelText("Live equation (x → y)"), {
      target: { value: "y = 5*x + 1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Recalculate" }));
    fireEvent.change(screen.getByLabelText("Chart point 11 value"), {
      target: { value: "83" },
    });

    expect(screen.getByRole("img", { name: "Equation trend" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));

    await waitFor(() => expect(savedBlocks).toHaveLength(1));
    const savedBlock = savedBlocks[0]!;
    expect(savedBlock.type).toBe("chart");
    const savedChart = savedBlock as Extract<StructuredBlock, { type: "chart" }>;
    const savedPayload = JSON.parse(String(savedChart.raw_payload)) as {
      equation: string;
      series: Array<{ label: string; value: number }>;
    };
    expect(savedChart).toMatchObject({ equation: "y = 5*x + 1", revision: 1 });
    expect(savedChart.source_markdown).toBe(savedChart.raw_payload);
    expect(savedPayload.equation).toBe("y = 5*x + 1");
    expect(savedPayload.series[10]).toEqual({ label: "10", value: 83 });
    expect(savedPayload.series[20]).toEqual({ label: "20", value: 101 });

    view.rerender(
      <DeepSpaceMarkdownRenderer
        messageId="assistant-chart"
        onVisualBlockChange={onVisualBlockChange}
        onSaveVisualArtifact={onSaveVisualArtifact}
        content={renderSavedBlock(savedChart)}
      />,
    );
    expect(screen.getByRole("img", { name: "Equation trend" })).toBeInTheDocument();
    expect(view.container.querySelector("pre")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Save chart artifact" }));
    await waitFor(() => expect(onSaveVisualArtifact).toHaveBeenCalledTimes(1));
    expect(onSaveVisualArtifact).toHaveBeenCalledWith(
      expect.objectContaining({
        equation: "y = 5*x + 1",
        series: expect.arrayContaining([expect.objectContaining({ label: "10", value: 83 })]),
      }),
    );
  });

  it("persists added chart data into the message and renders it again", async () => {
    const savedBlocks: StructuredBlock[] = [];
    const onVisualBlockChange = vi.fn((_messageId: string, block: StructuredBlock) => {
      savedBlocks.push(block);
      return true;
    });
    const fence = String.fromCharCode(96).repeat(3);
    const renderSavedBlock = (block: object) =>
      `${fence}chart\n${JSON.stringify(block, null, 2)}\n${fence}`;
    const view = render(
      <DeepSpaceMarkdownRenderer
        messageId="assistant-added-chart"
        onVisualBlockChange={onVisualBlockChange}
        content={renderSavedBlock({
          id: "added-chart",
          title: "Added point test",
          chart_type: "line",
          series: [
            { label: "A", value: 1 },
            { label: "B", value: 2 },
          ],
        })}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit data" }));
    fireEvent.click(screen.getByRole("button", { name: "Add point" }));
    const labelInput = screen.getByLabelText("Chart point 3 label");
    labelInput.focus();
    fireEvent.change(labelInput, { target: { value: "Cz" } });
    expect(document.activeElement).toBe(labelInput);
    fireEvent.change(screen.getByLabelText("Chart point 3 value"), {
      target: { value: "405" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Done" }));

    await waitFor(() => expect(savedBlocks).toHaveLength(1));
    const savedChart = savedBlocks[0] as Extract<StructuredBlock, { type: "chart" }>;
    const savedPayload = JSON.parse(String(savedChart.raw_payload)) as {
      series: Array<{ label: string; value: number }>;
    };
    expect(savedPayload.series).toEqual([
      { label: "A", value: 1 },
      { label: "B", value: 2 },
      { label: "Cz", value: 405 },
    ]);

    view.rerender(
      <DeepSpaceMarkdownRenderer
        messageId="assistant-added-chart"
        onVisualBlockChange={onVisualBlockChange}
        content={renderSavedBlock(savedChart)}
      />,
    );
    expect(screen.getAllByText("Cz")).toHaveLength(2);
    expect(view.container).toHaveTextContent("405");
    expect(screen.queryByLabelText("Chart point 3 label")).not.toBeInTheDocument();
  });

  it("keeps chart edits open when saving the revision fails", async () => {
    const onVisualBlockChange = vi.fn().mockResolvedValue(false);
    render(
      <DeepSpaceMarkdownRenderer
        messageId="assistant-chart-failure"
        onVisualBlockChange={onVisualBlockChange}
        content={`\`\`\`chart
{"title":"Retry chart","chart_type":"line","series":[{"label":"A","value":1},{"label":"B","value":2}]}
\`\`\``}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit data" }));
    fireEvent.change(screen.getByLabelText("Chart point 1 value"), {
      target: { value: "9" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Done" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Chart changes could not be saved. Try again.",
    );
    expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
  });

  it("returns to the chart when the equation is cleared", () => {
    render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`chart
{"title":"Equation trend","chart_type":"line","equation":"y = 2*x + 1","series":[{"label":"0","value":1},{"label":"1","value":3}]}
\`\`\``}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Payload" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit data" }));
    fireEvent.change(screen.getByLabelText("Live equation (x → y)"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Recalculate" }));

    expect(screen.getByRole("img", { name: "Equation trend" })).toBeInTheDocument();
    expect(screen.queryByText("Raw payload")).not.toBeInTheDocument();
  });

  it("renders card fences as actionable information cards", () => {
    render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`card
{"title":"Decision brief","tone":"success","content":"**Ship** the verified workflow.","metrics":[{"label":"Confidence","value":"92%"}],"actions":[{"label":"Open evidence","href":"https://example.com"}]}
\`\`\``}
      />,
    );

    expect(screen.getByText("Decision brief")).toBeInTheDocument();
    expect(screen.getByText("Ship")).toBeInTheDocument();
    expect(screen.getByText("92%")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open evidence/ })).toHaveAttribute(
      "href",
      "https://example.com/",
    );
  });

  it("renders screenshot-style KPI cards with model tone aliases", () => {
    const fence = String.fromCharCode(96).repeat(3);
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={`${fence}card
{"title":"Revenue","subtitle":"Illustrative figure","tone":"positive","metrics":[{"label":"Revenue","value":"$4.0M"},{"label":"Growth","value":"+8.2% MoM"}],"content":"**Trend: up 8.2% — improving.**\\nRevenue reached **$4.0M** for the period."}
${fence}

${fence}card
{"title":"Quota Attainment","subtitle":"Illustrative figure","tone":"caution","metrics":[{"label":"Quota attainment","value":"96%"},{"label":"Change","value":"-1 pt"}],"content":"Slightly below target."}
${fence}`}
      />,
    );

    expect(screen.getByRole("heading", { name: "Revenue" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Quota Attainment" })).toBeInTheDocument();
    expect(screen.getAllByText("$4.0M")).toHaveLength(2);
    expect(screen.getByText("+8.2% MoM")).toBeInTheDocument();
    expect(screen.getByText("Trend: up 8.2% — improving.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Revenue" }).closest("article")).toHaveClass(
      "border-glass-border",
      "bg-surface-0",
      "dark:bg-surface-1",
    );
    expect(
      screen.getByRole("heading", { name: "Quota Attainment" }).closest("article"),
    ).toHaveClass("border-glass-border", "bg-surface-0", "dark:bg-surface-1");
    expect(screen.queryByText(/"title":"Revenue"/)).not.toBeInTheDocument();
    expect(view.container.querySelector("pre")).toBeNull();
  });

  it("uses high-contrast card accents and label-based detail icons without sky-blue styling", () => {
    const fence = String.fromCharCode(96).repeat(3);
    const { container } = render(
      <DeepSpaceMarkdownRenderer
        content={`${fence}card
{"title":"Visitor details","tone":"info","content":"Visitor information.","details":[{"label":"Address","value":"Berlin"},{"label":"Hours","value":"8:00–20:00"},{"label":"Email","value":"hello@example.com"}]}
${fence}`}
      />,
    );

    const card = container.querySelector('[data-card-layout="standard"]');
    expect(card).toHaveClass("border-glass-border", "bg-surface-0", "dark:bg-surface-1");
    expect(card?.className).not.toMatch(/violet|emerald|amber|rose|orange|slate|cyan|sky/);
    const detailBadges = container.querySelectorAll<HTMLElement>("[data-card-detail-icon]");
    expect(detailBadges).toHaveLength(3);
    expect(Array.from(detailBadges).every((badge) => badge.querySelector("svg"))).toBe(true);
    expect(detailBadges[0]).toHaveClass("border-glass-border", "bg-surface-1", "text-foreground");
    expect(detailBadges[1]).toHaveClass("dark:bg-surface-2", "rounded-xl");
    expect(detailBadges[2]).toHaveClass("border-glass-border", "dark:bg-surface-2");
    expect(
      Array.from(detailBadges).every(
        (badge) => !/violet|emerald|amber|rose|orange|slate|cyan|sky/.test(badge.className),
      ),
    ).toBe(true);
  });

  it("renders evaluation and referral card fences as their specialized layouts", async () => {
    const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    try {
      const fence = String.fromCharCode(96).repeat(3);
      render(
        <DeepSpaceMarkdownRenderer
          content={`${fence}card
{"title":"LarpRouter API evaluation","subtitle":"Tests from August 17 to September 21, 2026","layout":"evaluation","score":{"value":51,"max":100,"tone":"error"},"metrics":[{"label":"Valid scored tests","value":15},{"label":"Claude signature checks passed","value":"0/10"}],"content":"Source: Veridrop's publicly reported testing results.","sources":[{"title":"Veridrop","url":"https://example.com/veridrop"}]}
${fence}

${fence}card
{"title":"LarpRouter referral","layout":"referral","code":"81D9-627A-11","primary_metric":{"label":"Gift tokens advertised","value":"10,000,000"},"details":[{"label":"Free cash","value":"No"},{"label":"Credit card required initially","value":"No, according to site"},{"label":"Inviter's commission","value":"5% first top-up, 2% later"},{"label":"Gift-token restrictions","value":"Three specified models"}],"content":"These terms are published by LarpRouter, not independently verified benefits.","sources":[{"title":"LarpRouter","url":"https://example.com/referral"}]}
${fence}`}
        />,
      );

      expect(
        screen.getByRole("progressbar", { name: "LarpRouter API evaluation score" }),
      ).toHaveAttribute("aria-valuenow", "51");
      expect(screen.getByText("10,000,000")).toBeInTheDocument();
      expect(screen.getAllByTestId("referral-card-detail")).toHaveLength(4);
      expect(screen.getByText(/not independently verified benefits/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Copy referral code" }));
      await waitFor(() => expect(writeText).toHaveBeenCalledWith("81D9-627A-11"));
    } finally {
      if (originalClipboard) {
        Object.defineProperty(navigator, "clipboard", originalClipboard);
      } else {
        Reflect.deleteProperty(navigator, "clipboard");
      }
    }
  });

  it("promotes generic JSON visual payloads and persisted rich-content fences", () => {
    const fence = String.fromCharCode(96).repeat(3);
    render(
      <DeepSpaceMarkdownRenderer
        content={`${fence}json
{"title":"KPI card","content":"Verified","metrics":[{"label":"Confidence","value":"94%"}]}
${fence}

<pre data-rich-content-kind="chart" data-rich-content-source="{&quot;title&quot;:&quot;Saved chart&quot;,&quot;chart_type&quot;:&quot;line&quot;,&quot;series&quot;:[{&quot;label&quot;:&quot;A&quot;,&quot;value&quot;:1},{&quot;label&quot;:&quot;B&quot;,&quot;value&quot;:2}]}"><code>${fence}chart
{"title":"Saved chart","chart_type":"line","series":[{"label":"A","value":1},{"label":"B","value":2}]}
${fence}</code></pre>`}
      />,
    );

    expect(screen.getByText("KPI card")).toBeInTheDocument();
    expect(screen.getByText("Saved chart")).toBeInTheDocument();
  });

  it("renders an editable graph canvas and its interaction toolbar", () => {
    render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`graph
{"title":"Release flow","layout":"horizontal","nodes":[{"id":"a","label":"Build","x":160,"y":180},{"id":"b","label":"Ship","x":520,"y":180}],"edges":[{"source":"a","target":"b","label":"ready"}]}
\`\`\``}
      />,
    );

    expect(screen.getByRole("img", { name: "Release flow" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit canvas" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download diagram JSON" })).toBeInTheDocument();
  });

  it("renders a downloadable image sequence from a gallery fence", () => {
    render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`gallery
{"title":"Research slides","items":[{"src":"https://example.com/one.png","alt":"One","caption":"First"},{"src":"https://example.com/two.png","alt":"Two"}]}
\`\`\``}
      />,
    );

    expect(screen.getByRole("img", { name: "One" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next image" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download image" })).toBeInTheDocument();
  });

  it("edits gallery fields and sends the revisioned block to chat persistence", async () => {
    const onVisualBlockChange = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceMarkdownRenderer
        messageId="assistant-gallery"
        onVisualBlockChange={onVisualBlockChange}
        content={`\`\`\`gallery
{"title":"Research slides","items":[{"src":"https://example.com/one.png","alt":"One","caption":"First"}]}
\`\`\``}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit gallery" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Gallery title" }), {
      target: { value: "Updated research slides" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Gallery image 1 caption" }), {
      target: { value: "Updated caption" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save gallery" }));

    await waitFor(() => expect(onVisualBlockChange).toHaveBeenCalledTimes(1));
    expect(onVisualBlockChange).toHaveBeenCalledWith(
      "assistant-gallery",
      expect.objectContaining({
        type: "gallery",
        title: "Updated research slides",
        revision: 1,
        items: [expect.objectContaining({ caption: "Updated caption" })],
      }),
    );
  });

  it("renders GitHub-style callout blockquotes for everyday highlights", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={"> [!TIP]\n> Use batch mode for faster throughput.\n\n> Plain quote"}
      />,
      { wrapper: ThemeProvider },
    );

    const callout = view.container.querySelector('[data-callout-kind="TIP"]');
    expect(callout).toBeTruthy();
    expect(callout).toHaveTextContent("Tip");
    expect(callout).toHaveTextContent("Use batch mode for faster throughput.");
    expect(
      view.container.querySelector("blockquote.deepspace-markdown-blockquote"),
    ).toHaveTextContent("Plain quote");
  });

  it("renders sandboxed interactive widget fences with preview/code toggle", () => {
    const streamingView = render(
      <DeepSpaceMarkdownRenderer content={"```widget\n<div>Hello</div>\n```"} streaming />,
      { wrapper: ThemeProvider },
    );
    expect(streamingView.getByText("Building interactive widget…")).toBeInTheDocument();

    const completedView = render(
      <DeepSpaceMarkdownRenderer content={"```widget\n<button>Click</button>\n```"} />,
      { wrapper: ThemeProvider },
    );
    const widget = completedView.getByTestId("deepspace-widget-block");
    expect(widget).toBeInTheDocument();
    const iframe = completedView.container.querySelector(
      'iframe[title="DeepSpace Interactive Widget"]',
    );
    expect(iframe).toBeTruthy();
    expect(iframe?.getAttribute("sandbox")).toBe("allow-scripts");

    fireEvent.click(completedView.getByRole("button", { name: "Code" }));
    expect(widget).toHaveTextContent("<button>Click</button>");

    expect(
      completedView.getByRole("button", { name: "Download widget (.html)" }),
    ).toBeInTheDocument();
    expect(
      completedView.getByRole("button", { name: "Save widget to Aevora Workspace" }),
    ).toBeInTheDocument();
    fireEvent.click(completedView.getByRole("button", { name: "Expand widget fullscreen" }));
    expect(
      completedView.getByRole("dialog", { name: "Expanded Interactive Widget" }),
    ).toBeInTheDocument();
  });

  it("previews interactive HTML fences in the dedicated HTML editor and preview card", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={`\`\`\`html
<!doctype html><html><body><label>GPU hours <input id="hours" type="range"></label><output id="total"></output><script>document.querySelector('#hours').addEventListener('input', () => {});</script></body></html>
\`\`\``}
      />,
      { wrapper: ThemeProvider },
    );

    expect(view.getByTestId("deepspace-html-preview")).toBeInTheDocument();
    expect((view.getByLabelText("HTML source editor") as HTMLTextAreaElement).value).toContain(
      "document.querySelector('#hours')",
    );
    expect(view.getByTitle("DeepSpace HTML preview")).toHaveAttribute("sandbox", "allow-scripts");
  });

  it("renders safe raw details markup as a collapsible section", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={`<details><summary>Advanced header details</summary>\n\nExtra header guidance.\n\n</details>`}
      />,
      { wrapper: ThemeProvider },
    );

    expect(view.container.querySelector('details[data-callout-kind="DETAILS"]')).toHaveTextContent(
      "Advanced header details",
    );
    expect(view.container.querySelector('details[data-callout-kind="DETAILS"]')).toHaveTextContent(
      "Extra header guidance.",
    );
    expect(view.container).not.toHaveTextContent("<details>");
  });

  it("renders collapsible details accordions, status pills, and kbd keycaps", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={
          "> [!DETAILS] Deep-dive explanation\n> Hidden until expanded.\n\nStatus `pill:done:Ready` · Shortcut `kbd:Ctrl+K`"
        }
      />,
      { wrapper: ThemeProvider },
    );

    const details = view.container.querySelector('details[data-callout-kind="DETAILS"]');
    expect(details).toBeTruthy();
    expect(details).toHaveTextContent("Deep-dive explanation");
    expect(details).toHaveTextContent("Hidden until expanded.");
    expect(view.container.querySelector('[data-status-pill="done"]')).toHaveTextContent("Ready");
    expect(view.container.querySelector("kbd")).toHaveTextContent("Ctrl+K");
  });

  it("renders standalone svg fences and plain-paragraph callouts without leading >", () => {
    const view = render(
      <DeepSpaceMarkdownRenderer
        content={
          '[!TIP] **Focus** on visual clarity.\n\n[!DETAILS] Extra metrics\n\n```svg\n<svg width="100" height="40"><rect width="100" height="40"/></svg>\n```'
        }
      />,
      { wrapper: ThemeProvider },
    );

    expect(view.container.querySelector('[data-callout-kind="TIP"]')).toHaveTextContent("Focus");
    expect(view.container.querySelector('details[data-callout-kind="DETAILS"]')).toHaveTextContent(
      "Extra metrics",
    );
    expect(view.getByTestId("deepspace-widget-block")).toBeInTheDocument();
  });
});
