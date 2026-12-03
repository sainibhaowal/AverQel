import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  THEME_TRANSITION_DURATION_MS,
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

describe("ThemeProvider", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    document.documentElement.classList.remove(
      "dark",
      "theme-transitioning",
      "theme-wave-transition",
    );
    document.documentElement.style.colorScheme = "";
    document.documentElement.style.removeProperty("--theme-wave-x");
    document.documentElement.style.removeProperty("--theme-wave-y");
  });

  afterEach(() => {
    cleanup();
    vi.runOnlyPendingTimers();
    vi.useRealTimers();
    localStorage.clear();
    document.documentElement.classList.remove(
      "dark",
      "theme-transitioning",
      "theme-wave-transition",
    );
    document.documentElement.style.colorScheme = "";
    document.documentElement.style.removeProperty("--theme-wave-x");
    document.documentElement.style.removeProperty("--theme-wave-y");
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

  it("crossfades the theme with a contained wave that clears on schedule", () => {
    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }));

    expect(screen.getByTestId("theme-value")).toHaveTextContent("light");
    expect(document.documentElement).not.toHaveClass("dark");
    expect(document.documentElement).toHaveClass("theme-transitioning");
    expect(document.documentElement).toHaveClass("theme-wave-transition");
    expect(document.documentElement.style.colorScheme).toBe("light");
    expect(localStorage.getItem("averqel-theme")).toBe("light");

    act(() => {
      vi.advanceTimersByTime(THEME_TRANSITION_DURATION_MS);
    });

    expect(document.documentElement).not.toHaveClass("theme-transitioning");
    expect(document.documentElement).toHaveClass("theme-wave-transition");

    act(() => {
      vi.advanceTimersByTime(THEME_WAVE_DURATION_MS - THEME_TRANSITION_DURATION_MS);
    });

    expect(document.documentElement).not.toHaveClass("theme-wave-transition");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-x")).toBe("");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-y")).toBe("");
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
    expect(document.documentElement).not.toHaveClass("theme-wave-transition");
    matchMediaMock.mockRestore();
  });
});
