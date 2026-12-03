import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  THEME_WAVE_DURATION_MS,
  ThemeProvider,
  useTheme,
} from "@/app/context/ThemeContext";

function ThemeHarness() {
  const { theme, toggleTheme } = useTheme();

  return (
    <>
      <output data-testid="theme-value">{theme}</output>
      <button onClick={toggleTheme}>Toggle theme</button>
    </>
  );
}

const startViewTransitionDescriptor = Object.getOwnPropertyDescriptor(
  document,
  "startViewTransition",
);
const animateDescriptor = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "animate");

function restoreViewTransitionMocks() {
  if (startViewTransitionDescriptor) {
    Object.defineProperty(document, "startViewTransition", startViewTransitionDescriptor);
  } else {
    Reflect.deleteProperty(document, "startViewTransition");
  }

  if (animateDescriptor) {
    Object.defineProperty(HTMLElement.prototype, "animate", animateDescriptor);
  } else {
    Reflect.deleteProperty(HTMLElement.prototype, "animate");
  }
}

describe("ThemeProvider", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    document.documentElement.classList.remove(
      "dark",
      "theme-transitioning",
    );
    document.documentElement.style.colorScheme = "";
    document.documentElement.style.removeProperty("--theme-wave-old-layer");
    document.documentElement.style.removeProperty("--theme-wave-new-layer");
  });

  afterEach(() => {
    cleanup();
    vi.runOnlyPendingTimers();
    vi.useRealTimers();
    restoreViewTransitionMocks();
    localStorage.clear();
    document.documentElement.classList.remove(
      "dark",
      "theme-transitioning",
    );
    document.documentElement.style.colorScheme = "";
    document.documentElement.style.removeProperty("--theme-wave-old-layer");
    document.documentElement.style.removeProperty("--theme-wave-new-layer");
  });

  it("applies the initial theme without animating the first render", () => {
    localStorage.setItem("averqel-theme", "light");

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    expect(screen.getByTestId("theme-value")).toHaveTextContent("light");
    expect(document.documentElement).not.toHaveClass("dark");
    expect(document.documentElement).not.toHaveClass("theme-transitioning");
    expect(document.documentElement.style.colorScheme).toBe("light");
  });

  it("wipes light mode outward and contracts back to the button for dark mode", async () => {
    const finishedTransitions: Array<() => void> = [];
    const startViewTransition = vi.fn((update: () => void) => {
      update();
      return {
        ready: Promise.resolve(),
        finished: new Promise<void>((resolve) => finishedTransitions.push(resolve)),
      } as ViewTransition;
    });
    const animate = vi.fn();
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: startViewTransition,
    });
    Object.defineProperty(HTMLElement.prototype, "animate", {
      configurable: true,
      value: animate,
    });

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    const toggle = screen.getByRole("button", { name: "Toggle theme" });
    await act(async () => {
      fireEvent.click(toggle, { clientX: 48, clientY: 32 });
      await Promise.resolve();
    });

    expect(screen.getByTestId("theme-value")).toHaveTextContent("light");
    expect(document.documentElement).not.toHaveClass("dark");
    expect(document.documentElement).not.toHaveClass("theme-transitioning");
    expect(document.documentElement.style.colorScheme).toBe("light");
    expect(localStorage.getItem("averqel-theme")).toBe("light");
    expect(startViewTransition).toHaveBeenCalledTimes(1);
    expect(animate).toHaveBeenCalledTimes(1);
    expect(animate.mock.calls[0][0].clipPath).toEqual([
      "circle(0px at 48px 32px)",
      expect.stringMatching(/^circle\([\d.]+px at 48px 32px\)$/),
    ]);
    expect(animate.mock.calls[0][1]).toMatchObject({
      duration: THEME_WAVE_DURATION_MS,
      pseudoElement: "::view-transition-new(root)",
    });

    await act(async () => {
      fireEvent.click(toggle, { clientX: 48, clientY: 32 });
      await Promise.resolve();
    });

    expect(screen.getByTestId("theme-value")).toHaveTextContent("dark");
    expect(document.documentElement).toHaveClass("dark");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-layer")).toBe("2");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-layer")).toBe("1");
    expect(animate).toHaveBeenCalledTimes(2);
    expect(animate.mock.calls[1][0].clipPath).toEqual([
      expect.stringMatching(/^circle\([\d.]+px at 48px 32px\)$/),
      "circle(0px at 48px 32px)",
    ]);
    expect(animate.mock.calls[1][1]).toMatchObject({
      duration: THEME_WAVE_DURATION_MS,
      pseudoElement: "::view-transition-old(root)",
    });

    await act(async () => {
      finishedTransitions.forEach((finish) => finish());
      await Promise.resolve();
    });
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-layer")).toBe("");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-layer")).toBe("");
  });

  it("skips the transition when reduced motion is preferred", () => {
    const matchMediaMock = vi.spyOn(window, "matchMedia").mockImplementation(
      (query) =>
        ({
          matches: query === "(prefers-reduced-motion: reduce)",
          media: query,
          onchange: null,
          addListener: () => {},
          removeListener: () => {},
          addEventListener: () => {},
          removeEventListener: () => {},
          dispatchEvent: () => false,
        }) as MediaQueryList,
    );

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }));

    expect(screen.getByTestId("theme-value")).toHaveTextContent("light");
    expect(document.documentElement).not.toHaveClass("theme-transitioning");
    matchMediaMock.mockRestore();
  });
});
