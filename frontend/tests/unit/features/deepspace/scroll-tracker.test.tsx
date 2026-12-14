import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ScrollTracker from "@/app/dashboard/query/_components/ScrollTracker";
import ThreadScrollTracker from "@/app/dashboard/deepspace/_components/ScrollTracker";
import type { QueryThreadMessage } from "@/app/dashboard/query/_lib/stream-protocol";

describe("deepspace scroll tracker", () => {
  beforeEach(() => {
    let instances = 0;
    let disconnects = 0;

    class IntersectionObserverMock {
      constructor() {
        instances += 1;
      }

      observe() {}
      disconnect() {
        disconnects += 1;
      }
      unobserve() {}
    }

    Object.defineProperty(window, "IntersectionObserver", {
      configurable: true,
      writable: true,
      value: IntersectionObserverMock,
    });
    Object.defineProperty(window, "__deepspaceScrollTrackerObserverStats", {
      configurable: true,
      writable: true,
      value: {
        get instances() {
          return instances;
        },
        get disconnects() {
          return disconnects;
        },
      },
    });
  });

  it("renders clickable jump buttons for messages", () => {
    const scrollIntoView = vi.fn();
    const container = document.createElement("div");
    const message = document.createElement("div");
    message.setAttribute("data-message-id", "assistant-1");
    message.scrollIntoView = scrollIntoView;
    container.appendChild(message);

    render(
      <ScrollTracker
        messages={[
          {
            id: "assistant-1",
            role: "assistant",
            content: "Answer",
            rawContent: "Answer",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        scrollContainerRef={{ current: container }}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /answer 1: answer/i }));

    expect(scrollIntoView).toHaveBeenCalledWith({
      behavior: "smooth",
      block: "center",
      inline: "nearest",
    });
  });

  it("uses dots for the active message and removes the connecting rail", () => {
    const container = document.createElement("div");
    const message = document.createElement("div");
    message.setAttribute("data-message-id", "assistant-active");
    container.appendChild(message);

    const { container: tracker } = render(
      <ThreadScrollTracker
        messages={[
          {
            id: "assistant-active",
            role: "assistant",
            content: "Current answer",
            rawContent: "Current answer",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        scrollContainerRef={{ current: container }}
      />,
    );

    expect(tracker.querySelector(".deepspace-message-rail")).not.toBeInTheDocument();
    expect(tracker.querySelector(".deepspace-message-marker-active")).toHaveClass("h-1.5", "w-1.5");
    expect(tracker.querySelector(".deepspace-message-marker-active")).not.toHaveClass("h-5");
  });

  it("compresses older messages into capsules and expands a selected group into dots", () => {
    const scrollIntoView = vi.fn();
    const container = document.createElement("div");
    const messages = Array.from({ length: 24 }, (_, index) => {
      const element = document.createElement("div");
      element.setAttribute("data-message-id", `message-${index}`);
      element.scrollIntoView = scrollIntoView;
      container.appendChild(element);

      return {
        id: `message-${index}`,
        role: index % 2 === 0 ? ("user" as const) : ("assistant" as const),
        content: `Message ${index}`,
        rawContent: `Message ${index}`,
        createdAt: new Date().toISOString(),
        status: "ready" as const,
      };
    });

    const { container: tracker } = render(
      <ThreadScrollTracker messages={messages} scrollContainerRef={{ current: container }} />,
    );

    const olderGroup = screen.getByRole("button", {
      name: "8 older messages, show messages 1 to 8",
    });
    expect(olderGroup.querySelector(".deepspace-message-capsule")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /prompt 1:/i })).not.toBeInTheDocument();

    fireEvent.click(olderGroup);

    expect(scrollIntoView).toHaveBeenCalledWith({
      behavior: "smooth",
      block: "center",
      inline: "nearest",
    });
    expect(screen.getByRole("button", { name: /prompt 1: message 0/i })).toBeInTheDocument();
    expect(tracker.querySelectorAll(".deepspace-message-marker")).toHaveLength(24);
    expect(tracker.querySelector(".deepspace-message-marker-active")).toBeInTheDocument();
  });

  it("keeps the marker list internally scrollable so the insert action remains visible", () => {
    const container = document.createElement("div");
    const messages = Array.from({ length: 40 }, (_, index) => ({
      id: `assistant-${index}`,
      role: "assistant" as const,
      content: `Answer ${index}`,
      rawContent: `Answer ${index}`,
      createdAt: new Date().toISOString(),
      status: "ready" as const,
    }));

    render(
      <ScrollTracker
        messages={messages}
        scrollContainerRef={{ current: container }}
        onInsertActiveAnswer={() => {}}
      />,
    );

    expect(screen.getByLabelText(/deepspace message navigation/i)).toHaveClass("overflow-y-auto");
    expect(screen.getByLabelText(/deepspace message navigation/i)).toHaveClass(
      "[scrollbar-width:none]",
    );
    expect(screen.getByRole("button", { name: /insert focused output/i })).toHaveClass("shrink-0");
  });

  it("does not rebuild the observer when only message content changes", () => {
    const container = document.createElement("div");
    const scrollContainerRef = { current: container };
    const windowWithStats = window as Window & {
      __deepspaceScrollTrackerObserverStats?: {
        instances: number;
        disconnects: number;
      };
    };
    const { rerender } = render(
      <ScrollTracker
        messages={[
          {
            id: "assistant-1",
            role: "assistant",
            content: "Answer v1",
            rawContent: "Answer v1",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        scrollContainerRef={scrollContainerRef}
      />,
    );

    const stats = windowWithStats.__deepspaceScrollTrackerObserverStats;

    expect(stats?.instances ?? 0).toBe(1);
    expect(stats?.disconnects ?? 0).toBe(0);

    rerender(
      <ScrollTracker
        messages={[
          {
            id: "assistant-1",
            role: "assistant",
            content: "Answer v2",
            rawContent: "Answer v2",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        scrollContainerRef={scrollContainerRef}
      />,
    );

    expect(stats?.instances ?? 0).toBe(1);
    expect(stats?.disconnects ?? 0).toBe(0);
  });

  it("does not measure every message again on each scroll event", () => {
    const container = document.createElement("div");
    const message = document.createElement("div");
    message.setAttribute("data-message-id", "assistant-1");
    const measure = vi.spyOn(message, "getBoundingClientRect");
    container.appendChild(message);

    render(
      <ScrollTracker
        messages={[
          {
            id: "assistant-1",
            role: "assistant",
            content: "Answer",
            rawContent: "Answer",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        scrollContainerRef={{ current: container }}
      />,
    );

    fireEvent.scroll(container);
    fireEvent.scroll(container);

    expect(measure).not.toHaveBeenCalled();
  });

  it("uses intersection updates instead of rescanning message geometry during DeepSpace scroll", () => {
    const container = document.createElement("div");
    const message = document.createElement("div");
    message.setAttribute("data-message-id", "deep-space-1");
    const measure = vi.spyOn(message, "getBoundingClientRect");
    container.appendChild(message);

    render(
      <ThreadScrollTracker
        messages={[
          {
            id: "deep-space-1",
            role: "assistant",
            content: "Answer",
            rawContent: "Answer",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        scrollContainerRef={{ current: container }}
      />,
    );

    fireEvent.scroll(container);
    fireEvent.scroll(container);

    expect(measure).not.toHaveBeenCalled();
  });

  it("lazily assembles structured content when inserting the focused answer", () => {
    const onInsertActiveAnswer = vi.fn();
    const container = document.createElement("div");
    const message: QueryThreadMessage = {
      id: "assistant-structured-1",
      role: "assistant",
      content: "Answer",
      rawContent: "Answer",
      createdAt: new Date().toISOString(),
      status: "ready",
      citations: [],
      blocks: [
        {
          id: "chart-1",
          type: "chart",
          title: "Revenue",
          chart_type: "bar",
          series: [{ label: "Q1", value: 42 }],
          raw_payload: null,
          parser_source: "structured",
          x_key: "label",
          y_key: "value",
        },
        {
          id: "diagram-1",
          type: "diagram",
          title: "Flow",
          diagram_type: "mermaid_flowchart",
          source: "mermaid",
          syntax: "flowchart TD\nA-->B",
        },
        {
          id: "table-1",
          type: "table",
          title: "Metrics",
          headers: ["Quarter", "Value"],
          rows: [["Q1", "42"]],
        },
      ],
      artifacts: [],
      trace: null,
      followups: [],
      statusHistory: [],
      output: [],
      files: [],
      thinkingContent: "",
      confidence: undefined,
      traceId: undefined,
      cached: false,
      structured: null,
      error: null,
      activeVersionId: null,
      activeVersionIndex: 0,
      versionCount: 0,
      versions: [],
    };

    render(
      <ScrollTracker
        messages={[message]}
        scrollContainerRef={{ current: container }}
        onInsertActiveAnswer={onInsertActiveAnswer}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /insert focused output/i }));

    expect(onInsertActiveAnswer).toHaveBeenCalledTimes(1);
    expect(onInsertActiveAnswer.mock.calls[0]?.[0]).toContain("Answer");
    expect(onInsertActiveAnswer.mock.calls[0]?.[0]).toContain('"title": "Revenue"');
    expect(onInsertActiveAnswer.mock.calls[0]?.[0]).toContain("```mermaid");
    expect(onInsertActiveAnswer.mock.calls[0]?.[0]).toContain("flowchart TD");
    expect(onInsertActiveAnswer.mock.calls[0]?.[0]).toContain("| Quarter | Value |");
  });

  it("collapses older inactive message dots when only recent messages are mounted", () => {
    const container = document.createElement("div");
    container.scrollTo = vi.fn();
    const messages = [
      {
        id: "old-1",
        role: "user" as const,
        content: "Old question 1",
        rawContent: "Old question 1",
        createdAt: new Date().toISOString(),
        status: "ready" as const,
      },
      {
        id: "old-2",
        role: "assistant" as const,
        content: "Old answer 2",
        rawContent: "Old answer 2",
        createdAt: new Date().toISOString(),
        status: "ready" as const,
      },
      {
        id: "recent-3",
        role: "user" as const,
        content: "Recent question 3",
        rawContent: "Recent question 3",
        createdAt: new Date().toISOString(),
        status: "ready" as const,
      },
      {
        id: "recent-4",
        role: "assistant" as const,
        content: "Recent answer 4",
        rawContent: "Recent answer 4",
        createdAt: new Date().toISOString(),
        status: "ready" as const,
      },
    ];

    for (const id of ["recent-3", "recent-4"]) {
      const node = document.createElement("div");
      node.setAttribute("data-message-id", id);
      container.appendChild(node);
    }

    render(
      <ThreadScrollTracker
        messages={messages}
        scrollContainerRef={{ current: container }}
      />,
    );

    expect(screen.getByRole("button", { name: /2 older messages collapsed/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /prompt 1/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /answer 2/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /prompt 3: recent question 3/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /answer 4: recent answer 4/i })).toBeInTheDocument();
  });
});
