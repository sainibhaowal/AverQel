"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import type { ProviderVoiceOption } from "@/lib/api/providers-api";

export default function VoicePersonaDropdown({
  options,
  value,
  onSelect,
  disabled = false,
  fullWidth = false,
  loading = false,
}: {
  options: ProviderVoiceOption[];
  value: string;
  onSelect: (voiceId: string) => void;
  disabled?: boolean;
  fullWidth?: boolean;
  loading?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const listId = useId();
  const selectedVoice = options.find((voice) => voice.id === value) ?? options[0];
  const selectedLabel = selectedVoice?.label || selectedVoice?.id || "Select voice";

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    const selectedIndex = options.findIndex((voice) => voice.id === selectedVoice?.id);
    optionRefs.current[Math.max(0, selectedIndex)]?.focus();
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, options, selectedVoice?.id]);

  const focusOption = (index: number) => {
    if (!options.length) return;
    optionRefs.current[(index + options.length) % options.length]?.focus();
  };

  return (
    <div ref={rootRef} className={`relative min-w-0 ${fullWidth ? "w-full" : ""}`}>
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={`Voice persona: ${selectedLabel}`}
        disabled={disabled || options.length === 0}
        onClick={() => setOpen((current) => !current)}
        className={`border-glass-border bg-surface-2 text-foreground hover:bg-surface-2/80 flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-left text-xs font-medium shadow-sm transition hover:border-emerald-500/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/60 disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/15 dark:bg-[#111820] dark:text-neutral-100 dark:hover:bg-[#17212b] ${fullWidth ? "w-full" : "max-w-[12rem]"}`}
      >
        <span className="truncate">{loading ? "Loading voices…" : selectedLabel}</span>
        <ChevronDown
          size={14}
          className={`text-muted-foreground shrink-0 transition-transform dark:text-neutral-400 ${open ? "rotate-180" : ""}`}
        />
      </button>
      {open ? (
        <div
          id={listId}
          role="listbox"
          aria-label="Voice persona options"
          className={`border-glass-border bg-surface-1 absolute top-full z-[120] mt-1.5 max-h-[min(65vh,28rem)] overflow-y-auto rounded-xl border p-1.5 shadow-2xl ring-1 ring-black/10 dark:border-white/15 dark:bg-[#0b1015] dark:shadow-black/50 dark:ring-black/30 ${fullWidth ? "left-0 right-0 w-full" : "right-0 w-[min(15rem,calc(100vw-3rem))]"}`}
        >
          {options.map((voice, index) => {
            const selected = voice.id === selectedVoice?.id;
            return (
              <button
                key={voice.id}
                ref={(element) => {
                  optionRefs.current[index] = element;
                }}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => {
                  onSelect(voice.id);
                  setOpen(false);
                  triggerRef.current?.focus();
                }}
                onKeyDown={(event) => {
                  if (event.key === "ArrowDown") {
                    event.preventDefault();
                    focusOption(index + 1);
                  } else if (event.key === "ArrowUp") {
                    event.preventDefault();
                    focusOption(index - 1);
                  } else if (event.key === "Home") {
                    event.preventDefault();
                    focusOption(0);
                  } else if (event.key === "End") {
                    event.preventDefault();
                    focusOption(options.length - 1);
                  }
                }}
                className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2.5 text-left text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/60 ${
                  selected
                    ? "bg-emerald-500/15 font-semibold text-emerald-800 dark:bg-emerald-400/15 dark:text-emerald-100"
                    : "text-foreground hover:bg-surface-2 dark:text-neutral-200 dark:hover:bg-white/[0.07] dark:hover:text-white"
                }`}
              >
                <span className="truncate">{voice.label || voice.id}</span>
                {selected ? (
                  <Check size={13} className="shrink-0 text-emerald-600 dark:text-emerald-300" />
                ) : null}
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
