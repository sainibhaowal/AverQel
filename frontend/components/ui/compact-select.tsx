"use client";

import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronDown } from "lucide-react";

export interface RoundedSelectOption<T extends string = string> {
  value: T;
  label: string;
  dotClassName?: string;
}

interface RoundedSelectProps<T extends string = string> {
  value: T;
  onChange: (value: T) => void;
  options: ReadonlyArray<RoundedSelectOption<T>>;
  ariaLabel?: string;
  className?: string;
}

export function RoundedSelect<T extends string = string>({
  value,
  onChange,
  options,
  ariaLabel = "Select option",
  className = "",
}: RoundedSelectProps<T>) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const selected = options.find((opt) => opt.value === value) ?? options[0];

  useEffect(() => {
    if (!open) return;
    function handleOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <div ref={containerRef} className={`relative inline-block ${className}`}>
      <button
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex h-10 min-w-[128px] items-center justify-between gap-2 rounded-xl border border-border bg-background px-3.5 py-2 text-sm text-foreground transition hover:border-primary/50 focus:outline-none focus:ring-2 focus:ring-primary/40"
      >
        <span className="inline-flex items-center gap-2">
          {selected?.dotClassName && (
            <span className={`h-2 w-2 rounded-full ${selected.dotClassName}`} />
          )}
          <span>{selected?.label ?? value}</span>
        </span>
        <ChevronDown
          size={14}
          className={`text-muted-foreground transition-transform duration-150 ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            role="listbox"
            aria-label={ariaLabel}
            initial={{ opacity: 0, scale: 0.94, y: -6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.94, y: -6 }}
            transition={{ duration: 0.16, ease: "easeOut" }}
            className="absolute left-0 z-50 mt-2 min-w-[164px] origin-top overflow-hidden rounded-2xl border border-border/80 bg-card/95 p-1.5 shadow-xl backdrop-blur-md"
          >
            {options.map((opt) => {
              const active = opt.value === value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="option"
                  aria-selected={active}
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                  }}
                  className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm transition ${
                    active
                      ? "bg-primary/15 font-medium text-primary"
                      : "text-foreground hover:bg-muted/70"
                  }`}
                >
                  <span className="inline-flex items-center gap-2">
                    {opt.dotClassName && (
                      <span className={`h-2 w-2 rounded-full ${opt.dotClassName}`} />
                    )}
                    <span>{opt.label}</span>
                  </span>
                  {active && <Check size={13} className="text-primary" />}
                </button>
              );
            })}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
