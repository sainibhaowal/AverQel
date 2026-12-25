"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent as ReactMouseEvent,
  type WheelEvent as ReactWheelEvent,
} from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ChevronLeft,
  ChevronRight,
  CornerDownLeft,
  ExternalLink,
  Eye,
  EyeOff,
  Globe,
  House,
  Link2,
  Maximize2,
  Minimize2,
  PanelRightClose,
  Plus,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  closeBrowserSession,
  fetchBrowserSessionFrame,
  getBrowserSessionState,
  openBrowserSessionUrl,
  sendBrowserSessionInput,
  type BrowserSessionState,
} from "@/lib/api/browser-api";

interface SandboxBrowserPanelProps {
  visible: boolean;
  conversationId: string | null;
  onClose: () => void;
  /** Shared backend session scope. Defaults to DeepSpace; Aevora passes "aevora". */
  product?: "deepspace" | "aevora";
  /** When true, omit the panel's own tab strip (host pane already provides tabs). */
  embedded?: boolean;
}

const START_SHORTCUTS = [
  { label: "OpenAI", url: "https://openai.com", hint: "openai.com" },
  { label: "GitHub", url: "https://github.com", hint: "github.com" },
  { label: "Wikipedia", url: "https://en.wikipedia.org", hint: "wikipedia.org" },
  { label: "Hacker News", url: "https://news.ycombinator.com", hint: "news.ycombinator.com" },
];
const HOME_URL = START_SHORTCUTS[0].url;

const GRID_CELLS = Array.from({ length: 16 }, (_, index) => {
  const row = Math.floor(index / 4);
  const col = index % 4;
  return { index, delayMs: (row + col) * 75 };
});

function GridLoader4x4({
  size = 14,
  className = "",
}: {
  size?: number;
  className?: string;
}) {
  return (
    <span
      role="status"
      aria-label="Loading"
      className={`inline-grid shrink-0 grid-cols-4 grid-rows-4 gap-[1.5px] ${className}`}
      style={{ width: size, height: size }}
    >
      {GRID_CELLS.map((cell) => (
        <span
          key={cell.index}
          className="averqel-grid4x4-cell rounded-[0.5px] bg-current"
          style={{ animationDelay: `${cell.delayMs}ms` }}
        />
      ))}
    </span>
  );
}

/**
 * Right-side isolated Sandbox Browser panel modeled after
 * deepseek-harness `ui-sidebar-browser` (`BrowserBody.tsx` / `Browser.module.css`),
 * backed by AverQel's shared headless Playwright worker session.
 */
