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

function restoreViewTransitionMocks() {
  if (startViewTransitionDescriptor) {
    Object.defineProperty(document, "startViewTransition", startViewTransitionDescriptor);
  } else {
    Reflect.deleteProperty(document, "startViewTransition");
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
    document.documentElement.style.removeProperty("--background");
    document.documentElement.style.removeProperty("background-color");
    document.documentElement.style.removeProperty("--theme-wave-x");
    document.documentElement.style.removeProperty("--theme-wave-y");
    document.documentElement.style.removeProperty("--theme-wave-radius");
    document.documentElement.style.removeProperty("--theme-wave-duration");
    document.documentElement.style.removeProperty("--theme-wave-old-layer");
    document.documentElement.style.removeProperty("--theme-wave-new-layer");
    document.documentElement.style.removeProperty("--theme-wave-old-animation");
    document.documentElement.style.removeProperty("--theme-wave-new-animation");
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
    document.documentElement.style.removeProperty("--background");
    document.documentElement.style.removeProperty("background-color");
    document.documentElement.style.removeProperty("--theme-wave-x");
    document.documentElement.style.removeProperty("--theme-wave-y");
    document.documentElement.style.removeProperty("--theme-wave-radius");
    document.documentElement.style.removeProperty("--theme-wave-duration");
    document.documentElement.style.removeProperty("--theme-wave-old-layer");
    document.documentElement.style.removeProperty("--theme-wave-new-layer");
    document.documentElement.style.removeProperty("--theme-wave-old-animation");
    document.documentElement.style.removeProperty("--theme-wave-new-animation");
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
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: startViewTransition,
    });

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    const toggle = screen.getByRole("button", { name: "Toggle theme" });
    document.documentElement.style.setProperty("--background", "#0b0f0c");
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
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-layer")).toBe("2");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-layer")).toBe("1");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-animation")).toBe(
      "theme-wave-expand",
    );
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-animation")).toBe(
      "none",
    );
    expect(document.documentElement.style.getPropertyValue("--theme-wave-x")).toBe("48px");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-y")).toBe("32px");
    expect(
      Number.parseFloat(document.documentElement.style.getPropertyValue("--theme-wave-radius")),
    ).toBeCloseTo(
      Math.hypot(Math.max(48, window.innerWidth - 48), Math.max(32, window.innerHeight - 32)) + 2,
    );
    expect(document.documentElement.style.getPropertyValue("--theme-wave-duration")).toBe(
      `${THEME_WAVE_DURATION_MS}ms`,
    );
    expect(document.documentElement.style.backgroundColor).toBe("rgb(11, 15, 12)");

    await act(async () => {
      fireEvent.click(toggle, { clientX: 48, clientY: 32 });
      await Promise.resolve();
    });

    expect(screen.getByTestId("theme-value")).toHaveTextContent("dark");
    expect(document.documentElement).toHaveClass("dark");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-layer")).toBe("2");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-layer")).toBe("1");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-animation")).toBe(
      "theme-wave-contract",
    );
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-animation")).toBe(
      "none",
    );
    expect(document.documentElement.style.getPropertyValue("--theme-wave-x")).toBe("48px");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-y")).toBe("32px");

    await act(async () => {
      finishedTransitions.forEach((finish) => finish());
      await Promise.resolve();
    });
    expect(document.documentElement.style.getPropertyValue("--theme-wave-old-layer")).toBe("");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-layer")).toBe("");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-new-animation")).toBe("");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-radius")).toBe("");
    expect(document.documentElement.style.getPropertyValue("background-color")).toBe("");
  });

  it("restores the original canvas background if the provider unmounts mid-transition", async () => {
    const startViewTransition = vi.fn((update: () => void) => {
      update();
      return {
        ready: Promise.resolve(),
        finished: new Promise<void>(() => {}),
      } as ViewTransition;
    });
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: startViewTransition,
    });
    document.documentElement.style.backgroundColor = "rgb(5, 6, 7)";
    document.documentElement.style.setProperty("--background", "#0b0f0c");

    const { unmount } = render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }), {
        clientX: 48,
        clientY: 32,
      });
      await Promise.resolve();
    });

    expect(document.documentElement.style.backgroundColor).toBe("rgb(11, 15, 12)");
    unmount();
    expect(document.documentElement.style.backgroundColor).toBe("rgb(5, 6, 7)");
  });

  it("restores the canvas background when the browser rejects a view transition", () => {
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: vi.fn(() => {
        throw new Error("View transition is unavailable");
      }),
    });
    document.documentElement.style.setProperty("--background", "#0b0f0c");

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }));

    expect(screen.getByTestId("theme-value")).toHaveTextContent("light");
    expect(document.documentElement.style.getPropertyValue("background-color")).toBe("");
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
