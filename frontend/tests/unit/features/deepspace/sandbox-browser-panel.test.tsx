import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SandboxBrowserPanel from "@/app/dashboard/deepspace/_components/SandboxBrowserPanel";
import {
  fetchBrowserSessionFrame,
  getBrowserSessionState,
  openBrowserSessionUrl,
  sendBrowserSessionInput,
} from "@/lib/api/browser-api";

vi.mock("@/lib/api/browser-api", () => ({
  closeBrowserSession: vi.fn(),
  fetchBrowserSessionFrame: vi.fn(),
  getBrowserSessionState: vi.fn(),
  openBrowserSessionUrl: vi.fn(),
  sendBrowserSessionInput: vi.fn(),
}));

const resizeObservers: ResizeObserverMock[] = [];

class ResizeObserverMock {
  private target: Element | null = null;

  constructor(private readonly callback: ResizeObserverCallback) {
    resizeObservers.push(this);
  }

  observe(target: Element) {
    this.target = target;
  }

  disconnect() {}
  unobserve() {}

  resize(width: number, height: number) {
    if (!this.target) throw new Error("ResizeObserver target was not observed.");
    this.callback(
      [
        {
          target: this.target,
          contentRect: { width, height },
        } as ResizeObserverEntry,
      ],
      this as unknown as ResizeObserver,
    );
  }
}

describe("SandboxBrowserPanel responsiveness", () => {
  beforeEach(() => {
    resizeObservers.length = 0;
    vi.mocked(getBrowserSessionState).mockResolvedValue({
      active: true,
      session_id: "session-1",
      site: "example.com",
      url: "https://example.com/",
      expires_at: null,
    });
    vi.mocked(fetchBrowserSessionFrame).mockResolvedValue({
      blob: new Blob(["frame"], { type: "image/jpeg" }),
      url: "https://example.com/",
      title: "Example",
    });
    vi.mocked(sendBrowserSessionInput).mockResolvedValue({ ok: true });
    vi.stubGlobal("ResizeObserver", ResizeObserverMock);
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn(() => "blob:browser-frame"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("coalesces a burst of wheel events into one browser input and one frame refresh", async () => {
    render(
      <SandboxBrowserPanel
        visible
        conversationId="conversation-1"
        onClose={vi.fn()}
      />,
    );

    const viewport = await screen.findByRole("img", { name: "Example" });
    await waitFor(() => expect(fetchBrowserSessionFrame).toHaveBeenCalledTimes(1));

    for (let index = 0; index < 12; index += 1) {
      fireEvent.wheel(viewport, { deltaY: 40, deltaX: 0 });
    }
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 120));
    });

    expect(sendBrowserSessionInput).toHaveBeenCalledTimes(1);
    expect(sendBrowserSessionInput).toHaveBeenCalledWith(
      { kind: "scroll", delta_x: 0, delta_y: 480 },
      { product: "deepspace", conversationId: "conversation-1" },
    );
    await waitFor(() => expect(fetchBrowserSessionFrame).toHaveBeenCalledTimes(2));
  });

  it("captures one correctly sized frame after pane resizing settles", async () => {
    render(
      <SandboxBrowserPanel
        visible
        conversationId="conversation-1"
        onClose={vi.fn()}
      />,
    );

    const viewport = await screen.findByRole("img", { name: "Example" });
    await waitFor(() => expect(fetchBrowserSessionFrame).toHaveBeenCalledTimes(1));
    const viewportBox = viewport.parentElement?.parentElement;
    if (!viewportBox) throw new Error("Browser viewport container was not rendered.");
    vi.spyOn(viewportBox, "getBoundingClientRect").mockReturnValue({
      width: 640,
      height: 720,
      top: 0,
      left: 0,
      right: 640,
      bottom: 720,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });

    const observer = resizeObservers[0];
    if (!observer) throw new Error("Browser viewport was not observed for size changes.");
    observer.resize(600, 720);
    observer.resize(620, 720);
    observer.resize(640, 720);
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 220));
    });

    expect(fetchBrowserSessionFrame).toHaveBeenCalledTimes(2);
    expect(fetchBrowserSessionFrame).toHaveBeenLastCalledWith({
      product: "deepspace",
      conversationId: "conversation-1",
      width: 640,
      height: 720,
    });
  });

  it("navigates to the browser home page through the sandbox session", async () => {
    vi.mocked(openBrowserSessionUrl).mockResolvedValue({
      active: true,
      session_id: "session-1",
      site: "openai.com",
      url: "https://openai.com/",
      expires_at: null,
    });
    render(
      <SandboxBrowserPanel
        visible
        conversationId="conversation-1"
        onClose={vi.fn()}
      />,
    );

    await screen.findByRole("img", { name: "Example" });
    fireEvent.click(screen.getByRole("button", { name: "Home" }));

    await waitFor(() =>
      expect(openBrowserSessionUrl).toHaveBeenCalledWith("https://openai.com", {
        product: "deepspace",
        conversationId: "conversation-1",
      }),
    );
  });
});
