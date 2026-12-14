"use client";

import {
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { Globe } from "lucide-react";

import Skeleton from "@/components/ui/Skeleton";
import { cn } from "@/lib/utils";

export interface UrlMetadata {
  title: string | null;
  description: string | null;
  favicon: string | null;
  website_name: string | null;
  website_image: string | null;
  url: string;
}

export interface LinkPreviewProps {
  href: string;
  children: ReactNode | string | null;
  className?: string;
  endpoint?: string;
}

const metadataCache = new Map<string, UrlMetadata>();
const inFlight = new Map<string, Promise<UrlMetadata>>();

export function clearLinkPreviewCache(): void {
  metadataCache.clear();
  inFlight.clear();
}

const isEmail = (str: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(str);

export const isValidHttpUrl = (str: string): boolean => {
  try {
    const url = new URL(str);
    return /^(http|https):$/.test(url.protocol);
  } catch {
    return false;
  }
};

async function fetchUrlMetadata(
  href: string,
  endpoint: string,
): Promise<UrlMetadata> {
  const cached = metadataCache.get(href);
  if (cached) return cached;

  const existing = inFlight.get(href);
  if (existing) return existing;

  const promise = (async () => {
    const apiUrl = `${endpoint}${endpoint.includes("?") ? "&" : "?"}url=${encodeURIComponent(href)}`;
    const response = await fetch(apiUrl);
    if (!response.ok) {
      throw new Error(`Failed to fetch metadata (${response.status})`);
    }

    const json = await response.json();
    const data = json?.data ?? json;
    const urlObj = new URL(href);

    const metadata: UrlMetadata = {
      title: data?.title ?? null,
      description: data?.description ?? null,
      website_image:
        typeof data?.image === "string"
          ? data.image
          : (data?.image?.url ?? data?.website_image ?? null),
      favicon:
        typeof data?.logo === "string"
          ? data.logo
          : (data?.logo?.url ??
            data?.favicon ??
            `${urlObj.origin}/favicon.ico`),
      website_name: data?.publisher ?? data?.website_name ?? urlObj.hostname,
      url: href,
    };

    metadataCache.set(href, metadata);
    return metadata;
  })();

  inFlight.set(href, promise);
  try {
    return await promise;
  } finally {
    inFlight.delete(href);
  }
}

export function LinkPreview({
  href,
  children,
  className = "cursor-pointer rounded-sm bg-primary/15 px-1 text-sm font-medium text-primary underline decoration-primary/35 underline-offset-4 transition-colors hover:bg-primary/25",
  endpoint = "https://api.microlink.io",
}: LinkPreviewProps) {
  const elementRef = useRef<HTMLAnchorElement>(null);
  const closeTimerRef = useRef<number | null>(null);
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number } | null>(null);
  const [isInView, setIsInView] = useState(false);
  const [validFavicon, setValidFavicon] = useState(true);
  const [validImage, setValidImage] = useState(true);
  const [metadata, setMetadata] = useState<UrlMetadata | null>(
    () => metadataCache.get(href) ?? null,
  );
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const isValidUrl =
    Boolean(href) &&
    isValidHttpUrl(href) &&
    !isEmail(href) &&
    !href.startsWith("mailto:");

  useEffect(() => {
    return () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!isInView || !isValidUrl || metadata) return;

    let isMounted = true;
    const run = async () => {
      await Promise.resolve();
      if (!isMounted) return;
      setIsLoading(true);
      setError(null);
      try {
        const data = await fetchUrlMetadata(href, endpoint);
        if (!isMounted) return;
        setMetadata(data);
      } catch (err) {
        if (!isMounted) return;
        setError(err as Error);
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    };

    void run();

    return () => {
      isMounted = false;
    };
  }, [isInView, isValidUrl, href, metadata, endpoint]);

  useEffect(() => {
    const element = elementRef.current;
    if (!element || !href) return;

    if (typeof IntersectionObserver === "undefined") {
      return;
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setIsInView(true);
          observer.unobserve(element);
        }
      },
      {
        rootMargin: "100px",
        threshold: 0.1,
      },
    );

    observer.observe(element);

    return () => {
      observer.unobserve(element);
    };
  }, [href]);

  const updatePosition = useCallback(() => {
    const el = elementRef.current;
    if (!el || typeof window === "undefined") return;

    const rect = el.getBoundingClientRect();
    const width = 300;
    const offset = 8;
    const left = Math.max(
      8,
      Math.min(window.innerWidth - width - 8, rect.left + rect.width / 2 - width / 2),
    );
    const showAbove = rect.top > 240;
    const top = showAbove ? Math.max(8, rect.top - 220 - offset) : rect.bottom + offset;
    setCoords({ top, left });
  }, []);

  const handleOpen = () => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    if (!isInView) {
      setIsInView(true);
    }
    updatePosition();
    setOpen(true);
  };

  const handleClose = () => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
    }
    closeTimerRef.current = window.setTimeout(() => {
      setOpen(false);
    }, 90);
  };

  if (!href) return null;

  const tooltipNode =
    typeof document !== "undefined" && open && coords ? (
      <div
        role="tooltip"
        data-link-preview-tooltip={href}
        onMouseEnter={handleOpen}
        onMouseLeave={handleClose}
        className={cn(
          "fixed z-50 w-[300px] max-w-[300px] rounded-2xl border p-3 shadow-xl backdrop-blur-md",
          "border-slate-900/12 bg-white/95 text-slate-900 dark:border-zinc-700 dark:bg-zinc-900/95 dark:text-white",
        )}
        style={{
          top: coords.top,
          left: coords.left,
        }}
      >
        {isLoading ? (
          <div className="flex w-full flex-col gap-2">
            <Skeleton className="aspect-video w-full rounded-lg bg-slate-200 dark:bg-zinc-800" />
            <div className="flex items-center gap-2">
              <Skeleton className="size-5 rounded-full bg-slate-200 dark:bg-zinc-800" />
              <Skeleton className="h-4 w-32 rounded bg-slate-200 dark:bg-zinc-800" />
            </div>
            <Skeleton className="h-4 w-full rounded bg-slate-200 dark:bg-zinc-800" />
            <Skeleton className="h-3 w-3/4 rounded bg-slate-200 dark:bg-zinc-800" />
          </div>
        ) : error || !isValidUrl ? (
          <div className="flex items-center gap-2 p-2 text-rose-500 dark:text-red-400">
            <Globe className="h-4 w-4 shrink-0" />
            <span className="text-xs font-medium">
              {!isValidUrl ? "Invalid URL" : "Failed to load preview"}
            </span>
          </div>
        ) : metadata ? (
          <div className="flex w-full flex-col gap-2">
            {metadata.website_image && validImage && (
              <div className="relative aspect-video w-full overflow-hidden rounded-lg">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={metadata.website_image}
                  alt="Website preview"
                  className="h-full w-full rounded-lg object-cover"
                  onError={() => setValidImage(false)}
                />
              </div>
            )}

            {(metadata.website_name || (metadata.favicon && validFavicon)) && (
              <div className="flex min-w-0 items-center gap-2">
                {metadata.favicon && validFavicon ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    width={20}
                    height={20}
                    alt="Favicon"
                    className="size-5 shrink-0 rounded-full object-cover"
                    src={metadata.favicon}
                    onError={() => setValidFavicon(false)}
                  />
                ) : (
                  <Globe className="h-4 w-4 shrink-0 text-slate-400 dark:text-zinc-400" />
                )}
                {metadata.website_name && (
                  <div className="truncate text-xs font-semibold">
                    {metadata.website_name}
                  </div>
                )}
              </div>
            )}

            {metadata.title && (
              <div className="line-clamp-2 break-words text-sm font-medium">
                {metadata.title}
              </div>
            )}

            {metadata.description && (
              <div className="line-clamp-3 break-words text-xs text-slate-600 dark:text-zinc-400">
                {metadata.description}
              </div>
            )}

            <div className="truncate text-[11px] text-sky-600 dark:text-sky-400">
              {href.replace(/^https?:\/\//, "")}
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-2 p-2 text-slate-500 dark:text-zinc-400">
            <Globe className="h-4 w-4 shrink-0" />
            <span className="text-xs">No preview available</span>
          </div>
        )}
      </div>
    ) : null;

  return (
    <>
      <a
        ref={elementRef}
        href={href}
        className={className}
        rel="noopener noreferrer"
        target="_blank"
        onMouseEnter={handleOpen}
        onMouseLeave={handleClose}
        onFocus={handleOpen}
        onBlur={handleClose}
      >
        {children}
      </a>
      {tooltipNode ? createPortal(tooltipNode, document.body) : null}
    </>
  );
}
