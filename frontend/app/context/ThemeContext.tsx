"use client";

import React, { createContext, useContext, useEffect, useRef, useSyncExternalStore } from "react";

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
export const THEME_WAVE_DURATION_MS = 780;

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

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const theme = useSyncExternalStore<Theme>(
    subscribeThemeStore,
    readThemeSnapshot,
    getServerThemeSnapshot,
  );

  const hasMountedThemeRef = useRef(false);
  const transitionTimeoutRef = useRef<number | null>(null);
  const waveTimeoutRef = useRef<number | null>(null);
  const themeWaveSequenceRef = useRef(0);

  useEffect(() => {
    const root = document.documentElement;
    const isInitialThemeSync = !hasMountedThemeRef.current;
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (transitionTimeoutRef.current !== null) {
      window.clearTimeout(transitionTimeoutRef.current);
      transitionTimeoutRef.current = null;
    }

    if (!isInitialThemeSync && !prefersReducedMotion) {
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
      if (waveTimeoutRef.current !== null) {
        window.clearTimeout(waveTimeoutRef.current);
      }
      const root = document.documentElement;
      root.classList.remove("theme-transitioning", "theme-wave-transition");
      root.style.removeProperty("--theme-wave-x");
      root.style.removeProperty("--theme-wave-y");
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

    if (transitionTimeoutRef.current !== null) {
      window.clearTimeout(transitionTimeoutRef.current);
      transitionTimeoutRef.current = null;
    }
    if (waveTimeoutRef.current !== null) {
      window.clearTimeout(waveTimeoutRef.current);
      waveTimeoutRef.current = null;
    }
    const waveOrigin = origin
      ? "x" in origin
        ? origin
        : { x: origin.clientX, y: origin.clientY }
      : undefined;
    root.classList.remove("theme-transitioning");
    root.style.setProperty("--theme-wave-x", `${waveOrigin?.x ?? window.innerWidth / 2}px`);
    root.style.setProperty("--theme-wave-y", `${waveOrigin?.y ?? window.innerHeight / 2}px`);
    root.classList.add("theme-wave-transition");

    const waveSequence = ++themeWaveSequenceRef.current;
    const clearWaveState = () => {
      if (themeWaveSequenceRef.current !== waveSequence) return;
      root.classList.remove("theme-wave-transition");
      root.style.removeProperty("--theme-wave-x");
      root.style.removeProperty("--theme-wave-y");
      waveTimeoutRef.current = null;
    };
    setTheme(nextTheme);
    waveTimeoutRef.current = window.setTimeout(clearWaveState, THEME_WAVE_DURATION_MS);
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
