"use client";

import React, { useState } from "react";
import { motion } from "framer-motion";
import { z } from "zod/v4";
import { defineComponent } from "@openuidev/react-lang";
import { STREAM_EASE, StreamReveal, TONE_BADGE_MAP } from "./shared";

export const TagRowBlockComponent = defineComponent({
  name: "TagRowBlock",
  description: "Row of compact colored status, topic, or priority pill tags.",
  props: z.object({
    tags: z.array(
      z.object({
        label: z.string(),
        tone: z.enum(["neutral", "teal", "success", "warning", "danger"]).optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    const tags = Array.isArray(props.tags) ? props.tags : [];
    if (!tags.length) return null;
    return (
      <StreamReveal>
        <div className="flex flex-wrap gap-1.5">
          {tags.map((tag, idx) => (
            <span
              key={`${tag.label}-${idx}`}
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${TONE_BADGE_MAP[tag.tone || "neutral"] || TONE_BADGE_MAP.neutral}`}
            >
              {tag.label}
            </span>
          ))}
        </div>
      </StreamReveal>
    );
  },
});

export const ProgressListBlockComponent = defineComponent({
  name: "ProgressListBlock",
  description: "Visual infographic progress bars with label, value, and optional max.",
  props: z.object({
    title: z.string().optional(),
    items: z.array(
      z.object({
        label: z.string(),
        value: z.number(),
        max: z.number().optional(),
        note: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    const items = Array.isArray(props.items) ? props.items : [];
    if (!items.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2.5">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          {items.map((item, idx) => {
            const max = item.max && item.max > 0 ? item.max : 100;
            const pct = Math.max(0, Math.min(100, Math.round((Number(item.value || 0) / max) * 100)));
            return (
              <div key={`${item.label}-${idx}`} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-foreground font-medium">{item.label}</span>
                  <span className="text-muted-foreground tabular-nums">
                    {item.value}{item.max ? ` / ${item.max}` : ""} ({pct}%)
                  </span>
                </div>
                <div className="bg-surface-2/80 h-2 overflow-hidden rounded-full">
                  <motion.div
                    initial={{ width: 0 }}
                    animate={{ width: `${pct}%` }}
                    transition={{ duration: 0.45, ease: STREAM_EASE }}
                    className="h-full rounded-full bg-[#0f766e]"
                  />
                </div>
                {item.note ? (
                  <div className="text-muted-foreground text-[10px]">{item.note}</div>
                ) : null}
              </div>
            );
          })}
        </div>
      </StreamReveal>
    );
  },
});

function AccordionSectionRenderer({
  items,
}: {
  items: Array<{ title: string; body: string; badge?: string }>;
}) {
  const [openIdx, setOpenIdx] = useState<number | null>(0);
  if (!items.length) return null;
  return (
    <StreamReveal>
      <div className="border-border divide-border/70 divide-y overflow-hidden rounded-xl border">
        {items.map((item, idx) => {
          const isOpen = openIdx === idx;
          return (
            <div key={`${item.title}-${idx}`} className="bg-surface-0/85">
              <button
                type="button"
                onClick={() => setOpenIdx(isOpen ? null : idx)}
                className="text-foreground flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left text-xs font-semibold transition hover:bg-surface-1/60"
              >
                <span className="truncate">{item.title}</span>
                <span className="flex shrink-0 items-center gap-2">
                  {item.badge ? (
                    <span className="border-border bg-surface-1/80 text-muted-foreground rounded-full border px-2 py-0.5 text-[10px] font-medium">
                      {item.badge}
                    </span>
                  ) : null}
                  <span className="text-muted-foreground">{isOpen ? "−" : "+"}</span>
                </span>
              </button>
              {isOpen ? (
                <div className="text-foreground/80 border-border/60 border-t px-3.5 py-2.5 text-xs leading-relaxed">
                  {item.body}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </StreamReveal>
  );
}

export const AccordionBlockComponent = defineComponent({
  name: "AccordionBlock",
  description: "Interactive expandable accordion sections for detailed summaries or FAQs.",
  props: z.object({
    items: z.array(
      z.object({
        title: z.string(),
        body: z.string(),
        badge: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => (
    <AccordionSectionRenderer items={Array.isArray(props.items) ? props.items : []} />
  ),
});

export const DataTableBlockComponent = defineComponent({
  name: "DataTableBlock",
  description: "Compact structured table with headers and string/number rows.",
  props: z.object({
    title: z.string().optional(),
    headers: z.array(z.string()),
    rows: z.array(z.array(z.union([z.string(), z.number()]))),
  }),
  component: ({ props }) => (
    <div className="space-y-2">
      {props.title ? (
        <div className="text-foreground text-xs font-semibold">{props.title}</div>
      ) : null}
      <div className="border-border overflow-x-auto rounded-lg border">
        <table className="w-full text-left text-xs">
          <thead className="border-border bg-surface-1/80 text-muted-foreground border-b">
            <tr>
              {props.headers.map((h, i) => (
                <th key={`${h}-${i}`} className="px-3 py-2 font-semibold">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-border/70 divide-y">
            {props.rows.map((row, rIdx) => (
              <tr key={rIdx} className="bg-surface-0/75">
                {row.map((cell, cIdx) => (
                  <td key={cIdx} className="text-foreground px-3 py-2">
                    {String(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  ),
});

export const MarkdownNoteComponent = defineComponent({
  name: "MarkdownNote",
  description: "Short plain text note or recommendation.",
  props: z.object({
    text: z.string(),
  }),
  component: ({ props }) => (
    <p className="text-foreground/85 text-xs leading-relaxed">{props.text}</p>
  ),
});
