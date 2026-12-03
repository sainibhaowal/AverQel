import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import DeepSpaceComposer from "@/app/dashboard/deepspace/_components/DeepSpaceComposer";
import DeepSpaceQueueBar from "@/app/dashboard/deepspace/_components/DeepSpaceQueueBar";

describe("DeepSpaceComposer active-turn controls", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("navigates submitted prompt history with Up and Down while restoring the current draft", () => {
    const onSubmit = vi.fn();

    function ComposerHistoryHarness() {
      const [query, setQuery] = useState("");
      return (
        <DeepSpaceComposer
          query={query}
          isStreaming={false}
          onQueryChange={setQuery}
          onSubmit={() => {
            onSubmit();
            setQuery("");
          }}
          onStop={vi.fn()}
        />
      );
    }

    render(<ComposerHistoryHarness />);
    const textarea = screen.getByPlaceholderText("Message DeepSpace...") as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "first prompt" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    fireEvent.change(textarea, { target: { value: "second prompt" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    fireEvent.change(textarea, { target: { value: "current draft" } });
    textarea.setSelectionRange(0, 0);

    fireEvent.keyDown(textarea, { key: "ArrowUp" });
    expect(textarea).toHaveValue("second prompt");
    fireEvent.keyDown(textarea, { key: "ArrowUp" });
    expect(textarea).toHaveValue("first prompt");
    fireEvent.keyDown(textarea, { key: "ArrowDown" });
    expect(textarea).toHaveValue("second prompt");
    fireEvent.keyDown(textarea, { key: "ArrowDown" });
    expect(textarea).toHaveValue("current draft");
    expect(onSubmit).toHaveBeenCalledTimes(2);
  });

  it("leaves normal multiline cursor movement and modifier shortcuts untouched", () => {
    const onQueryChange = vi.fn();
    render(
      <DeepSpaceComposer
        query={"first line\nsecond line"}
        isStreaming={false}
        onQueryChange={onQueryChange}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    const textarea = screen.getByPlaceholderText("Message DeepSpace...") as HTMLTextAreaElement;
    textarea.focus();
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);

    fireEvent.keyDown(textarea, { key: "ArrowUp" });
    fireEvent.keyDown(textarea, { key: "ArrowDown", shiftKey: true });

    expect(onQueryChange).not.toHaveBeenCalled();
  });

  it("grows the message field up to five rows, then scrolls longer drafts inside it", () => {
    const renderComposer = (query: string) => (
      <DeepSpaceComposer
        query={query}
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />
    );
    const { rerender } = render(renderComposer(""));
    const textarea = screen.getByPlaceholderText("Message DeepSpace...") as HTMLTextAreaElement;
    let measuredScrollHeight = 72;
    Object.defineProperty(textarea, "scrollHeight", {
      configurable: true,
      get: () => measuredScrollHeight,
    });

    rerender(renderComposer("A short prompt"));
    const compactHeight = Number.parseFloat(textarea.style.height);
    expect(compactHeight).toBeGreaterThan(0);
    expect(textarea.style.overflowY).toBe("hidden");

    measuredScrollHeight = 500;
    rerender(renderComposer("A much longer prompt that needs more room"));
    const expandedHeight = Number.parseFloat(textarea.style.height);
    expect(textarea).toHaveAttribute("rows", "2");
    expect(textarea).toHaveClass("max-h-[8.5rem]");
    expect(expandedHeight).toBeGreaterThan(compactHeight);
    expect(expandedHeight).toBeLessThanOrEqual(136);
    expect(textarea.style.overflowY).toBe("auto");
  });

  it("hides Steer and Stop without an active assistant while keeping queue sending available", () => {
    render(
      <DeepSpaceComposer
        query="A new message"
        isStreaming
        showActiveResponseControls={false}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    expect(screen.queryByRole("button", { name: "Steer" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stop response" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Queue message" })).toBeInTheDocument();
  });

  it("shows the live output estimate and generation rate during a stream", () => {
    vi.useFakeTimers();
    const startedAtMs = 1_000;
    vi.setSystemTime(startedAtMs + 2_000);

    render(
      <DeepSpaceComposer
        query=""
        isStreaming
        contextUsedTokens={4516}
        contextLimit={1_048_576}
        requestInputTokens={4516}
        requestOutputTokens={12}
        liveOutputTokens={15}
        liveOutputStartedAtMs={startedAtMs}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    expect(screen.getByText(/4,516 model in · 12 model out ·/)).toBeInTheDocument();
    expect(screen.getByText(/~7\.5 tok\/s/)).toBeInTheDocument();
  });

  it("labels turn estimates separately from latest provider-round usage", () => {
    render(
      <DeepSpaceComposer
        query=""
        isStreaming={false}
        contextUsedTokens={8_046}
        contextLimit={1_048_576}
        requestInputTokens={38_952}
        requestOutputTokens={1_908}
        requestInputTokensSource="serialized_request_estimate"
        requestOutputTokensSource="serialized_response_estimate"
        providerUsage={{
          input_tokens: 7_324,
          output_tokens: 901,
          cached_input_tokens: 7_168,
          cache_write_input_tokens: 0,
          usage_source: "provider",
        }}
        providerUsageScope="latest_reported_round"
        providerUsageRoundCount={5}
        providerTurnUsage={{
          input_tokens: 38_952,
          output_tokens: 1_908,
          cached_input_tokens: 35_840,
          cache_write_input_tokens: 0,
          reasoning_tokens: 407,
          usage_source: "provider",
        }}
        sessionTitle="Drawer expand animation from left"
        totalMessageCount={40}
        userMessageCount={3}
        assistantMessageCount={31}
        sessionReasoningTokens={407}
        sessionCacheReadTokens={35_840}
        sessionCacheWriteTokens={0}
        sessionProviderInputTokens={38_952}
        sessionProviderOutputTokens={1_908}
        sessionTotalCostUsd={0}
        sessionCreatedAt="2026-11-25T20:39:00Z"
        sessionLastActivityAt="2026-11-28T04:54:00Z"
        promptCacheMode="google_implicit"
        promptCacheStatus="native_requested"
        promptCacheEligible
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Show context usage details" }));
    const dialog = screen.getByRole("dialog", { name: "Context usage details" });
    expect(dialog).toHaveTextContent("Drawer expand animation from left");
    expect(dialog).toHaveTextContent("Messages40");
    expect(dialog).toHaveTextContent("Context Limit1,048,576");
    expect(dialog).toHaveTextContent("Input Tokens38,952");
    expect(dialog).toHaveTextContent("Output Tokens1,908");
    expect(dialog).toHaveTextContent("Reasoning Tokens407");
    expect(dialog).toHaveTextContent("Cache Tokens (read/write)35,840 / 0");
    expect(dialog).toHaveTextContent("User Messages3");
    expect(dialog).toHaveTextContent("Assistant Messages31");
    expect(dialog).toHaveTextContent("Total Cost$0.00");
  });

  it("shows an opaque attachment tooltip above the animated composer border", () => {
    render(
      <DeepSpaceComposer
        conversationId="conversation-1"
        query=""
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    const attachmentButton = screen.getByRole("button", { name: "Attach files from your device" });
    fireEvent.mouseEnter(attachmentButton);

    const tooltip = screen.getByRole("tooltip");
    expect(tooltip).toHaveTextContent("Attach files or paste a screenshot");
    expect(tooltip).toHaveClass("averqel-tooltip-surface", "fixed", "z-[10000]");
    expect(tooltip.parentElement).toBe(document.body);
    expect(attachmentButton).toHaveAttribute("aria-describedby", "deepspace-attach-files-tooltip");

    fireEvent.mouseLeave(attachmentButton);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("keeps the reasoning menu opaque and above the animated composer border", () => {
    render(
      <DeepSpaceComposer
        query=""
        isStreaming={false}
        modelName="gemini-3-pro"
        availableModels={[
          {
            providerId: "google",
            providerName: "Google",
            modelName: "gemini-3-pro",
            displayName: "Gemini 3 Pro",
            reasoningCapabilitiesKnown: true,
            supportedReasoningEfforts: ["medium"],
          },
        ]}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Choose reasoning effort" }));

    const mediumOption = screen.getByRole("button", { name: "Medium" });
    const menu = mediumOption.parentElement;
    expect(menu).toHaveClass(
      "deepspace-reasoning-menu",
      "isolate",
      "bg-[#f4fbf7]",
      "dark:bg-[#101612]",
    );
    expect(menu?.closest('[class*="z-[80]"]')).not.toBeNull();
  });

  it("keeps the draft editable and exposes queue and stop actions", () => {
    const onSubmit = vi.fn();
    const onStop = vi.fn();

    render(
      <DeepSpaceComposer
        query="Use the second file instead"
        isStreaming
        onQueryChange={vi.fn()}
        onSubmit={onSubmit}
        onStop={onStop}
      />,
    );

    expect(screen.getByPlaceholderText("Message DeepSpace...")).not.toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Queue message" }));
    fireEvent.click(screen.getByRole("button", { name: "Stop response" }));

    expect(onSubmit).toHaveBeenCalledOnce();
    expect(onStop).toHaveBeenCalledOnce();
    expect(screen.queryByRole("button", { name: "Steer" })).not.toBeInTheDocument();
    expect(screen.queryByText("Summarize the next document")).not.toBeInTheDocument();
  });

  it("keeps Steer on the queued row instead of the composer", () => {
    const onSteerQueuedTurn = vi.fn();

    render(
      <DeepSpaceQueueBar
        queuedTurns={[
          { clientRequestId: "queued-1", prompt: "Run this next", status: "queued" },
        ]}
        onSteerQueuedTurn={onSteerQueuedTurn}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Steer queued message 1" }));
    expect(onSteerQueuedTurn).toHaveBeenCalledWith("queued-1");
  });

  it("opens a queued prompt in edit mode and saves it without submitting a new turn", async () => {
    const onSubmit = vi.fn();
    const onSaveQueueEdit = vi.fn(async () => true);
    const onCancelQueueEdit = vi.fn();

    render(
      <DeepSpaceComposer
        query="Revised queued prompt"
        isStreaming
        editingQueuedTurnId="queued-1"
        onQueryChange={vi.fn()}
        onSubmit={onSubmit}
        onSaveQueueEdit={onSaveQueueEdit}
        onStop={vi.fn()}
      />,
    );

    expect(screen.getByPlaceholderText("Edit queued prompt…")).toHaveValue("Revised queued prompt");
    fireEvent.click(screen.getByRole("button", { name: "Save queued prompt" }));
    expect(onSaveQueueEdit).toHaveBeenCalledWith("queued-1", "Revised queued prompt");
    expect(onSubmit).not.toHaveBeenCalled();

    render(
      <DeepSpaceQueueBar
        queuedTurns={[
          { clientRequestId: "queued-1", prompt: "Original queued prompt", status: "queued" },
        ]}
        editingQueuedTurnId="queued-1"
        onCancelQueueEdit={onCancelQueueEdit}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel edit" }));
    expect(onCancelQueueEdit).toHaveBeenCalledOnce();
  });

  it("offers edit only for still-pending queue rows", () => {
    const onEditQueuedTurn = vi.fn();

    render(
      <DeepSpaceQueueBar
        onEditQueuedTurn={onEditQueuedTurn}
        queuedTurns={[
          { clientRequestId: "queued-1", prompt: "Pending prompt", status: "queued" },
          { clientRequestId: "failed-1", prompt: "Failed prompt", status: "failed" },
          { clientRequestId: "waiting-1", prompt: "Running prompt", status: "running" },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit queued message 1" }));
    expect(onEditQueuedTurn).toHaveBeenCalledWith("queued-1");
    expect(screen.queryByRole("button", { name: "Edit queued message 2" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit queued message 3" })).not.toBeInTheDocument();
  });

  it("keeps a failed queue row visible with a retry action", () => {
    const onRetryFailedTurn = vi.fn();

    render(
      <DeepSpaceQueueBar
        queuedTurns={[{ clientRequestId: "failed-1", prompt: "Retry this prompt", status: "failed" }]}
        onRetryFailedTurn={onRetryFailedTurn}
      />,
    );

    expect(screen.getByRole("region", { name: "Queue bar" })).toHaveTextContent("Failed");
    fireEvent.click(screen.getByRole("button", { name: "Retry prompt" }));
    expect(onRetryFailedTurn).toHaveBeenCalledWith("failed-1");
  });

  it("uses one composer-width rounded card for the visible queue", () => {
    render(
      <DeepSpaceQueueBar
        queuedTurns={[{ clientRequestId: "queued-1", prompt: "Pending prompt", status: "queued" }]}
      />,
    );

    const queueBar = screen.getByRole("region", { name: "Queue bar" });
    const card = queueBar.firstElementChild;
    expect(queueBar).not.toHaveClass("border-y");
    expect(card).toHaveClass("max-w-[min(100%,74rem)]", "rounded-[1.2rem]");
  });

  it("filters models by display name, model id, provider, and quantization", () => {
    const onModelSelect = vi.fn();

    render(
      <DeepSpaceComposer
        query=""
        isStreaming={false}
        modelName="deepseek-v4-pro"
        availableModels={[
          {
            providerId: "lmstudio",
            modelName: "deepseek-v4-pro",
            displayName: "DeepSeek V4 Pro",
            quantization: "Q4_K_M",
          },
          {
            providerId: "openai",
            modelName: "gpt-5-mini",
            displayName: "GPT-5 Mini",
          },
        ]}
        onModelSelect={onModelSelect}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /deepseek-v4-pro/i }));
    const modelSearch = screen.getByRole("searchbox", { name: "Search models" });
    expect(modelSearch).toHaveClass("rounded-md");
    expect(modelSearch).not.toHaveClass("rounded-full");
    fireEvent.change(modelSearch, {
      target: { value: "q4_k_m" },
    });

    expect(screen.getByRole("button", { name: /deepseek v4 pro/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /gpt-5 mini/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /deepseek v4 pro/i }));
    expect(onModelSelect).toHaveBeenCalledWith("lmstudio", "deepseek-v4-pro");
  });

  it("groups providers and models alphabetically and keeps one provider expanded", () => {
    const onModelSelect = vi.fn();

    render(
      <DeepSpaceComposer
        query=""
        isStreaming={false}
        availableModels={[
          {
            providerId: "openai-id",
            providerName: "OpenAI",
            providerType: "openai",
            modelName: "gpt-zeta",
            displayName: "GPT Zeta",
          },
          {
            providerId: "lmstudio-id",
            providerName: "LM Studio",
            providerType: "lmstudio",
            modelName: "local-zeta",
            displayName: "Zeta Local",
          },
          {
            providerId: "anthropic-id",
            providerName: "Anthropic",
            providerType: "anthropic",
            modelName: "claude-sonnet",
            displayName: "Claude Sonnet",
          },
          {
            providerId: "lmstudio-id",
            providerName: "LM Studio",
            providerType: "lmstudio",
            modelName: "local-alpha",
            displayName: "Alpha Local",
          },
        ]}
        onModelSelect={onModelSelect}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /select model/i }));
    const modelMenu = document.querySelector(".deepspace-model-menu");
    expect(modelMenu).toHaveClass(
      "h-[min(22rem,calc(100dvh-2rem))]",
      "w-[min(31rem,calc(100vw-2rem))]",
    );
    const fixedMenuClasses = modelMenu?.className;

    const providerHeadings = screen
      .getAllByRole("button")
      .filter((button) => button.classList.contains("deepspace-model-provider-heading"));
    expect(
      providerHeadings.map(
        (button) => button.querySelector(".deepspace-model-provider-name")?.textContent,
      ),
    ).toEqual(["Anthropic", "LM Studio", "OpenAI"]);
    expect(screen.getByRole("button", { name: /anthropic/i })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByRole("button", { name: /lm studio/i })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByRole("button", { name: /claude sonnet/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /lm studio/i }));
    expect(screen.getByRole("button", { name: /anthropic/i })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByRole("button", { name: /lm studio/i })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(modelMenu?.className).toBe(fixedMenuClasses);
    const lmStudioModels = screen.getByRole("group", { name: "LM Studio models" });
    expect(
      within(lmStudioModels)
        .getAllByRole("button")
        .map((button) => button.textContent?.trim()),
    ).toEqual(["Alpha Local", "Zeta Local"]);

    fireEvent.change(screen.getByRole("searchbox", { name: "Search models" }), {
      target: { value: "openai" },
    });
    expect(screen.getByRole("button", { name: /openai/i })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: /gpt zeta/i }));
    expect(onModelSelect).toHaveBeenCalledWith("openai-id", "gpt-zeta");
  });

  it("keeps failed output out of the composer", () => {
    render(
      <DeepSpaceComposer
        query=""
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
      />,
    );

    expect(screen.queryByText("Search the report")).not.toBeInTheDocument();
    expect(screen.queryByText("web_search failed: provider unavailable")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry prompt" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /pause queue|resume queue/i }),
    ).not.toBeInTheDocument();
  });

  it("labels queued regeneration and prevents editing its source prompt", () => {
    render(
      <DeepSpaceQueueBar
        queuedTurns={[
          {
            clientRequestId: "regenerate-1",
            regenerateMessageId: "assistant-1",
            prompt: "Regenerate the saved answer",
            status: "queued",
          },
        ]}
      />,
    );

    expect(screen.getByText("Regenerate reply: Regenerate the saved answer")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit queued message 1" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove queued message 1" })).toBeInTheDocument();
  });
});
