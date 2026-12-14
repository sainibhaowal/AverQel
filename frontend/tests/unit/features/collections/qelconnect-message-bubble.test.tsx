import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ChatMessage, MessageBubble } from "@/components/ui/message-bubble";

describe("QelConnect iOS-style MessageBubble & ChatMessage", () => {
  it("renders single sent and received bubbles with proper variant classes", () => {
    const { container } = render(
      <div>
        <MessageBubble message="Hey there!" variant="received" />
        <MessageBubble message="Hi! How are you?" variant="sent" />
      </div>,
    );

    const received = screen.getByText("Hey there!").closest("[data-message-bubble]");
    const sent = screen.getByText("Hi! How are you?").closest("[data-message-bubble]");

    expect(received).toHaveAttribute("data-message-bubble", "received");
    expect(received).toHaveClass("imessage-from-them");
    expect(sent).toHaveAttribute("data-message-bubble", "sent");
    expect(sent).toHaveClass("imessage-from-me");
    expect(container.querySelectorAll(".imessage-bubble")).toHaveLength(2);
  });

  it("automatically groups consecutive messages with first/middle/last classes and timestamp", () => {
    render(
      <ChatMessage
        variant="received"
        messages={["Hey!", "How are you doing?", "Long time no see!"]}
        timestamp="10:30 AM"
      />,
    );

    const first = screen.getByText("Hey!").closest("[data-message-bubble]");
    const middle = screen.getByText("How are you doing?").closest("[data-message-bubble]");
    const last = screen.getByText("Long time no see!").closest("[data-message-bubble]");

    expect(first).toHaveClass("imessage-grouped-first");
    expect(middle).toHaveClass("imessage-grouped-middle");
    expect(last).toHaveClass("imessage-grouped-last");
    expect(screen.getByText("10:30 AM")).toBeInTheDocument();
  });
});
