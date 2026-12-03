import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import mermaid from "mermaid";

import StructuredBlockRenderer from "@/app/dashboard/query/_components/StructuredBlockRenderer";
import CodeBlock from "@/app/dashboard/query/_components/CodeBlock";
import DiagramBlock from "@/app/dashboard/query/_components/DiagramBlock";
import MarkdownRenderer from "@/app/dashboard/query/_components/MarkdownRenderer";
import {
  inferVisualFenceKind,
  normalizePersistedRichContent,
  repairMismatchedVisualFences,
  unwrapPersistedVisualFence,
} from "@/app/dashboard/query/_lib/visual-fences";

vi.mock("mermaid", () => ({
  default: {
    initialize: vi.fn(),
    parse: vi.fn(async () => true),
    render: vi.fn(async (_id: string, source: string) => ({
      svg: `<svg><text>${source}</text></svg>`,
    })),
  },
}));

describe("diagram block rendering", () => {
  it("renders place details and source aliases from a mismatched fence while streaming", () => {
    const payload = JSON.stringify({
      title: "Berlin Welcome Center",
      content: "Visitor information at the airport.",
      layout: "place",
      details: ["**Hours:** 08:00–20:00"],
      sources: [{ label: "Official visitor page", href: "https://example.com/visit" }],
    });
    const shortFence = String.fromCharCode(96).repeat(3);
    const longFence = `${shortFence}${String.fromCharCode(96)}`;

    render(
      <MarkdownRenderer
        content={`${longFence}json\n${payload}\n${shortFence}\n\nDetails follow.`}
        streaming
      />,
    );

    expect(screen.getByRole("heading", { name: "Berlin Welcome Center" })).toBeInTheDocument();
    expect(screen.getByText("08:00–20:00")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Official visitor page" })).toHaveAttribute(
      "href",
      "https://example.com/visit",
    );
    expect(screen.getByText("Details follow.")).toBeInTheDocument();
  });

  it("leaves unrelated JSON inside a mismatched code fence as code", () => {
    const shortFence = String.fromCharCode(96).repeat(3);
    const longFence = `${shortFence}${String.fromCharCode(96)}`;
    const content = `${longFence}json\n{"ok":true}\n${shortFence}\n\nKeep this as code.`;

    expect(repairMismatchedVisualFences(content)).toBe(content);
  });

  it("recovers a valid infographic and following prose from a mismatched JSON fence", () => {
    const source = JSON.stringify(
      {
        title: "Cloud Provider Comparison",
        layout: "comparison",
        items: [
          { title: "AWS", description: "Broad service catalog." },
          { title: "Azure", description: "Strong Microsoft integration." },
          { title: "Google Cloud", description: "Transparent pricing." },
        ],
      },
      null,
      2,
    );
    const shortFence = String.fromCharCode(96).repeat(3);
    const longFence = `${shortFence}${String.fromCharCode(96)}`;

    render(
      <MarkdownRenderer
        content={`${longFence}json\n${source}\n${shortFence}\n\nComparison notes follow.`}
      />,
    );

    expect(screen.getByRole("heading", { name: "Cloud Provider Comparison" })).toBeInTheDocument();
    expect(screen.getByText("Broad service catalog.")).toBeInTheDocument();
    const providerCards = screen.getAllByRole("article");
    expect(providerCards).toHaveLength(3);
    expect(providerCards[2]).toHaveClass("sm:col-span-2");
    expect(screen.getByText("Comparison notes follow.")).toBeInTheDocument();
    expect(screen.queryByText(/"layout": "comparison"/)).not.toBeInTheDocument();
  });

  it("recognizes and round-trips an infographic visual fence", () => {
    const source = JSON.stringify({
      title: "Launch steps",
      layout: "steps",
      items: [{ title: "Research" }, { title: "Ship" }],
    });

    expect(inferVisualFenceKind("json", source)).toBe("infographic");
    expect(unwrapPersistedVisualFence(`\`\`\`infographic\n${source}\n\`\`\``)).toEqual({
      kind: "infographic",
      source,
    });
  });

  it.each(["LR", "RL", "TD", "DT"] as const)(
    "renders process infographics in the requested %s direction",
    (direction) => {
      const source = JSON.stringify({
        title: "Prepare a local model",
        layout: "steps",
        direction,
        items: [
          { title: "Check hardware", description: "Confirm memory and storage." },
          { title: "Choose a model", description: "Match the model to the machine." },
        ],
      });
      const { container } = render(
        <MarkdownRenderer content={`\`\`\`infographic\n${source}\n\`\`\``} />,
      );
      const list = container.querySelector("ol[data-flow-direction]");

      expect(list).toHaveAttribute("data-flow-direction", direction);
      expect(list).toHaveAttribute("dir", direction === "RL" ? "rtl" : "ltr");
      expect(
        Array.from(list?.querySelectorAll("li h4") ?? []).map((heading) => heading.textContent),
      ).toEqual(["Check hardware", "Choose a model"]);
      if (direction === "TD") expect(list).toHaveClass("flex", "flex-col");
      else if (direction === "DT") expect(list).toHaveClass("flex", "flex-col-reverse");
      else expect(list).toHaveClass("sm:grid-cols-2", "xl:grid-cols-4");
    },
  );

  it("does not draw a horizontal connector across a wrapped row", () => {
    const source = JSON.stringify({
      title: "Five steps",
      layout: "steps",
      direction: "LR",
      items: Array.from({ length: 5 }, (_, index) => ({ title: `Step ${index + 1}` })),
    });
    const { container } = render(
      <MarkdownRenderer content={`\`\`\`infographic\n${source}\n\`\`\``} />,
    );
    const fourthStep = container.querySelectorAll("ol[data-flow-direction] > li")[3];

    expect(fourthStep?.querySelector('[data-flow-connector="row"]')).toHaveClass(
      "sm:hidden",
      "xl:hidden",
    );
  });

  it("renders a closed infographic while the Query answer continues streaming", () => {
    const source = JSON.stringify({
      title: "Query launch",
      layout: "steps",
      items: [{ title: "Plan" }, { title: "Ship" }],
    });
    const partial = `\`\`\`infographic\n${source}`;
    const { rerender } = render(<MarkdownRenderer content={partial} streaming />);

    expect(screen.queryByRole("heading", { name: "Query launch" })).not.toBeInTheDocument();
    rerender(<MarkdownRenderer content={`${partial}\n\`\`\`\n\nSummary follows.`} streaming />);

    expect(screen.getByRole("heading", { name: "Query launch" })).toBeInTheDocument();
    expect(screen.getByText("Summary follows.")).toBeInTheDocument();
  });

  it("normalizes unambiguous and persisted Gantt aliases without reclassifying JSON", () => {
    const source = "gantt\n  title Launch";

    expect(inferVisualFenceKind("gantt", source)).toBe("mermaid");
    expect(inferVisualFenceKind("plaintext", source)).toBe("mermaid");
    expect(inferVisualFenceKind("json", source)).toBeNull();
    expect(unwrapPersistedVisualFence(`\`\`\`gantt\n${source}\n\`\`\``)).toEqual({
      kind: "mermaid",
      source,
    });
    expect(
      normalizePersistedRichContent(
        `<pre data-rich-content-kind="gantt" data-rich-content-source="${source}"><code>source</code></pre>`,
      ),
    ).toBe(`\`\`\`mermaid\n${source}\n\`\`\``);
  });

  it("renders a gantt-labeled Markdown fence as a Mermaid diagram", async () => {
    const source = [
      "gantt",
      "  title Four-Week Launch (illustrative dates)",
      "  dateFormat YY-MM-D",
      "  axisFormat %b %d",
      "  section Discovery",
      "  Research :done, res, 2026-01-05, 5d",
      "  section Delivery",
      "  Build :active, build, 2026-01-12, 10d",
      "  Review :crit, review, after build, 3d",
      "  Release :rel, after review, 2d",
      "  Launch :milestone, ml, after rel, 0d",
    ].join("\n");
    const renderMock = vi.mocked(mermaid.render);
    renderMock.mockClear();

    const { container } = render(<MarkdownRenderer content={`\`\`\`gantt\n${source}\n\`\`\``} />);

    await waitFor(() => expect(renderMock).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Hide View" })).toBeInTheDocument();
    expect(container.querySelector('[data-testid="diagram-stage"] svg')).toBeTruthy();
    expect(renderMock.mock.calls[0]?.[1]).toContain("gantt\n");
  });

  it("renders a direct gantt CodeBlock through the Mermaid preview path", async () => {
    const renderMock = vi.mocked(mermaid.render);
    renderMock.mockClear();

    const { container } = render(
      <CodeBlock
        language="gantt"
        value={
          "gantt\n  title Launch\n  dateFormat YYYY-MM-DD\n  section Build\n  API :api, 2026-01-01, 3d"
        }
        incomplete={false}
        enableRichPreview={true}
        defaultPreviewOpen={true}
      />,
    );

    await waitFor(() => expect(renderMock).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Hide View" })).toBeInTheDocument();
    expect(container.querySelector('[data-testid="diagram-stage"] svg')).toBeTruthy();
  });

  it("renders structured tables as the supported tabular fallback", () => {
    render(
      <StructuredBlockRenderer
        blocks={[
          {
            id: "table-1",
            type: "table",
            title: "Comparison",
            headers: ["Name", "Score"],
            rows: [["Alpha", "92"]],
          },
        ]}
      />,
    );

    expect(screen.getByText("Comparison")).toBeInTheDocument();
    expect(screen.getByText("Alpha")).toBeInTheDocument();
  });

  it("edits gantt tasks through the structured editor and persists regenerated Mermaid", () => {
    const onChange = vi.fn();
    render(
      <DiagramBlock
        block={{
          id: "gantt-1",
          type: "diagram",
          diagram_type: "mermaid_gantt",
          source: "mermaid",
          syntax:
            "gantt\n  title Launch\n  dateFormat YYYY-MM-DD\n  section Build\n  API :api, 2026-01-01, 3d",
        }}
        onChange={onChange}
      />,
    );

    const editStructured = screen.getByRole("button", { name: /edit structured/i });
    expect(editStructured).toHaveClass("visual-block-action", "rounded-lg");
    fireEvent.click(editStructured);
    const taskInput = screen.getByDisplayValue("API");
    fireEvent.change(taskInput, { target: { value: "Public API" } });
    const saveStructured = screen.getByRole("button", { name: /save structured/i });
    expect(saveStructured).toHaveClass("visual-block-action", "visual-block-action--active");
    fireEvent.click(saveStructured);

    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({
        revision: 1,
        syntax: expect.stringContaining("Public API :api, 2026-01-01, 3d"),
      }),
    );
  });

  it("keeps structured diagram edits open when the revision save is rejected", async () => {
    const onChange = vi.fn().mockResolvedValue(false);
    render(
      <DiagramBlock
        block={{
          id: "gantt-conflict",
          type: "diagram",
          diagram_type: "mermaid_gantt",
          source: "mermaid",
          syntax:
            "gantt\n  title Launch\n  dateFormat YYYY-MM-DD\n  section Build\n  API :api, 2026-01-01, 3d",
        }}
        onChange={onChange}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /edit structured/i }));
    fireEvent.change(screen.getByDisplayValue("API"), { target: { value: "Public API" } });
    fireEvent.click(screen.getByRole("button", { name: /save structured/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This diagram changed in another session.",
    );
    expect(screen.getByRole("button", { name: /save structured/i })).toBeInTheDocument();
    expect(screen.getByDisplayValue("Public API")).toBeInTheDocument();
  });

  it("does not close a Mermaid editor when persistence is unavailable", async () => {
    render(
      <DiagramBlock
        block={{
          id: "gantt-no-persistence",
          type: "diagram",
          diagram_type: "mermaid_gantt",
          source: "mermaid",
          syntax:
            "gantt\n  title Launch\n  dateFormat YYYY-MM-DD\n  section Build\n  API :api, 2026-01-01, 3d",
        }}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /edit structured/i }));
    fireEvent.change(screen.getByDisplayValue("API"), { target: { value: "Public API" } });
    fireEvent.click(screen.getByRole("button", { name: /save structured/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Diagram changes could not be saved in this view.",
    );
    expect(screen.getByRole("button", { name: /save structured/i })).toBeInTheDocument();
    expect(screen.getByDisplayValue("Public API")).toBeInTheDocument();
  });

  it("renders inline mermaid code with an on-demand view action", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA --> B"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    expect(screen.getByTestId("highlighted-code-block")).toHaveTextContent(/flowchart LR/i);
    expect(screen.getByTitle(/view diagram/i)).toBeInTheDocument();
    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("gives Mermaid export options a visible hover and keyboard-focus state", async () => {
    render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA --> B"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );
    await act(async () => {
      await Promise.resolve();
    });

    fireEvent.click(screen.getByRole("button", { name: "Export Mermaid diagram" }));

    for (const label of ["Mermaid (.mmd)", "SVG", "PNG", "PDF"]) {
      expect(screen.getByRole("button", { name: label })).toHaveClass(
        "enabled:hover:bg-primary/10",
        "enabled:hover:text-primary",
        "focus-visible:ring-2",
        "transition-colors",
      );
    }
  });

  it("does not call Mermaid render when parse reports invalid syntax", async () => {
    const parseMock = vi.mocked(mermaid.parse);
    const renderMock = vi.mocked(mermaid.render);
    parseMock.mockImplementationOnce(async () => false as never);
    renderMock.mockClear();

    render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA --> B"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    expect(await screen.findByText("Invalid Mermaid syntax.")).toBeInTheDocument();
    expect(renderMock).not.toHaveBeenCalled();
  });

  it("centers the initial mermaid view using visible diagram bounds instead of the raw svg canvas", async () => {
    const renderMock = vi.mocked(mermaid.render);
    renderMock.mockResolvedValueOnce({
      svg: `<svg viewBox="0 0 1200 800"><g transform="translate(780, 120)"><rect x="0" y="0" width="220" height="160" /></g></svg>`,
      diagramType: "flowchart-v2",
    });

    const clientWidthSpy = vi
      .spyOn(HTMLElement.prototype, "clientWidth", "get")
      .mockReturnValue(900);
    const clientHeightSpy = vi
      .spyOn(HTMLElement.prototype, "clientHeight", "get")
      .mockReturnValue(520);
    const rafSpy = vi
      .spyOn(window, "requestAnimationFrame")
      .mockImplementation((callback: FrameRequestCallback) =>
        window.setTimeout(() => callback(0), 0),
      );
    const cafSpy = vi
      .spyOn(window, "cancelAnimationFrame")
      .mockImplementation((handle: number) => window.clearTimeout(handle));
    const originalGetBBox = (
      SVGElement.prototype as SVGElement & {
        getBBox?: () => DOMRect;
      }
    ).getBBox;
    let visibleRectCalls = 0;

    Object.defineProperty(SVGElement.prototype, "getBBox", {
      configurable: true,
      value: function getBBox(this: SVGElement) {
        if (this.tagName.toLowerCase() === "rect") {
          visibleRectCalls += 1;
          if (visibleRectCalls < 3) {
            throw new Error("bbox not ready");
          }
          return {
            x: 780,
            y: 120,
            width: 220,
            height: 160,
          } as DOMRect;
        }

        return {
          x: 0,
          y: 0,
          width: 1200,
          height: 800,
        } as DOMRect;
      },
    });
    Object.defineProperty(SVGElement.prototype, "getCTM", {
      configurable: true,
      value: function getCTM(this: SVGElement) {
        if (this.tagName.toLowerCase() === "rect") {
          return {
            a: 1,
            b: 0,
            c: 0,
            d: 1,
            e: 780,
            f: 120,
          };
        }
        return {
          a: 1,
          b: 0,
          c: 0,
          d: 1,
          e: 0,
          f: 0,
        };
      },
    });

    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA --> B"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    await waitFor(() => {
      const stage = container.querySelector(
        '[data-testid="diagram-stage"] > div > div',
      ) as HTMLElement | null;
      expect(stage).toBeTruthy();
      const translateMatch = stage?.style.transform.match(
        /translate\(([-\d.]+)px,\s*([-\d.]+)px\)/,
      );
      expect(translateMatch).toBeTruthy();
      expect(Number(translateMatch?.[1] ?? 0)).toBeGreaterThan(150);
    });

    if (originalGetBBox) {
      Object.defineProperty(SVGElement.prototype, "getBBox", {
        configurable: true,
        value: originalGetBBox,
      });
    } else {
      delete (SVGElement.prototype as SVGElement & { getBBox?: () => DOMRect }).getBBox;
    }
    delete (
      SVGElement.prototype as SVGElement & { getCTM?: () => DOMMatrix | DOMMatrixReadOnly | null }
    ).getCTM;
    clientWidthSpy.mockRestore();
    clientHeightSpy.mockRestore();
    rafSpy.mockRestore();
    cafSpy.mockRestore();
  });

  it("keeps fit centered after viewport normalization on right-shifted flowcharts", async () => {
    const renderMock = vi.mocked(mermaid.render);
    renderMock.mockResolvedValueOnce({
      svg: `<svg viewBox="0 0 1200 800"><g transform="translate(780, 120)"><rect x="0" y="0" width="220" height="160" /></g></svg>`,
      diagramType: "flowchart-v2",
    });

    const clientWidthSpy = vi
      .spyOn(HTMLElement.prototype, "clientWidth", "get")
      .mockReturnValue(900);
    const clientHeightSpy = vi
      .spyOn(HTMLElement.prototype, "clientHeight", "get")
      .mockReturnValue(520);
    const originalGetBBox = (
      SVGElement.prototype as SVGElement & {
        getBBox?: () => DOMRect;
      }
    ).getBBox;

    Object.defineProperty(SVGElement.prototype, "getBBox", {
      configurable: true,
      value: function getBBox(this: SVGElement) {
        if (this.tagName.toLowerCase() === "rect") {
          return {
            x: 780,
            y: 120,
            width: 220,
            height: 160,
          } as DOMRect;
        }

        return {
          x: 0,
          y: 0,
          width: 1200,
          height: 800,
        } as DOMRect;
      },
    });
    Object.defineProperty(SVGElement.prototype, "getCTM", {
      configurable: true,
      value: function getCTM(this: SVGElement) {
        if (this.tagName.toLowerCase() === "rect") {
          return {
            a: 1,
            b: 0,
            c: 0,
            d: 1,
            e: 780,
            f: 120,
          };
        }
        return {
          a: 1,
          b: 0,
          c: 0,
          d: 1,
          e: 0,
          f: 0,
        };
      },
    });

    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA --> B"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    fireEvent.click(screen.getByTitle(/fit diagram/i));

    await waitFor(() => {
      const stage = container.querySelector(
        '[data-testid="diagram-stage"] > div > div',
      ) as HTMLElement | null;
      expect(stage).toBeTruthy();
      const translateMatch = stage?.style.transform.match(
        /translate\(([-\d.]+)px,\s*([-\d.]+)px\)/,
      );
      expect(translateMatch).toBeTruthy();
      expect(Number(translateMatch?.[1] ?? 0)).toBeGreaterThan(150);
    });

    if (originalGetBBox) {
      Object.defineProperty(SVGElement.prototype, "getBBox", {
        configurable: true,
        value: originalGetBBox,
      });
    } else {
      delete (SVGElement.prototype as SVGElement & { getBBox?: () => DOMRect }).getBBox;
    }
    delete (
      SVGElement.prototype as SVGElement & { getCTM?: () => DOMMatrix | DOMMatrixReadOnly | null }
    ).getCTM;
    clientWidthSpy.mockRestore();
    clientHeightSpy.mockRestore();
  });

  it("repairs punctuation-heavy mermaid labels before rendering", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={
          "graph TD\nK --> L[Textbooks (Klenke, Rohatgi, etc.)]\nM --> N[Tables (Table 1, Table 11)]"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("repairs same-line graph starters with a stray leading pipe", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={"graph TD| A[Exponential Distribution] --> B[Gamma Distribution]"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await waitFor(() => {
      expect(renderMock).toHaveBeenCalled();
    });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain(
      "graph TD\nA[Exponential Distribution] --> B[Gamma Distribution]",
    );
  });

  it("repairs concatenated flowchart edges separated by double pipes", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={
          "graph TD\nA[Exponential Distribution] --> | Overlap with Gamma Distribution | B[Gamma Distribution] || A --> | Overlap with Poisson Distribution | C[Poisson Distribution]"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await waitFor(() => {
      expect(renderMock).toHaveBeenCalled();
    });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain(
      "A[Exponential Distribution] -->|Overlap with Gamma Distribution| B[Gamma Distribution]",
    );
    expect(renderCall?.[1]).toContain(
      "\nA -->|Overlap with Poisson Distribution| C[Poisson Distribution]",
    );
    expect(renderCall?.[1]).not.toContain("] || A --> |");
    expect(renderCall?.[1]).not.toContain("--> | Overlap");
  });

  it("repairs erDiagram relationship spacing before rendering", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={"erDiagram\nDocument | | -- o{ Chunk : contains"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("repairs same-line erDiagram starters and quoted cardinalities", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={
          'erDiagram| Document | | --o{ Chunk : contains\nCollection "1" -- "many" Document : groups'
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("repairs same-line erDiagram starters without whitespace", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={"erDiagramDOCUMENT ||--o{ CHUNK : contains"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("erDiagram\nDOCUMENT ||--o{ CHUNK : contains");
  });

  it("repairs collapsed erDiagram relations on one line", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={
          "erDiagram\nDocument }o--|| Collection : belongsTo |Collection ||--|{ Chunk : contains"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("repairs pipe-wrapped erDiagram pseudo-table relations", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={
          "erDiagram\n| Document |  | --o{ Collection : belongsTo |\n| Collection |  | -- | { User : managedBy |"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("repairs malformed classDiagram relation cardinalities", async () => {
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={
          'classDiagram\nDocument "1" -- "o" Collection "1"\nChunk "1" -- "o" Document "1"\nQuery "1" -- "o" Collection "1"'
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
  });

  it("repairs classDiagram generic attributes and many cardinality", async () => {
    const renderMock = vi.mocked(mermaid.render);
    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={
          'classDiagram\nclass Collection {\n  +list<Document>\n}\nCollection "1" -- "many" Document : contains'
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });
    expect(container.querySelector("svg")).toBeTruthy();
    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain('Collection "1" -- "*" Document : contains');
    expect(renderCall?.[1]).not.toContain("+list<Document>");
  });

  it("drops association-like generic field types in classDiagram attributes", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={"classDiagram\nclass Collection {\n  +list<Document> documents\n}"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).not.toContain("+list<Document> documents");
  });

  it("wraps detached class members into Mermaid class blocks", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={
          'classDiagram\nQuery\n+string id\n+string text\n+string collectionId\nCollection\n+string id\n+string name\nQuery "1" --> "*" Collection : relatesTo'
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("class Query {");
    expect(renderCall?.[1]).toContain("class Collection {");
    expect(renderCall?.[1]).toContain("+collectionId: string");
    expect(renderCall?.[1]).not.toContain("\nQuery\n+string id");
  });

  it("canonicalizes malformed class member declarations", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={
          "classDiagram\nclass Query {\n  +string id\n  -UUID queryId\n  #List<Document> documents\n}"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("+id: string");
    expect(renderCall?.[1]).toContain("-queryId: UUID");
    expect(renderCall?.[1]).toContain("#documents: List~Document~");
  });

  it("injects only minimal color styles for class diagrams", async () => {
    const renderMock = vi.mocked(mermaid.render);
    renderMock.mockResolvedValueOnce({
      diagramType: "classDiagram",
      svg: `
        <svg>
          <g class="classGroup">
            <text class="classTitle"><tspan>Document</tspan></text>
            <text class="classText"><tspan>+String id</tspan></text>
          </g>
        </svg>
      `,
    });

    const { container } = render(
      <CodeBlock
        language="mermaid"
        value={"classDiagram\nclass Document {\n  +String id\n}"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    await waitFor(() => {
      expect(container.querySelector('[data-testid="diagram-stage"] svg')).toBeTruthy();
    });

    const svgMarkup = container.querySelector('[data-testid="diagram-stage"] svg')?.outerHTML ?? "";
    expect(svgMarkup).toContain("<style>");
    expect(svgMarkup).toContain(".classTitle");
    expect(svgMarkup).toContain("fill: #102a43");
    expect(svgMarkup).not.toContain("dominant-baseline: hanging");
    expect(svgMarkup).not.toContain("font-size:");
    expect(svgMarkup).not.toContain("font-weight:");
  });

  it("keeps class diagrams on Mermaid default font metrics", async () => {
    const initializeMock = vi.mocked(mermaid.initialize);

    render(
      <CodeBlock
        language="mermaid"
        value={"classDiagram\nclass Document {\n  +String id\n}\nclass Chunk {\n  +String id\n}"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const initializeCall = initializeMock.mock.calls.at(-1)?.[0] as
      | Record<string, unknown>
      | undefined;
    expect(initializeCall?.fontFamily).toBeUndefined();
    const themeVariables = initializeCall?.themeVariables as Record<string, unknown> | undefined;
    expect(themeVariables?.fontSize).toBeUndefined();
  });

  it("preserves scalar generic field types in classDiagram attributes", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={"classDiagram\nclass Collection {\n  +list<string> tags\n}"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("+tags: list~string~");
  });

  it("simplifies punctuation-heavy mindmap labels before rendering", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={
          "mindmap\n  root(Unit 2: Random Variables)\n    Definition: Rule/function assigning outcomes\n    Kim, A. (2019). Exponential Distribution"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("root(Unit 2 Random Variables)");
    expect(renderCall?.[1]).toContain("Definition Rule/function assigning outcomes");
    expect(renderCall?.[1]).toContain("Kim A 2019 Exponential Distribution");
  });

  it("adds a single root to malformed mindmaps", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={"mindmap\nIntroduction\nBackground\nKey Ideas"}
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("root((Introduction))");
    expect(renderCall?.[1]).toContain("    Background");
    expect(renderCall?.[1]).toContain("    Key Ideas");
  });

  it("repairs malformed journey tasks into Mermaid journey taskData", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={
          "journey\ntitle User Document Interaction Journey\nsection Upload\nUser uploads a document: $start$\n-> Upload complete"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("User uploads a document: 5: User");
    expect(renderCall?.[1]).toContain("Upload complete: 5: System");
  });

  it("simplifies journey labels before rendering", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <CodeBlock
        language="mermaid"
        value={
          "journey\ntitle Document workflow: upload, query, export\nsection Review & export\n  Review evidence, compare answer: 5: User, Analyst"
        }
        incomplete={false}
        enableRichPreview={true}
      />,
    );

    fireEvent.click(screen.getByTitle(/view diagram/i));
    await screen.findByRole("button", { name: "Hide View" });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("title Document workflow upload query export");
    expect(renderCall?.[1]).toContain("section Review and export");
    expect(renderCall?.[1]).toContain("Review evidence compare answer: 5: User Analyst");
  });

  it("fits class diagrams to visible content instead of a padded svg canvas", async () => {
    const renderMock = vi.mocked(mermaid.render);
    renderMock.mockResolvedValueOnce({
      diagramType: "classDiagram",
      svg: `
        <svg viewBox="0 0 2400 1400" width="2400" height="1400">
          <g class="diagram-root">
            <rect class="classBox" x="100" y="120" width="320" height="180"></rect>
          </g>
        </svg>
      `,
    });

    const clientWidthDescriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "clientWidth",
    );
    const clientHeightDescriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "clientHeight",
    );
    const getBBoxDescriptor = Object.getOwnPropertyDescriptor(SVGElement.prototype, "getBBox");

    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get: () => 640,
    });
    Object.defineProperty(HTMLElement.prototype, "clientHeight", {
      configurable: true,
      get: () => 760,
    });
    Object.defineProperty(SVGElement.prototype, "getBBox", {
      configurable: true,
      value: function getBBox() {
        const tagName = this.tagName?.toLowerCase();
        if (tagName === "rect") {
          return { x: 100, y: 120, width: 320, height: 180 };
        }
        if (tagName === "svg") {
          return { x: 0, y: 0, width: 2400, height: 1400 };
        }
        return { x: 100, y: 120, width: 320, height: 180 };
      },
    });

    try {
      const { container } = render(
        <CodeBlock
          language="mermaid"
          value={'classDiagram\nclass Document\nclass Chunk\nDocument "1" -- "*" Chunk : contains'}
          incomplete={false}
          enableRichPreview={true}
        />,
      );

      fireEvent.click(screen.getByTitle(/view diagram/i));
      await screen.findByRole("button", { name: "Hide View" });

      await waitFor(() => {
        const stage = container.querySelector(
          '[style*="transform: translate"]',
        ) as HTMLElement | null;
        expect(stage).toBeTruthy();
        const transform = stage?.style.transform ?? "";
        const scaleMatch = transform.match(/scale\(([^)]+)\)/);
        expect(scaleMatch).toBeTruthy();
        expect(Number(scaleMatch?.[1] ?? "0")).toBeGreaterThan(1.5);
      });
    } finally {
      if (clientWidthDescriptor) {
        Object.defineProperty(HTMLElement.prototype, "clientWidth", clientWidthDescriptor);
      } else {
        Reflect.deleteProperty(HTMLElement.prototype, "clientWidth");
      }

      if (clientHeightDescriptor) {
        Object.defineProperty(HTMLElement.prototype, "clientHeight", clientHeightDescriptor);
      } else {
        Reflect.deleteProperty(HTMLElement.prototype, "clientHeight");
      }

      if (getBBoxDescriptor) {
        Object.defineProperty(SVGElement.prototype, "getBBox", getBBoxDescriptor);
      } else {
        Reflect.deleteProperty(SVGElement.prototype, "getBBox");
      }
    }
  });

  it("renders a graph-json diagram block", async () => {
    render(
      <StructuredBlockRenderer
        blocks={[
          {
            id: "diagram-2",
            type: "diagram",
            title: "Service Graph",
            diagram_type: "graph_canvas",
            source: "graph_json",
            syntax: "",
            description: "High-level service graph.",
            graph: {
              layout: "horizontal",
              nodes: [
                { id: "client", label: "Client", category: "edge" },
                { id: "api", label: "API", category: "service" },
              ],
              edges: [{ source: "client", target: "api", label: "request" }],
            },
          },
        ]}
      />,
    );

    expect(screen.getByText("Service Graph")).toBeInTheDocument();
    expect(screen.getByText("High-level service graph.")).toBeInTheDocument();
    expect(screen.getByText(/graph structure is ready/i)).toBeInTheDocument();
    fireEvent.click(screen.getByTitle(/view diagram/i));
    expect((await screen.findAllByText("Client")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("API").length).toBeGreaterThan(0);
  });

  it("renders structured mermaid diagram blocks through the shared code-block pipeline", async () => {
    const renderMock = vi.mocked(mermaid.render);

    render(
      <StructuredBlockRenderer
        blocks={[
          {
            id: "diagram-mermaid-1",
            type: "diagram",
            title: "Journey",
            diagram_type: "mermaid_journey",
            source: "mermaid",
            syntax:
              "journey\ntitle User Document Interaction Journey\nsection Upload\nUser uploads a document: $start$\n-> Upload complete",
            description: "User workflow",
          },
        ]}
      />,
    );

    expect(screen.getByText("Journey")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle(/view diagram/i));
    await waitFor(() => {
      expect(renderMock).toHaveBeenCalled();
    });

    const renderCall = renderMock.mock.calls.at(-1);
    expect(renderCall?.[1]).toContain("User uploads a document: 5: User");
    expect(renderCall?.[1]).toContain("Upload complete: 5: System");
  });

  it("opens structured mermaid blocks in preview mode by default", async () => {
    render(
      <DiagramBlock
        block={{
          id: "diagram-mermaid-open",
          type: "diagram",
          title: "Mindmap",
          diagram_type: "mermaid_mindmap",
          source: "mermaid",
          syntax: "mindmap\nIntroduction\nBackground\nKey Ideas",
          description: "Auto-open preview",
        }}
      />,
    );

    expect(await screen.findByRole("button", { name: "Hide View" })).toBeInTheDocument();
  });

  it("keeps mermaid preview closed after the user clicks hide view", async () => {
    render(
      <DiagramBlock
        block={{
          id: "diagram-mermaid-hide",
          type: "diagram",
          title: "Flowchart",
          diagram_type: "mermaid_flowchart",
          source: "mermaid",
          syntax: "flowchart LR\nA --> B",
          description: "Hideable preview",
        }}
      />,
    );

    const hideButton = await screen.findByRole("button", { name: "Hide View" });
    fireEvent.click(hideButton);

    expect(screen.getByTestId("highlighted-code-block")).toHaveTextContent(/flowchart LR/i);
    expect(screen.getByRole("button", { name: "View" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Hide View" })).not.toBeInTheDocument();
  });

  it("keeps inline mermaid source visible while streaming", () => {
    render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA -->"}
        incomplete={true}
        enableRichPreview={true}
      />,
    );

    expect(screen.getByTestId("highlighted-code-block")).toHaveTextContent(/flowchart LR/i);
    expect(screen.getByTitle(/view diagram/i)).toBeDisabled();
  });

  it("keeps query-page code blocks as plain mermaid source when rich preview is disabled", () => {
    render(
      <CodeBlock
        language="mermaid"
        value={"flowchart LR\nA --> B"}
        incomplete={false}
        enableRichPreview={false}
      />,
    );

    expect(screen.getByTestId("highlighted-code-block")).toHaveTextContent(/flowchart LR/i);
    expect(screen.queryByTitle(/expand diagram/i)).not.toBeInTheDocument();
  });
});
