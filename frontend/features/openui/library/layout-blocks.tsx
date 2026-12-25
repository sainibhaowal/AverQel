"use client";

import React, { useId, useState } from "react";
import { motion } from "framer-motion";
import { z } from "zod/v4";
import { defineComponent } from "@openuidev/react-lang";
import { Callout, Card, CardHeader } from "@openuidev/react-ui";
import { Sparkles } from "lucide-react";
import { STREAM_EASE, StreamReveal } from "./shared";

export const BriefingPageComponent = defineComponent({
  name: "BriefingPage",
  description: "Root container for the AverQel Daily Briefing page.",
  props: z.object({
    children: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => (
    <div className="space-y-4">{renderNode(props.children)}</div>
  ),
});

export const HeroBannerComponent = defineComponent({
  name: "HeroBanner",
  description: "Top greeting banner showing greeting, daily summary, and optional active persona.",
  props: z.object({
    greeting: z.string(),
    summary: z.string(),
    persona: z.string().optional(),
  }),
  component: ({ props }) => (
    <StreamReveal>
      <div className="border-border bg-surface-0/90 rounded-2xl border p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#0f766e] dark:text-teal-300">
            <Sparkles size={15} />
            <span>{props.greeting || "Daily Briefing"}</span>
          </div>
          {props.persona ? (
            <span className="border-border bg-surface-1/80 text-foreground/75 rounded-full border px-2.5 py-0.5 text-[11px] font-medium">
              Persona: {props.persona}
            </span>
          ) : null}
        </div>
        <p className="text-foreground/85 mt-1.5 text-sm leading-relaxed">
          {props.summary || ""}
        </p>
      </div>
    </StreamReveal>
  ),
});

export const KpiCardComponent = defineComponent({
  name: "KpiCard",
  description: "Compact KPI metric card with label, numeric or string value, tone, and optional hint.",
  props: z.object({
    label: z.string(),
    value: z.union([z.number(), z.string()]),
    tone: z.enum(["neutral", "teal", "success", "warning", "danger"]).optional(),
    hint: z.string().optional(),
  }),
  component: ({ props }) => {
    const toneClass =
      props.tone === "danger"
        ? "border-rose-500/30"
        : props.tone === "warning"
          ? "border-amber-500/30"
          : props.tone === "success"
            ? "border-emerald-500/30"
            : props.tone === "teal"
              ? "border-[#0f766e]/35"
              : "border-border";
    return (
      <StreamReveal>
        <div className={`bg-surface-0/90 rounded-xl border ${toneClass} p-3 shadow-sm transition-transform hover:-translate-y-0.5`}>
          <div className="text-muted-foreground text-[11px] font-medium">{props.label || ""}</div>
          <div className="text-foreground mt-1 text-2xl font-bold tracking-tight tabular-nums">
            {props.value ?? 0}
          </div>
          {props.hint ? (
            <div className="text-muted-foreground mt-0.5 text-[10px]">{props.hint}</div>
          ) : null}
        </div>
      </StreamReveal>
    );
  },
});

export const KpiRowComponent = defineComponent({
  name: "KpiRow",
  description: "Auto-fitting full-width row of KpiCard items that avoids orphan cards on any screen width.",
  props: z.object({
    items: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => (
    <div
      className="grid gap-3"
      style={{ gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}
    >
      {renderNode(props.items)}
    </div>
  ),
});

export const SectionGridComponent = defineComponent({
  name: "SectionGrid",
  description: "Responsive multi-column bento layout grid (1, 2, or 3 columns) that utilizes wide desktop space.",
  props: z.object({
    columns: z.number().min(1).max(3).optional(),
    children: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => {
    const items = Array.isArray(props.children) ? props.children.filter((c) => c != null) : [];
    const cols = props.columns ?? (items.length >= 3 ? 3 : items.length === 2 ? 2 : 1);
    const gridClass =
      cols === 1 || items.length <= 1
        ? "grid-cols-1"
        : cols === 3
          ? "grid-cols-1 lg:grid-cols-2 2xl:grid-cols-3"
          : "grid-cols-1 xl:grid-cols-2";
    return <div className={`grid items-start gap-4 ${gridClass}`}>{renderNode(items)}</div>;
  },
});

export const CardSectionComponent = defineComponent({
  name: "CardSection",
  description: "Grouped card container with title, optional badge, and nested OpenUI components.",
  props: z.object({
    title: z.string(),
    badge: z.string().optional(),
    children: z.union([z.array(z.any()), z.any()]),
  }),
  component: ({ props, renderNode }) => {
    const childList = Array.isArray(props.children)
      ? props.children
      : props.children != null
        ? [props.children]
        : [];
    return (
      <StreamReveal>
        <Card className="border-border bg-surface-0/90 rounded-xl border p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between gap-2">
            <CardHeader title={props.title || ""} />
            {props.badge ? (
              <span className="border-border bg-surface-1/80 text-foreground/75 shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold">
                {props.badge}
              </span>
            ) : null}
          </div>
          <div className="space-y-2.5">{renderNode(childList)}</div>
        </Card>
      </StreamReveal>
    );
  },
});

export const CalloutBannerComponent = defineComponent({
  name: "CalloutBanner",
  description: "Highlighted alert or summary callout banner (info, warning, success, danger).",
  props: z.object({
    tone: z.enum(["info", "warning", "success", "danger"]).optional(),
    title: z.string(),
    message: z.string(),
  }),
  component: ({ props }) => {
    const variant =
      props.tone === "warning"
        ? "warning"
        : props.tone === "danger"
          ? "danger"
          : props.tone === "success"
            ? "success"
            : "info";
    return (
      <StreamReveal>
        <Callout
          variant={variant}
          title={props.title || ""}
          description={props.message || ""}
        />
      </StreamReveal>
    );
  },
});

export const TabItemComponent = defineComponent({
  name: "TabItem",
  description: "A single tab entry inside TabsPanel.",
  props: z.object({
    id: z.string(),
    label: z.string(),
    children: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => (
    <div data-tab-id={props.id} className="space-y-3">
      {renderNode(props.children)}
    </div>
  ),
});

function TabsPanelRenderer({
  tabs,
  renderNode,
}: {
  tabs: unknown[];
  renderNode: (value: unknown) => React.ReactNode;
}) {
  const groupId = useId();
  const safeTabs = Array.isArray(tabs) ? tabs : [];
  const normalized = safeTabs
    .filter((entry) => entry != null)
    .map((entry, idx) => {
      const node = entry as {
        type?: string;
        props?: { id?: string; label?: string; children?: unknown };
      };
      return {
        id: String(node?.props?.id ?? `tab-${idx}`),
        label: String(node?.props?.label ?? `Tab ${idx + 1}`),
        children: node?.props?.children ?? entry,
      };
    });

  const [activeId, setActiveId] = useState(normalized[0]?.id ?? "");
  const activeTab = normalized.find((t) => t.id === activeId) ?? normalized[0];

  if (normalized.length === 0) return null;

  return (
    <StreamReveal>
      <div className="border-border bg-surface-0/90 rounded-xl border p-4 shadow-sm">
        <div className="border-border bg-surface-1/75 mb-3 inline-flex flex-wrap gap-1 rounded-lg border p-1">
          {normalized.map((tab) => {
            const isActive = tab.id === activeTab?.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveId(tab.id)}
                className={`relative rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                  isActive
                    ? "text-white"
                    : "text-foreground/75 hover:text-foreground"
                }`}
              >
                {isActive ? (
                  <motion.span
                    layoutId={`openui-tab-pill-${groupId}`}
                    transition={{ type: "spring", stiffness: 520, damping: 36 }}
                    className="absolute inset-0 rounded-md bg-[#0f766e] shadow-sm"
                  />
                ) : null}
                <span className="relative z-10">{tab.label}</span>
              </button>
            );
          })}
        </div>
        <motion.div
          key={activeTab?.id}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2, ease: STREAM_EASE }}
          className="space-y-3"
        >
          {activeTab ? renderNode(activeTab.children) : null}
        </motion.div>
      </div>
    </StreamReveal>
  );
}

export const TabsPanelComponent = defineComponent({
  name: "TabsPanel",
  description: "Tabbed view container holding TabItem children for compact horizontal organization.",
  props: z.object({
    tabs: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => (
    <TabsPanelRenderer tabs={props.tabs} renderNode={renderNode} />
  ),
});
