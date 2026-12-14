"use client";

import {
  type FC,
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { BadgeCheck, ExternalLink } from "lucide-react";

import { cn } from "@/lib/utils";

export interface AuthorLink {
  label: string;
  href: string;
}

export interface AuthorTooltipProps {
  name: string;
  handle?: string;
  avatar?: string;
  role?: string;
  bio?: string;
  verified?: boolean;
  links?: AuthorLink[];
  children: ReactNode;
  className?: string;
}

export const AuthorTooltip: FC<AuthorTooltipProps> = ({
  name,
  handle,
  avatar,
  role,
  bio,
  verified,
  links = [],
  children,
  className,
}) => {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number } | null>(
    null,
  );
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  const updatePosition = useCallback(() => {
    const el = triggerRef.current;
    if (!el || typeof window === "undefined") return;
    const rect = el.getBoundingClientRect();
    const width = 260;
    const left = Math.max(
      8,
      Math.min(
        window.innerWidth - width - 8,
        rect.left + rect.width / 2 - width / 2,
      ),
    );
    const showAbove = rect.top > 190;
    const top = showAbove ? Math.max(8, rect.top - 160) : rect.bottom + 8;
    setCoords({ top, left });
  }, []);

  const handleOpen = () => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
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

  const tooltipNode =
    typeof document !== "undefined" && open && coords ? (
      <div
        role="tooltip"
        data-author-tooltip={handle ?? name}
        onMouseEnter={handleOpen}
        onMouseLeave={handleClose}
        className="fixed z-50 w-[260px] rounded-2xl border border-slate-900/12 bg-white/95 p-3.5 text-slate-900 shadow-xl backdrop-blur-md dark:border-white/12 dark:bg-zinc-900/95 dark:text-zinc-100"
        style={{ top: coords.top, left: coords.left }}
      >
        <div className="flex items-center gap-2.5">
          {avatar ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={avatar}
              alt={name}
              className="h-10 w-10 shrink-0 rounded-full object-cover"
            />
          ) : (
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-sky-600 text-xs font-bold text-white">
              {name.slice(0, 2).toUpperCase()}
            </div>
          )}
          <div className="min-w-0">
            <div className="flex items-center gap-1">
              <span className="truncate text-sm font-semibold">{name}</span>
              {verified && <BadgeCheck className="h-3.5 w-3.5 text-sky-500" />}
            </div>
            {handle && (
              <p className="truncate text-xs text-slate-500 dark:text-zinc-400">
                @{handle}
              </p>
            )}
          </div>
        </div>

        {role && (
          <p className="mt-2 text-[11px] font-semibold tracking-wide text-sky-600 uppercase dark:text-sky-400">
            {role}
          </p>
        )}
        {bio && (
          <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-slate-600 dark:text-zinc-300">
            {bio}
          </p>
        )}

        {links.length > 0 && (
          <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-slate-900/10 pt-2 dark:border-white/10">
            {links.map((link) => (
              <a
                key={link.href}
                href={link.href}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900/5 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-900/10 dark:bg-white/10 dark:text-zinc-200 dark:hover:bg-white/15"
              >
                <span>{link.label}</span>
                <ExternalLink className="h-2.5 w-2.5" />
              </a>
            ))}
          </div>
        )}
      </div>
    ) : null;

  return (
    <>
      <span
        ref={triggerRef}
        tabIndex={0}
        onMouseEnter={handleOpen}
        onMouseLeave={handleClose}
        onFocus={handleOpen}
        onBlur={handleClose}
        className={cn("inline-flex items-center cursor-pointer", className)}
      >
        {children}
      </span>
      {tooltipNode ? createPortal(tooltipNode, document.body) : null}
    </>
  );
};
