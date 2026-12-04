"use client";

import React, { createContext, useContext, useEffect, useRef, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";

type Theme = "dark" | "light";

interface ThemeContextType {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  toggleTheme: (
    origin?: { x: number; y: number } | React.MouseEvent<HTMLButtonElement>,
  ) => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

const THEME_STORAGE_KEY = "averqel-theme";
const THEME_CHANGE_EVENT = "averqel-theme-change";
export const THEME_TRANSITION_DURATION_MS = 360;
export const THEME_WAVE_DURATION_MS = 520;

function readThemeSnapshot(): Theme {
  if (typeof window === "undefined") {
    return "dark";
  }
  const savedTheme = localStorage.getItem(THEME_STORAGE_KEY);
  return savedTheme === "light" ? "light" : "dark";
}

function subscribeThemeStore(onStoreChange: () => void) {
  if (typeof window === "undefined") {
    return () => {};
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === THEME_STORAGE_KEY) {
      onStoreChange();
    }
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(THEME_CHANGE_EVENT, onStoreChange as EventListener);

  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(THEME_CHANGE_EVENT, onStoreChange as EventListener);
  };
}

function getServerThemeSnapshot(): Theme {
  return "dark";
}

function restoreInlineBackgroundColor(root: HTMLElement, backgroundColor: string | null) {
  if (backgroundColor !== null) {
    root.style.backgroundColor = backgroundColor;
  }
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const theme = useSyncExternalStore<Theme>(
    subscribeThemeStore,
    readThemeSnapshot,
    getServerThemeSnapshot,
  );

  const hasMountedThemeRef = useRef(false);
  const transitionTimeoutRef = useRef<number | null>(null);
  const viewTransitionActiveRef = useRef(false);
  const viewTransitionSequenceRef = useRef(0);
  const viewTransitionPreviousBackgroundColorRef = useRef<string | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    const isInitialThemeSync = !hasMountedThemeRef.current;
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (transitionTimeoutRef.current !== null) {
      window.clearTimeout(transitionTimeoutRef.current);
      transitionTimeoutRef.current = null;
    }

    if (!isInitialThemeSync && !prefersReducedMotion && !viewTransitionActiveRef.current) {
      root.classList.add("theme-transitioning");
      transitionTimeoutRef.current = window.setTimeout(() => {
        root.classList.remove("theme-transitioning");
        transitionTimeoutRef.current = null;
      }, THEME_TRANSITION_DURATION_MS);
    } else {
      root.classList.remove("theme-transitioning");
    }

    root.classList.toggle("dark", theme === "dark");
    root.style.colorScheme = theme;
    hasMountedThemeRef.current = true;
  }, [theme]);

  useEffect(() => {
    return () => {
      if (transitionTimeoutRef.current !== null) {
        window.clearTimeout(transitionTimeoutRef.current);
      }
      viewTransitionSequenceRef.current += 1;
      viewTransitionActiveRef.current = false;
      const root = document.documentElement;
      root.classList.remove("theme-transitioning");
      root.style.removeProperty("--theme-wave-x");
      root.style.removeProperty("--theme-wave-y");
      root.style.removeProperty("--theme-wave-radius");
      root.style.removeProperty("--theme-wave-duration");
      root.style.removeProperty("--theme-wave-old-layer");
      root.style.removeProperty("--theme-wave-new-layer");
      root.style.removeProperty("--theme-wave-old-animation");
      root.style.removeProperty("--theme-wave-new-animation");
      const previousBackgroundColor = viewTransitionPreviousBackgroundColorRef.current;
      restoreInlineBackgroundColor(root, previousBackgroundColor);
      viewTransitionPreviousBackgroundColorRef.current = null;
    };
  }, []);

  const setTheme = (nextTheme: Theme) => {
    localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
    window.dispatchEvent(new Event(THEME_CHANGE_EVENT));
  };

  const toggleTheme = (
    origin?: { x: number; y: number } | React.MouseEvent<HTMLButtonElement>,
  ) => {
    const nextTheme = theme === "dark" ? "light" : "dark";
    const root = document.documentElement;
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (prefersReducedMotion) {
      setTheme(nextTheme);
      return;
    }

    const waveOrigin = origin
      ? "x" in origin
        ? origin
        : { x: origin.clientX, y: origin.clientY }
      : undefined;

    if (document.startViewTransition) {
      const x = waveOrigin?.x ?? window.innerWidth / 2;
      const y = waveOrigin?.y ?? window.innerHeight / 2;
      const farthestCorner =
        Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y)) + 2;
      const reverseTowardButton = theme === "light";
      const transitionSequence = ++viewTransitionSequenceRef.current;
      if (viewTransitionPreviousBackgroundColorRef.current === null) {
        viewTransitionPreviousBackgroundColorRef.current = root.style.backgroundColor;
      }
      // Scrollbar gutters sit outside the root snapshot, so preserve their old
      // canvas color through the outward light reveal. On the reverse wipe the
      // gutter stays outside the shrinking light layer and should show dark.
      const previousCanvasBackground = getComputedStyle(root)
        .getPropertyValue("--background")
        .trim();
      if (previousCanvasBackground) {
        root.style.backgroundColor = previousCanvasBackground;
      }
      root.style.setProperty("--theme-wave-x", `${x}px`);
      root.style.setProperty("--theme-wave-y", `${y}px`);
      root.style.setProperty("--theme-wave-radius", `${farthestCorner}px`);
      root.style.setProperty("--theme-wave-duration", `${THEME_WAVE_DURATION_MS}ms`);
      root.style.setProperty("--theme-wave-old-layer", reverseTowardButton ? "2" : "1");
      root.style.setProperty("--theme-wave-new-layer", reverseTowardButton ? "1" : "2");
      root.style.setProperty(
        "--theme-wave-old-animation",
        reverseTowardButton ? "theme-wave-contract" : "none",
      );
      root.style.setProperty(
        "--theme-wave-new-animation",
        reverseTowardButton ? "none" : "theme-wave-expand",
      );
      viewTransitionActiveRef.current = true;

      try {
        const transition = document.startViewTransition(() => {
          flushSync(() => setTheme(nextTheme));
          if (nextTheme === "dark") {
            const nextCanvasBackground = getComputedStyle(root)
              .getPropertyValue("--background")
              .trim();
            if (nextCanvasBackground) {
              root.style.backgroundColor = nextCanvasBackground;
            }
          }
        });
        const clearWaveState = () => {
          if (transitionSequence !== viewTransitionSequenceRef.current) return;
          viewTransitionActiveRef.current = false;
          root.style.removeProperty("--theme-wave-x");
          root.style.removeProperty("--theme-wave-y");
          root.style.removeProperty("--theme-wave-radius");
          root.style.removeProperty("--theme-wave-duration");
          root.style.removeProperty("--theme-wave-old-layer");
          root.style.removeProperty("--theme-wave-new-layer");
          root.style.removeProperty("--theme-wave-old-animation");
          root.style.removeProperty("--theme-wave-new-animation");
          const previousBackgroundColor = viewTransitionPreviousBackgroundColorRef.current;
          restoreInlineBackgroundColor(root, previousBackgroundColor);
          viewTransitionPreviousBackgroundColorRef.current = null;
        };

        void transition.finished.then(clearWaveState, clearWaveState);
        return;
      } catch {
        if (transitionSequence !== viewTransitionSequenceRef.current) return;
        viewTransitionActiveRef.current = false;
        root.style.removeProperty("--theme-wave-x");
        root.style.removeProperty("--theme-wave-y");
        root.style.removeProperty("--theme-wave-radius");
        root.style.removeProperty("--theme-wave-duration");
        root.style.removeProperty("--theme-wave-old-layer");
        root.style.removeProperty("--theme-wave-new-layer");
        root.style.removeProperty("--theme-wave-old-animation");
        root.style.removeProperty("--theme-wave-new-animation");
        const previousBackgroundColor = viewTransitionPreviousBackgroundColorRef.current;
        restoreInlineBackgroundColor(root, previousBackgroundColor);
        viewTransitionPreviousBackgroundColorRef.current = null;
      }
    }

    setTheme(nextTheme);
  };

  return (
    <ThemeContext.Provider value={{ theme, setTheme, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const context = useContext(ThemeContext);
  if (context === undefined) {
    throw new Error("useTheme must be used within a ThemeProvider");
  }
  return context;
}
