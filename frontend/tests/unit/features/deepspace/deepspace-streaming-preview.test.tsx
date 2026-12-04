import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const markdownRendererMock = vi.fn(({ content }: { content: string }) => (
  <div>Markdown: {content}</div>
));

vi.mock("@/app/dashboard/deepspace/_components/DeepSpaceMarkdownRenderer", () => ({
  default: (props: { content: string }) => markdownRendererMock(props),
}));

import DeepSpaceThread from "@/app/dashboard/deepspace/_components/DeepSpaceThread";

describe("DeepSpaceThread streaming preview", () => {
  beforeEach(() => {
    markdownRendererMock.mockClear();
  });

  it("offers prompt editing only for the latest completed user and assistant turn", () => {
    const onStartEdit = vi.fn();
    const createdAt = new Date().toISOString();
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "user-old",
            role: "user",
            content: "Older prompt",
            rawContent: "Older prompt",
            createdAt,
            status: "ready",
          },
          {
            id: "assistant-old",
            role: "assistant",
            content: "Older answer",
            rawContent: "Older answer",
            createdAt,
            status: "ready",
          },
          {
            id: "user-latest",
            role: "user",
            content: "Latest prompt",
            rawContent: "Latest prompt",
            createdAt,
            status: "ready",
          },
          {
            id: "assistant-latest",
            role: "assistant",
            content: "Latest answer",
            rawContent: "Latest answer",
            createdAt,
            status: "ready",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onStartEdit={onStartEdit}
      />,
    );

    const editButtons = screen.getAllByRole("button", { name: "EDIT" });
    expect(editButtons).toHaveLength(1);
    fireEvent.click(editButtons[0]!);
    expect(onStartEdit).toHaveBeenCalledWith("user-latest");
  });

  it("shows the wormhole only while the assistant has no streamed progress", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_waiting_1",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "streaming",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByRole("status", { name: /preparing a response/i })).toBeInTheDocument();
  });

  it("shows a rich preview while streaming by mounting the markdown renderer", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_streaming_1",
            role: "assistant",
            content: "Streaming answer text",
            rawContent: "Streaming answer text",
            createdAt: new Date().toISOString(),
            status: "streaming",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByText("Markdown: Streaming answer text")).toBeInTheDocument();
    expect(markdownRendererMock).toHaveBeenCalledTimes(1);
  });

  it("renders the rich markdown view once the message is complete", () => {
    markdownRendererMock.mockClear();

    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_ready_1",
            role: "assistant",
            content: "Finished answer text",
            rawContent: "Finished answer text",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByText("Markdown: Finished answer text")).toBeInTheDocument();
    expect(markdownRendererMock).toHaveBeenCalledTimes(1);
  });

  it("activates the saved response selected by the previous-version control", () => {
    const onActivateVersion = vi.fn();
    const createdAt = new Date().toISOString();
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_versioned_1",
            role: "assistant",
            content: "Second saved answer",
            rawContent: "Second saved answer",
            createdAt,
            status: "ready",
            activeVersionId: "version-2",
            activeVersionIndex: 2,
            versionCount: 2,
            versions: [
              {
                id: "version-1",
                version_index: 1,
                content: "First saved answer",
                source_type: "assistant",
                created_at: createdAt,
              },
              {
                id: "version-2",
                version_index: 2,
                content: "Second saved answer",
                source_type: "assistant",
                created_at: createdAt,
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onActivateVersion={onActivateVersion}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Show previous response version" }));

    expect(onActivateVersion).toHaveBeenCalledWith("assistant_versioned_1", "version-1");
    expect(screen.getByRole("button", { name: "Show next response version" })).toBeInTheDocument();
  });

  it("shows tool activity in the same thinking panel even without model-thinking text", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_tool_activity_1",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "streaming",
            agentSteps: [
              {
                id: "tool_step_1",
                type: "tool_result",
                toolName: "mcp_gmail_search_threads",
                toolInput: { query: "in:inbox" },
                toolOutput: "Found 13 threads",
                status: "completed",
                success: true,
                startedAt: new Date().toISOString(),
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByText("Thinking & activity…")).toBeInTheDocument();
    expect(screen.getByText("mcp_gmail_search_threads")).toBeInTheDocument();
    expect(screen.getByText("Found 13 threads")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: /preparing a response/i })).not.toBeInTheDocument();
  });

  it("keeps the first-frame wormhole out of the way once thinking content arrives", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_thinking_progress_1",
            role: "assistant",
            content: "",
            rawContent: "",
            thinkingContent: "Planning the response.",
            createdAt: new Date().toISOString(),
            status: "streaming",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByText("Thinking & activity…")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: /preparing a response/i })).not.toBeInTheDocument();
  });

  it("does not render legacy aggregate thinking above a rehydrated timeline", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_rehydrated_timeline_1",
            role: "assistant",
            content: "The weather result is ready.",
            rawContent: "The weather result is ready.",
            thinkingContent: "Old aggregate thought that must not appear above the timeline.",
            createdAt: new Date().toISOString(),
            status: "ready",
            timeline: [
              {
                id: "timeline_tool_1",
                stepId: "timeline_tool_1",
                turnIndex: 0,
                phase: "exploring",
                type: "tool_output",
                title: "Weather search",
                status: "completed",
                startedAt: new Date().toISOString(),
                completedAt: new Date().toISOString(),
                toolName: "web_search",
                toolOutput: "Weather result received.",
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(
      screen.queryByText("Old aggregate thought that must not appear above the timeline."),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Weather search")).toBeInTheDocument();
  });

  it("renders tool payloads as readable labels instead of raw JSON", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_readable_tool_1",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "ready",
            agentSteps: [
              {
                id: "tool_readable_1",
                type: "tool_result",
                toolName: "web_search",
                toolInput: { max_results: 5, query: "recent US and Europe news" },
                toolOutput: JSON.stringify({
                  count: 2,
                  results: ["Reuters", "BBC"],
                }),
                status: "completed",
                success: true,
                startedAt: new Date().toISOString(),
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    const activity = screen.getByTestId("deepspace-activity-step");
    expect(activity).toHaveTextContent("Max Results: 5");
    expect(activity).toHaveTextContent("Query: recent US and Europe news");
    expect(activity).toHaveTextContent("Results:");
    expect(activity).not.toHaveTextContent('{"count":2');
  });

  it("shows a completed duration summary and keeps the full result expandable", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_timeline_complete_1",
            role: "assistant",
            content: "The summary is ready.",
            rawContent: "The summary is ready.",
            createdAt: "2026-08-19T10:00:00.000Z",
            status: "ready",
            timeline: [
              {
                id: "tool_result_1",
                stepId: "tool_result_1",
                turnIndex: 1,
                phase: "thinking",
                type: "tool_output",
                title: "Tool result",
                status: "completed",
                startedAt: "2026-08-19T10:00:00.000Z",
                completedAt: "2026-08-19T10:00:12.000Z",
                toolName: "web_search",
                toolOutput: JSON.stringify({
                  count: 2,
                  results: ["Reuters — AI policy", "BBC — AI research"],
                }),
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByText("Worked for 12 seconds")).toBeInTheDocument();
    expect(screen.getAllByText("Tool result").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Count: 2/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Reuters — AI policy/)).toBeInTheDocument();

    fireEvent.click(screen.getByText("Worked for 12 seconds"));
    expect(screen.getByText("Thinking & activity")).toBeInTheDocument();
  });

  it("does not show the provider's transient pending_tool fragment as a duplicate", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_pending_tool_1",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "error",
            agentSteps: [
              {
                id: "pending_step",
                type: "tool_error",
                toolName: "pending_tool",
                toolOutput: "transient argument fragment",
                status: "failed",
                startedAt: new Date().toISOString(),
              },
              {
                id: "resolved_step",
                type: "tool_result",
                toolName: "todo_write",
                toolOutput: "10 tasks saved",
                status: "completed",
                success: true,
                startedAt: new Date().toISOString(),
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.queryByText("pending_tool")).not.toBeInTheDocument();
    expect(screen.getByText("todo_write")).toBeInTheDocument();
  });

  it("renders the live activity timeline in its actual streamed order", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_timeline_1",
            role: "assistant",
            content: "Finished answer",
            rawContent: "Finished answer",
            createdAt: new Date().toISOString(),
            status: "ready",
            timeline: [
              {
                id: "think_1",
                stepId: "think_1",
                turnIndex: 1,
                phase: "thinking",
                type: "thinking",
                title: "Internal Thought",
                status: "completed",
                startedAt: new Date().toISOString(),
                details: "I will create the list.",
              },
              {
                id: "tool_1",
                stepId: "tool_1",
                turnIndex: 1,
                phase: "modifying",
                type: "tool_call",
                title: "Write tasks",
                status: "completed",
                startedAt: new Date().toISOString(),
                toolName: "todo_write",
                toolInputStream: '{"tasks":[',
                toolOutput: "10 tasks saved",
              },
              {
                id: "think_2",
                stepId: "think_2",
                turnIndex: 2,
                phase: "thinking",
                type: "thinking",
                title: "Internal Thought",
                status: "completed",
                startedAt: new Date().toISOString(),
                details: "I can now summarize it.",
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    const steps = screen.getAllByTestId("deepspace-timeline-step");
    expect(steps.map((step) => step.textContent)).toEqual(
      expect.arrayContaining([
        expect.stringContaining("I will create the list."),
        expect.stringContaining("todo_write"),
        expect.stringContaining("I can now summarize it."),
      ]),
    );
    expect(steps[0]?.textContent).toContain("I will create the list.");
    expect(steps[1]?.textContent).toContain("todo_write");
    expect(steps[2]?.textContent).toContain("I can now summarize it.");
  });

  it("renders streamed thinking with the Markdown renderer instead of plain paragraph text", () => {
    markdownRendererMock.mockClear();
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_structured_thinking_1",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "streaming",
            timeline: [
              {
                id: "thinking_structured_1",
                stepId: "thinking_structured_1",
                turnIndex: 1,
                phase: "thinking",
                type: "thinking",
                title: "Internal Thought",
                status: "running",
                startedAt: new Date().toISOString(),
                details: "## Plan\n\n- Inspect the source\n- Summarize the result",
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(markdownRendererMock).toHaveBeenCalledWith(
      expect.objectContaining({
        content: "## Plan\n\n- Inspect the source\n- Summarize the result",
        streaming: true,
        compact: true,
      }),
    );
  });

  it("renders model activity messages as Markdown in the timeline", () => {
    markdownRendererMock.mockClear();
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_model_message_1",
            role: "assistant",
            content: "Final answer",
            rawContent: "Final answer",
            createdAt: new Date().toISOString(),
            status: "ready",
            timeline: [
              {
                id: "model_message_1",
                stepId: "model_message_1",
                turnIndex: 1,
                phase: "thinking",
                type: "model_message",
                title: "Model message",
                status: "completed",
                startedAt: new Date().toISOString(),
                details: "## Gmail status\n\n- Connection needs attention",
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(markdownRendererMock).toHaveBeenCalledWith(
      expect.objectContaining({
        content: "## Gmail status\n\n- Connection needs attention",
        compact: true,
      }),
    );
  });

  it("does not rerun the markdown renderer when local copy state changes", () => {
    markdownRendererMock.mockClear();
    const message = {
      id: "assistant_copy_1",
      role: "assistant" as const,
      content: "Copyable answer text",
      rawContent: "Copyable answer text",
      createdAt: new Date().toISOString(),
      status: "ready" as const,
    };

    const { rerender } = render(
      <DeepSpaceThread
        messages={[message]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(markdownRendererMock).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: /copy/i }));
    expect(markdownRendererMock).toHaveBeenCalledTimes(1);

    rerender(
      <DeepSpaceThread
        messages={[message]}
        emptyPrompts={[]}
        onPromptSelect={() => undefined}
        onInsertLatestAnswer={() => undefined}
      />,
    );

    expect(markdownRendererMock).toHaveBeenCalledTimes(1);
  });

  it("renders an inline question card with selectable and custom answers", async () => {
    const onSubmitUserQuestion = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_question_1",
            role: "assistant",
            content: "Which format should I use?",
            rawContent: "Which format should I use?",
            createdAt: new Date().toISOString(),
            status: "ready",
            agentSteps: [
              {
                id: "question_step_1",
                type: "ask_user_question",
                toolName: "ask_user",
                toolId: "question-call-1",
                status: "awaiting_approval",
                startedAt: new Date().toISOString(),
                data: {
                  question_id: "question-1",
                  message: "Which format should I use?",
                  options: ["Markdown", "Plain text"],
                },
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onSubmitUserQuestion={onSubmitUserQuestion}
      />,
    );

    expect(screen.getByLabelText("DeepSpace question")).toBeInTheDocument();
    expect(screen.getAllByText("Which format should I use?").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Your input is needed")).toBeInTheDocument();
    expect(screen.getByText("Waiting for you")).toBeInTheDocument();
    expect(screen.getByText("Recommended")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Write a different answer" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );

    fireEvent.click(screen.getByRole("button", { name: /Recommended: Markdown/i }));
    await waitFor(() => expect(onSubmitUserQuestion).toHaveBeenCalledWith("Markdown"));
  });

  it("opens and submits a custom answer from the question card", async () => {
    const onSubmitUserQuestion = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_question_custom",
            role: "assistant",
            content: "Which format should I use?",
            rawContent: "Which format should I use?",
            createdAt: new Date().toISOString(),
            status: "ready",
            agentSteps: [
              {
                id: "question_step_custom",
                type: "ask_user_question",
                toolName: "ask_user",
                toolId: "question-call-custom",
                status: "awaiting_approval",
                startedAt: new Date().toISOString(),
                data: {
                  question_id: "question-custom",
                  message: "Which format should I use?",
                  options: ["Markdown", "Plain text"],
                },
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onSubmitUserQuestion={onSubmitUserQuestion}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Write a different answer" }));
    const customAnswer = screen.getByRole("textbox", { name: "Write your answer" });
    expect(screen.getByRole("button", { name: "Hide custom answer" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    fireEvent.change(customAnswer, { target: { value: "Use Markdown with a short summary." } });
    fireEvent.click(screen.getByRole("button", { name: "Send answer" }));

    await waitFor(() =>
      expect(onSubmitUserQuestion).toHaveBeenCalledWith("Use Markdown with a short summary."),
    );
  });

  it("supports OpenCode-style multi-question forms with keyed answers", async () => {
    const onSubmitUserQuestion = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_question_multi",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "ready",
            agentSteps: [
              {
                id: "question_step_multi",
                type: "ask_user_question",
                toolName: "ask_user",
                toolId: "question-call-multi",
                status: "awaiting_approval",
                startedAt: new Date().toISOString(),
                data: {
                  question_id: "question-multi",
                  questions: [
                    {
                      id: "format",
                      header: "Output format",
                      question: "Choose **format**",
                      options: [{ value: "md", label: "**Markdown**" }, "Plain text"],
                    },
                    {
                      id: "audience",
                      question: "Who is it for?",
                      options: ["Team", "Public"],
                    },
                  ],
                },
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onSubmitUserQuestion={onSubmitUserQuestion}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Recommended: \*\*Markdown\*\*/i }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: /Choose: Public/i }));
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));

    await waitFor(() =>
      expect(onSubmitUserQuestion).toHaveBeenCalledWith(
        JSON.stringify({ answers: { format: "md", audience: "Public" } }),
      ),
    );
  });

  it("routes question and option copy through the Markdown renderer", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_question_markdown",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "ready",
            agentSteps: [
              {
                id: "question_step_markdown",
                type: "ask_user_question",
                toolName: "ask_user",
                toolId: "question-call-markdown",
                status: "awaiting_approval",
                startedAt: new Date().toISOString(),
                data: {
                  question_id: "question-markdown",
                  message: "Choose **one** option:\n\n- Pick the fastest path.",
                  options: ["**Research** the market", "Track **Alphabet**"],
                },
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onSubmitUserQuestion={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(markdownRendererMock).toHaveBeenCalledWith(
      expect.objectContaining({
        content: "Choose **one** option:\n\n- Pick the fastest path.",
        compact: true,
      }),
    );
    expect(markdownRendererMock).toHaveBeenCalledWith(
      expect.objectContaining({ content: "**Research** the market", compact: true }),
    );
    expect(markdownRendererMock).toHaveBeenCalledWith(
      expect.objectContaining({ content: "Track **Alphabet**", compact: true }),
    );
  });

  it("renders permission messages through the Markdown renderer", () => {
    const onResolveApproval = vi.fn().mockResolvedValue(undefined);
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_permission_markdown",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "ready",
            agentSteps: [
              {
                id: "permission_step_markdown",
                type: "permission_request",
                toolName: "mcp_tool",
                toolId: "permission-call-markdown",
                status: "awaiting_approval",
                startedAt: new Date().toISOString(),
                data: {
                  approval_id: "approval-markdown",
                  message: "Allow **writing** to the connected service?",
                  mcp_server: "Example MCP",
                  mcp_tool: "write_record",
                },
              },
            ],
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
        onResolveApproval={onResolveApproval}
      />,
    );

    expect(screen.getByText("Approval required")).toBeInTheDocument();
    expect(markdownRendererMock).toHaveBeenCalledWith(
      expect.objectContaining({
        content: "Allow **writing** to the connected service?",
        compact: true,
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    return waitFor(() =>
      expect(onResolveApproval).toHaveBeenCalledWith("approval-markdown", "approved"),
    );
  });

  it("shows retry on a system fault only when its failed queue turn is confirmed", () => {
    const onRetryFailedTurn = vi.fn();
    const failedMessage = {
      id: "assistant-failed-1",
      clientRequestId: "failed-turn-1",
      role: "assistant" as const,
      content: "",
      rawContent: "",
      createdAt: new Date().toISOString(),
      status: "error" as const,
      error: {
        code: "LLM_REQUEST_FAILED",
        message: "Rate limit exceeded. Try again later.",
        category: "provider" as const,
      },
    };
    const defaultProps = {
      messages: [failedMessage],
      emptyPrompts: [],
      onPromptSelect: () => {},
      onInsertLatestAnswer: () => {},
      onRetryFailedTurn,
    };
    const { rerender } = render(
      <DeepSpaceThread {...defaultProps} retryableRequestIds={new Set<string>()} />,
    );

    expect(screen.queryByRole("button", { name: "Retry failed prompt" })).not.toBeInTheDocument();

    rerender(
      <DeepSpaceThread {...defaultProps} retryableRequestIds={new Set(["failed-turn-1"])} />,
    );
    const retryButton = screen.getByRole("button", { name: "Retry failed prompt" });
    expect(retryButton.closest(".deepspace-execution-error")).toBeInTheDocument();
    fireEvent.click(retryButton);
    expect(onRetryFailedTurn).toHaveBeenCalledWith("failed-turn-1");

    rerender(
      <DeepSpaceThread
        {...defaultProps}
        retryableRequestIds={new Set(["failed-turn-1"])}
        retryingRequestId="failed-turn-1"
      />,
    );
    expect(screen.getByRole("button", { name: "Retrying failed prompt" })).toBeDisabled();
  });

  it("renders export formats in a body overlay without expanding the action capsule", async () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant_export_overlay_1",
            role: "assistant",
            content: "Exportable response text",
            rawContent: "Exportable response text",
            createdAt: new Date().toISOString(),
            status: "ready",
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    const exportButton = screen.getByRole("button", { name: "Export response" });
    const actionCapsule = exportButton.parentElement?.parentElement;
    fireEvent.click(exportButton);

    const exportMenu = await screen.findByRole("group", { name: "Export format" });
    await waitFor(() => expect(exportMenu).toHaveStyle({ visibility: "visible" }));
    expect(exportMenu.parentElement).toBe(document.body);
    expect(exportMenu).toHaveClass("deepspace-export-menu", "fixed");
    expect(exportMenu).not.toHaveClass("theme-panel-strong");
    expect(actionCapsule).not.toContainElement(exportMenu);
    expect(screen.getByRole("button", { name: "Export response" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("group", { name: "Export format" })).toBeNull());
  });

  it("closes the export overlay when the chat panel becomes inactive", async () => {
    const props = {
      messages: [
        {
          id: "assistant_hidden_export_1",
          role: "assistant" as const,
          content: "Exportable response text",
          rawContent: "Exportable response text",
          createdAt: new Date().toISOString(),
          status: "ready" as const,
        },
      ],
      emptyPrompts: [],
      onPromptSelect: () => {},
      onInsertLatestAnswer: () => {},
    };
    const view = render(<DeepSpaceThread {...props} />);

    fireEvent.click(screen.getByRole("button", { name: "Export response" }));
    expect(await screen.findByRole("group", { name: "Export format" })).toBeInTheDocument();

    view.rerender(<DeepSpaceThread {...props} active={false} />);
    await waitFor(() => {
      expect(screen.queryByRole("group", { name: "Export format" })).toBeNull();
      expect(screen.getByRole("button", { name: "Export response" })).toHaveAttribute(
        "aria-expanded",
        "false",
      );
    });

    view.rerender(<DeepSpaceThread {...props} active />);
    await waitFor(() => expect(screen.queryByRole("group", { name: "Export format" })).toBeNull());
  });

  it("shows a request rejection as a request error, not provider downtime", () => {
    render(
      <DeepSpaceThread
        messages={[
          {
            id: "assistant-rejected-1",
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "error",
            error: {
              code: "LLM_REQUEST_REJECTED",
              message: "The provider rejected the request parameters.",
              category: "request",
            },
          },
        ]}
        emptyPrompts={[]}
        onPromptSelect={() => {}}
        onInsertLatestAnswer={() => {}}
      />,
    );

    expect(screen.getByText("Request rejected")).toBeInTheDocument();
    expect(screen.queryByText("Provider unavailable")).not.toBeInTheDocument();
  });
});