export default function SandboxBrowserPanel({
  visible,
  conversationId,
  onClose,
  product = "deepspace",
  embedded = false,
}: SandboxBrowserPanelProps) {
  const [session, setSession] = useState<BrowserSessionState | null>(null);
  const [urlInput, setUrlInput] = useState("");
  const [typeInput, setTypeInput] = useState("");
  const [maskInput, setMaskInput] = useState(false);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  const [pageTitle, setPageTitle] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const objectUrlRef = useRef<string | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const viewportBoxRef = useRef<HTMLDivElement | null>(null);
  const addressRef = useRef<HTMLInputElement | null>(null);
  const frameRequestInFlightRef = useRef(false);
  const frameRefreshQueuedRef = useRef(false);
  const viewportResizingRef = useRef(false);
  const viewportResizeTimerRef = useRef<number | null>(null);
  const refreshFrameRef = useRef<() => Promise<void>>(async () => {});
  const pendingWheelRef = useRef({ deltaX: 0, deltaY: 0 });
  const wheelRequestInFlightRef = useRef(false);
  const wheelTimerRef = useRef<number | null>(null);
  const flushWheelRef = useRef<() => Promise<void>>(async () => {});

  const revokeFrameUrl = useCallback(() => {
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
  }, []);

  const refreshFrame = useCallback(async () => {
    if (viewportResizingRef.current || frameRequestInFlightRef.current) {
      frameRefreshQueuedRef.current = true;
      return;
    }
    frameRequestInFlightRef.current = true;
    try {
      const box = viewportBoxRef.current?.getBoundingClientRect();
      const width = box && box.width > 0 ? Math.max(360, Math.round(box.width)) : undefined;
      const height = box && box.height > 0 ? Math.max(360, Math.round(box.height)) : undefined;
      const frame = await fetchBrowserSessionFrame({
        product,
        conversationId,
        width,
        height,
      });
      const nextObjectUrl = URL.createObjectURL(frame.blob);
      revokeFrameUrl();
      objectUrlRef.current = nextObjectUrl;
      setFrameUrl(nextObjectUrl);
      if (frame.url) {
        setUrlInput((current) => (current === frame.url ? current : frame.url));
      }
      if (frame.title) {
        setPageTitle((current) => (current === frame.title ? current : frame.title));
      }
      setError(null);
    } catch {
      // A missed screenshot is transient; keep the live session and last frame
      // visible so the next refresh can recover without restarting the browser.
      setError("Browser preview is temporarily delayed. Retrying…");
    } finally {
      frameRequestInFlightRef.current = false;
      if (frameRefreshQueuedRef.current && !viewportResizingRef.current) {
        frameRefreshQueuedRef.current = false;
        window.setTimeout(() => void refreshFrameRef.current(), 50);
      }
    }
  }, [conversationId, product, revokeFrameUrl]);

  useEffect(() => {
    refreshFrameRef.current = refreshFrame;
  }, [refreshFrame]);

  const loadState = useCallback(async () => {
    try {
      const state = await getBrowserSessionState({
        product,
        conversationId,
      });
      setSession(state);
      if (state.active && state.url) {
        setUrlInput((current) => current || state.url || "");
      }
      if (state.active) {
        await refreshFrame();
      } else {
        revokeFrameUrl();
        setFrameUrl(null);
      }
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Unable to reach sandbox browser.",
      );
    }
  }, [conversationId, product, refreshFrame, revokeFrameUrl]);

  useEffect(() => {
    if (!visible) return;
    const timer = window.setTimeout(() => {
      void loadState();
    }, 0);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, conversationId]);

  useEffect(() => {
    if (!visible || !session?.active) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void refreshFrame();
      }
    }, 1800);
    return () => window.clearInterval(timer);
  }, [visible, session?.active, refreshFrame]);

  useEffect(() => {
    if (!visible || !session?.active || !viewportBoxRef.current) return;
    if (typeof ResizeObserver === "undefined") return;
    const viewport = viewportBoxRef.current;
    let previousSize: { width: number; height: number } | null = null;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const width = Math.round(entry.contentRect.width);
      const height = Math.round(entry.contentRect.height);
      if (previousSize?.width === width && previousSize.height === height) return;
      previousSize = { width, height };
      if (viewportResizeTimerRef.current !== null) {
        window.clearTimeout(viewportResizeTimerRef.current);
      }
      viewportResizingRef.current = true;
      viewportResizeTimerRef.current = window.setTimeout(() => {
        viewportResizeTimerRef.current = null;
        viewportResizingRef.current = false;
        frameRefreshQueuedRef.current = false;
        void refreshFrameRef.current();
      }, 180);
    });
    observer.observe(viewport);
    return () => {
      observer.disconnect();
      if (viewportResizeTimerRef.current !== null) {
        window.clearTimeout(viewportResizeTimerRef.current);
        viewportResizeTimerRef.current = null;
      }
      viewportResizingRef.current = false;
    };
  }, [visible, session?.active]);

  useEffect(() => {
    return () => revokeFrameUrl();
  }, [revokeFrameUrl]);

  useEffect(
    () => () => {
      if (wheelTimerRef.current !== null) {
        window.clearTimeout(wheelTimerRef.current);
        wheelTimerRef.current = null;
      }
    },
    [],
  );

  const handleOpenUrl = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      const opened = await openBrowserSessionUrl(trimmed, {
        product,
        conversationId,
      });
      setSession(opened);
      setUrlInput(opened.url || trimmed);
      setPageTitle(opened.title || opened.site || "");
      void refreshFrame();
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Unable to open URL in sandbox browser.",
      );
    } finally {
      setLoading(false);
    }
  };

  const handleUrlSubmit = (event: FormEvent) => {
    event.preventDefault();
    void handleOpenUrl(urlInput);
  };

  const handleViewportClick = async (event: ReactMouseEvent<HTMLImageElement>) => {
    if (!imgRef.current || !session?.active || busy) return;
    const rect = imgRef.current.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const x = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height));
    setBusy(true);
    try {
      const res = await sendBrowserSessionInput(
        { kind: "click", x, y },
        { product, conversationId },
      );
      if (res.url) setUrlInput(res.url);
      if (res.title) setPageTitle(res.title);
      void refreshFrame();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Click failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleViewportWheel = (event: ReactWheelEvent<HTMLImageElement>) => {
    if (!session?.active) return;
    pendingWheelRef.current.deltaX = Math.max(
      -2000,
      Math.min(2000, pendingWheelRef.current.deltaX + event.deltaX),
    );
    pendingWheelRef.current.deltaY = Math.max(
      -2000,
      Math.min(2000, pendingWheelRef.current.deltaY + event.deltaY),
    );
    if (wheelTimerRef.current === null && !wheelRequestInFlightRef.current) {
      wheelTimerRef.current = window.setTimeout(() => {
        wheelTimerRef.current = null;
        void flushWheelRef.current();
      }, 70);
    }
  };

  const flushWheel = useCallback(async () => {
    if (wheelTimerRef.current !== null) {
      window.clearTimeout(wheelTimerRef.current);
      wheelTimerRef.current = null;
    }
    if (!session?.active || wheelRequestInFlightRef.current) return;
    const { deltaX, deltaY } = pendingWheelRef.current;
    if (deltaX === 0 && deltaY === 0) return;
    pendingWheelRef.current = { deltaX: 0, deltaY: 0 };
    wheelRequestInFlightRef.current = true;
    try {
      await sendBrowserSessionInput(
        { kind: "scroll", delta_x: deltaX, delta_y: deltaY },
        { product, conversationId },
      );
      void refreshFrame();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Scroll failed.");
    } finally {
      wheelRequestInFlightRef.current = false;
      const pending = pendingWheelRef.current;
      if ((pending.deltaX !== 0 || pending.deltaY !== 0) && wheelTimerRef.current === null) {
        wheelTimerRef.current = window.setTimeout(() => {
          wheelTimerRef.current = null;
          void flushWheelRef.current();
        }, 70);
      }
    }
  }, [conversationId, product, refreshFrame, session?.active]);

  useEffect(() => {
    flushWheelRef.current = flushWheel;
  }, [flushWheel]);

  const handleNavAction = async (kind: "back" | "forward" | "reload") => {
    if (!session?.active || busy) return;
    setBusy(true);
    try {
      const res = await sendBrowserSessionInput(
        { kind },
        { product, conversationId },
      );
      if (res.url) setUrlInput(res.url);
      if (res.title) setPageTitle(res.title);
      void refreshFrame();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Navigation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSendText = async (event?: FormEvent) => {
    if (event) event.preventDefault();
    if (!session?.active || !typeInput || busy) return;
    const value = typeInput;
    setTypeInput("");
    setBusy(true);
    try {
      await sendBrowserSessionInput(
        { kind: "type", text: value },
        { product, conversationId },
      );
      void refreshFrame();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to send text.");
    } finally {
      setBusy(false);
    }
  };

  const handlePressKey = async (key: "Enter" | "Tab" | "Backspace" | "Escape") => {
    if (!session?.active || busy) return;
    setBusy(true);
    try {
      await sendBrowserSessionInput(
        { kind: "key", key },
        { product, conversationId },
      );
      void refreshFrame();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Key press failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleCloseTab = async () => {
    setBusy(true);
    try {
      await closeBrowserSession({ product, conversationId });
      setSession((prev) => (prev ? { ...prev, active: false, site: null, url: null } : null));
      revokeFrameUrl();
      setFrameUrl(null);
      setPageTitle("");
      setUrlInput("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to close browser session.");
    } finally {
      setBusy(false);
    }
  };

  const externalUrl =
    session?.active && session.url && /^https:\/\//i.test(session.url)
      ? session.url
      : undefined;

  const containerClass = expanded
    ? "bg-surface-0 border-border fixed inset-3 z-[80] flex flex-col overflow-hidden rounded-xl border shadow-2xl"
    : "bg-surface-0 flex h-full min-h-0 flex-1 flex-col overflow-hidden";

  return (
    <motion.div className={containerClass}>
      {/* Tab strip (38px, matching ui-sidebar right pane header) */}
      {embedded ? null : (
      <div className="border-border/60 bg-surface-0 flex h-[38px] shrink-0 items-center justify-between gap-1.5 border-b px-2">
        <div className="flex min-w-0 items-center gap-1">
          <div className="border-border/70 bg-muted/45 text-foreground flex h-[28px] max-w-[14rem] min-w-0 items-center gap-1.5 rounded-md border px-2.5 text-[12px] font-medium">
            <Globe
              size={13}
              className={
                session?.active
                  ? "shrink-0 text-emerald-600 dark:text-emerald-400"
                  : "text-muted-foreground shrink-0"
              }
            />
            <span className="truncate">
              {session?.active ? pageTitle || session.site || "Browser" : "Browser"}
            </span>
            {session?.active ? (
              <button
                type="button"
                onClick={() => void handleCloseTab()}
                disabled={busy}
                className="text-muted-foreground hover:text-foreground ml-0.5 shrink-0 rounded p-0.5 transition-colors"
                title="Close tab"
                aria-label="Close browser tab"
              >
                <X size={12} />
              </button>
            ) : null}
          </div>
          <button
            type="button"
            onClick={() => {
              setUrlInput("");
              addressRef.current?.focus();
            }}
            className="text-muted-foreground hover:bg-muted hover:text-foreground flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md transition-colors"
            title="New address"
            aria-label="Enter new address"
          >
            <Plus size={14} />
          </button>
        </div>

        <div className="flex shrink-0 items-center gap-0.5">
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="text-muted-foreground hover:bg-muted hover:text-foreground flex h-[28px] w-[28px] items-center justify-center rounded-md transition-colors"
            title={expanded ? "Restore panel size" : "Expand browser"}
            aria-label={expanded ? "Restore panel size" : "Expand browser"}
          >
            {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
          <button
            type="button"
            onClick={() => {
              // While expanded, collapsing only restores the docked panel;
              // it must not also hide the whole right sidebar.
              if (expanded) {
                setExpanded(false);
                return;
              }
              onClose();
            }}
            className="text-muted-foreground hover:bg-muted hover:text-foreground flex h-[28px] w-[28px] items-center justify-center rounded-md transition-colors"
            title={expanded ? "Collapse to panel" : "Hide right sidebar"}
            aria-label={expanded ? "Collapse to panel" : "Hide right sidebar"}
          >
            <PanelRightClose size={14} />
          </button>
        </div>
      </div>
      )}

      {/* Compact 38px Browser toolbar (matching ui-sidebar-browser Browser.module.css) */}
      <form
        onSubmit={handleUrlSubmit}
        className="border-border/60 bg-surface-0 flex h-[38px] shrink-0 items-center gap-1 border-b px-1.5"
      >
        <button
          type="button"
          onClick={() => void handleNavAction("back")}
          disabled={!session?.active || busy}
          className="text-muted-foreground hover:bg-muted hover:text-foreground disabled:text-muted-foreground/35 flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md transition-colors disabled:pointer-events-none"
          title="Back"
          aria-label="Back"
        >
          <ChevronLeft size={15} />
        </button>
        <button
          type="button"
          onClick={() => void handleNavAction("forward")}
          disabled={!session?.active || busy}
          className="text-muted-foreground hover:bg-muted hover:text-foreground disabled:text-muted-foreground/35 flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md transition-colors disabled:pointer-events-none"
          title="Forward"
          aria-label="Forward"
        >
          <ChevronRight size={15} />
        </button>
        <button
          type="button"
          onClick={() => void handleNavAction("reload")}
          disabled={!session?.active || busy}
          className="text-muted-foreground hover:bg-muted hover:text-foreground disabled:text-muted-foreground/35 flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md transition-colors disabled:pointer-events-none"
          title="Reload"
          aria-label="Reload"
        >
          {loading || busy ? <GridLoader4x4 size={13} /> : <RefreshCw size={13} />}
        </button>
        <button
          type="button"
          onClick={() => void handleOpenUrl(HOME_URL)}
          disabled={loading || busy}
          className="text-muted-foreground hover:bg-muted hover:text-foreground disabled:text-muted-foreground/35 flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md transition-colors disabled:pointer-events-none"
          title="Home"
          aria-label="Home"
        >
          <House size={14} />
        </button>

        <div className="group border-border/70 bg-muted/40 focus-within:border-primary/60 relative flex h-[28px] min-w-0 flex-1 items-center rounded-md border px-2 transition-colors">
          <input
            ref={addressRef}
            type="text"
            value={urlInput}
            onChange={(event) => setUrlInput(event.target.value)}
            placeholder="Enter an HTTPS address"
            aria-label="Enter an HTTPS address"
            spellCheck={false}
            className="search-shell-input text-foreground placeholder:text-muted-foreground/75 h-full min-w-0 flex-1 bg-transparent pr-6 text-[12px]"
          />
          <button
            type="submit"
            disabled={loading}
            className="text-muted-foreground hover:text-foreground absolute right-0.5 flex h-[24px] w-[24px] items-center justify-center rounded transition-opacity"
            title="Go"
            aria-label="Go"
          >
            {loading ? <GridLoader4x4 size={12} /> : <Link2 size={13} />}
          </button>
        </div>

        <button
          type="button"
          disabled={!externalUrl}
          onClick={
            externalUrl
              ? () => window.open(externalUrl, "_blank", "noopener,noreferrer")
              : undefined
          }
          className="text-muted-foreground hover:bg-muted hover:text-foreground disabled:text-muted-foreground/35 flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md transition-colors disabled:pointer-events-none"
          title="Open in system browser"
          aria-label="Open in system browser"
        >
          <ExternalLink size={13} />
        </button>
        <span
          className="flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-md text-emerald-600 dark:text-emerald-400"
          title="Isolated Docker sandbox active (HTTPS only via Squid egress proxy)"
          aria-label="Sandbox active"
        >
          <ShieldCheck size={15} />
        </span>
      </form>

      <AnimatePresence>
        {error ? (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            role="alert"
            className="shrink-0 bg-rose-500/10 px-3 py-1.5 text-[11px] text-rose-700 dark:text-rose-200"
          >
            {error}
          </motion.div>
        ) : null}
      </AnimatePresence>

      {/* Main full-bleed viewport / Start screen */}
      <div ref={viewportBoxRef} className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
        {session?.active && frameUrl ? (
          <div className="bg-surface-0 relative min-h-0 flex-1 overflow-hidden">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              ref={imgRef}
              src={frameUrl}
              alt={pageTitle || session.site || "Sandbox browser view"}
              onClick={(event) => void handleViewportClick(event)}
              onWheel={handleViewportWheel}
              className="block h-full w-full cursor-pointer object-fill select-none"
              draggable={false}
            />
            {loading ? (
              <div className="bg-surface-0/60 absolute inset-0 flex items-center justify-center backdrop-blur-[1px]">
                <GridLoader4x4 size={24} className="text-primary" />
              </div>
            ) : null}
          </div>
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center gap-6 px-6 py-10">
            <div className="text-muted-foreground text-center text-[13px]">
              Enter an HTTPS address to start browsing
            </div>
            <div className="grid w-full max-w-sm grid-cols-1 gap-2">
              {START_SHORTCUTS.map((item) => (
                <button
                  key={item.url}
                  type="button"
                  onClick={() => void handleOpenUrl(item.url)}
                  disabled={loading}
                  className="border-border/70 bg-muted/25 hover:bg-muted/60 flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-left transition-colors disabled:opacity-50"
                >
                  <span className="flex items-center gap-2.5">
                    <Globe size={15} className="text-muted-foreground shrink-0" />
                    <span className="flex flex-col">
                      <span className="text-foreground text-[13px] font-medium leading-tight">
                        {item.label}
                      </span>
                      <span className="text-muted-foreground text-[11px] leading-tight">
                        {item.hint}
                      </span>
                    </span>
                  </span>
                  <ExternalLink size={12} className="text-muted-foreground/60 shrink-0" />
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Compact typing / password bar when active */}
      {session?.active ? (
        <form
          onSubmit={(event) => void handleSendText(event)}
          className="border-border/60 bg-surface-0 flex shrink-0 items-center gap-1 border-t px-1.5 py-1.5"
        >
          <div className="border-border/70 bg-muted/40 flex h-[28px] min-w-0 flex-1 items-center gap-1 rounded-md border px-2">
            <input
              type={maskInput ? "password" : "text"}
              value={typeInput}
              onChange={(event) => setTypeInput(event.target.value)}
              placeholder="Click a field above, then type here…"
              className="search-shell-input text-foreground placeholder:text-muted-foreground/75 min-w-0 flex-1 bg-transparent text-[12px]"
            />
            <button
              type="button"
              onClick={() => setMaskInput((prev) => !prev)}
              className="text-muted-foreground hover:text-foreground shrink-0 p-0.5"
              title={maskInput ? "Show text" : "Mask as password"}
              aria-label={maskInput ? "Show typed text" : "Mask typed text"}
            >
              {maskInput ? <EyeOff size={12} /> : <Eye size={12} />}
            </button>
          </div>
          <button
            type="submit"
            disabled={busy || !typeInput}
            className="bg-primary text-primary-foreground hover:bg-primary/90 flex h-[28px] shrink-0 items-center gap-1 rounded-md px-2 text-[11px] font-medium disabled:opacity-40"
            title="Type into focused element"
          >
            <CornerDownLeft size={11} />
            Type
          </button>
          <button
            type="button"
            onClick={() => void handlePressKey("Enter")}
            disabled={busy}
            className="border-border/70 bg-muted/30 hover:bg-muted h-[28px] shrink-0 rounded-md border px-2 text-[11px] font-medium disabled:opacity-40"
          >
            Enter
          </button>
          <button
            type="button"
            onClick={() => void handlePressKey("Tab")}
            disabled={busy}
            className="border-border/70 bg-muted/30 hover:bg-muted h-[28px] shrink-0 rounded-md border px-2 text-[11px] font-medium disabled:opacity-40"
          >
            Tab
          </button>
        </form>
      ) : null}
    </motion.div>
  );
}
