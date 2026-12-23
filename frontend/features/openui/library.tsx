"use client";

import React, { createContext, useContext, useId, useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { z } from "zod/v4";
import {
  createLibrary,
  defineComponent,
} from "@openuidev/react-lang";
import {
  AreaChart,
  BarChart,
  CalendarHeatmap,
  Callout,
  Card,
  CardHeader,
  FunnelChart,
  HeatmapChart,
  HorizontalBarChart,
  LineChart,
  MiniAreaChart,
  MiniBarChart,
  MiniLineChart,
  PieChart,
  RadarChart,
  RadialChart,
  ScatterChart,
  SegmentedBar,
  SingleStackedBar,
} from "@openuidev/react-ui";
import {
  ArrowUpRight,
  Bell,
  Bookmark,
  Calendar,
  CheckSquare,
  Clock,
  Compass,
  Droplets,
  ExternalLink,
  Mail,
  Newspaper,
  Plus,
  Search,
  Sparkles,
  Sun,
  Wind,
} from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import { workspaceApi } from "@/lib/workspace-api";

export interface BriefingEmailActionPayload {
  id: string;
  subject: string;
  from?: string;
  snippet?: string;
}

export interface BriefingOpenUIActions {
  onEmailToTodo?: (email: BriefingEmailActionPayload) => Promise<void> | void;
}

const BriefingActionsContext = createContext<BriefingOpenUIActions>({});

export function BriefingActionsProvider({
  value,
  children,
}: {
  value: BriefingOpenUIActions;
  children: React.ReactNode;
}) {
  return (
    <BriefingActionsContext.Provider value={value}>
      {children}
    </BriefingActionsContext.Provider>
  );
}

const STREAM_EASE = [0.22, 1, 0.36, 1] as const;

function StreamReveal({
  children,
  className = "",
  delay = 0,
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10, scale: 0.988 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.28, delay, ease: STREAM_EASE }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

const TONE_BADGE_MAP: Record<string, string> = {
  neutral: "border-border bg-surface-1/75 text-foreground/80",
  teal: "border-[#0f766e]/30 bg-[#0f766e]/10 text-[#0f766e] dark:text-teal-300",
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  warning: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  danger: "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300",
};

const BriefingPageComponent = defineComponent({
  name: "BriefingPage",
  description: "Root container for the AverQel Daily Briefing page.",
  props: z.object({
    children: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => (
    <div className="space-y-4">{renderNode(props.children)}</div>
  ),
});

const HeroBannerComponent = defineComponent({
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

const KpiCardComponent = defineComponent({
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

const KpiRowComponent = defineComponent({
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

const SectionGridComponent = defineComponent({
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

const CardSectionComponent = defineComponent({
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

const CalloutBannerComponent = defineComponent({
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

const TabItemComponent = defineComponent({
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

const TabsPanelComponent = defineComponent({
  name: "TabsPanel",
  description: "Tabbed view container holding TabItem children for compact horizontal organization.",
  props: z.object({
    tabs: z.array(z.any()),
  }),
  component: ({ props, renderNode }) => (
    <TabsPanelRenderer tabs={props.tabs} renderNode={renderNode} />
  ),
});

function formatSafeDate(value: string | null | undefined, dateOnly = false): string | null {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return dateOnly ? parsed.toLocaleDateString() : parsed.toLocaleString();
}

const TodoListBlockComponent = defineComponent({
  name: "TodoListBlock",
  description: "List of workspace todo items with priority and optional due date.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        title: z.string(),
        priority: z.string().optional(),
        status: z.string().optional(),
        due_at: z.string().nullable().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">No open tasks right now.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((item, idx) => {
          const priority = (item.priority || "medium").toLowerCase();
          const badgeTone =
            priority === "urgent" || priority === "high"
              ? TONE_BADGE_MAP.danger
              : priority === "low"
                ? TONE_BADGE_MAP.neutral
                : TONE_BADGE_MAP.warning;
          return (
            <li
              key={item.id || `${item.title}-${idx}`}
              className="border-border/80 bg-surface-1/55 flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
            >
              <div className="flex min-w-0 items-center gap-2">
                <CheckSquare size={13} className="shrink-0 text-[#0f766e]" />
                <div className="min-w-0">
                  <div className="text-foreground truncate font-medium">{item.title}</div>
                  {item.due_at ? (
                    <div className="text-muted-foreground text-[10px]">
                      Due {formatSafeDate(item.due_at, true)}
                    </div>
                  ) : null}
                </div>
              </div>
              <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${badgeTone}`}>
                {priority}
              </span>
            </li>
          );
        })}
      </ul>
    );
  },
});

function EmailListRenderer({
  items,
}: {
  items: Array<{
    id?: string;
    subject: string;
    from?: string;
    snippet?: string;
  }>;
}) {
  const { onEmailToTodo } = useContext(BriefingActionsContext);
  const [addedIds, setAddedIds] = useState<Record<string, boolean>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  if (!items.length) {
    return (
      <p className="text-muted-foreground text-xs">
        No recent emails returned from connected mail server.
      </p>
    );
  }

  return (
    <ul className="space-y-2">
      {items.map((email, idx) => {
        const key = email.id || `email-${idx}`;
        const isAdded = Boolean(addedIds[key]);
        const isBusy = busyId === key;
        return (
          <li
            key={key}
            className="border-border/80 bg-surface-1/55 flex items-start justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <div className="flex min-w-0 items-start gap-2">
              <Mail size={13} className="mt-0.5 shrink-0 text-[#0f766e]" />
              <div className="min-w-0">
                <div className="text-foreground truncate font-medium">{email.subject}</div>
                {email.from ? (
                  <div className="text-muted-foreground truncate text-[10px]">{email.from}</div>
                ) : null}
                {email.snippet ? (
                  <div className="text-foreground/65 mt-0.5 line-clamp-1 text-[10px]">
                    {email.snippet}
                  </div>
                ) : null}
              </div>
            </div>
            {onEmailToTodo ? (
              <button
                type="button"
                disabled={isBusy || isAdded}
                onClick={async () => {
                  setBusyId(key);
                  try {
                    await onEmailToTodo({
                      id: key,
                      subject: email.subject,
                      from: email.from,
                      snippet: email.snippet,
                    });
                    setAddedIds((prev) => ({ ...prev, [key]: true }));
                  } finally {
                    setBusyId(null);
                  }
                }}
                className={`inline-flex shrink-0 items-center gap-1 rounded-md border px-2 py-1 text-[10px] font-medium transition ${
                  isAdded
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700"
                    : "border-border bg-surface-0/85 text-foreground/80 hover:border-[#0f766e]/40 hover:text-[#0f766e]"
                }`}
              >
                <Plus size={10} />
                {isAdded ? "Added" : isBusy ? "Adding…" : "Todo"}
              </button>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

const EmailListBlockComponent = defineComponent({
  name: "EmailListBlock",
  description: "List of live inbox emails with an interactive + Todo action button.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        subject: z.string(),
        from: z.string().optional(),
        snippet: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => <EmailListRenderer items={props.items} />,
});

const CalendarListBlockComponent = defineComponent({
  name: "CalendarListBlock",
  description: "Upcoming calendar events list.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        summary: z.string(),
        start: z.string().nullable().optional(),
        end: z.string().nullable().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return (
        <p className="text-muted-foreground text-xs">
          No upcoming events returned. Connect Google or Outlook Calendar in MCP Servers.
        </p>
      );
    }
    return (
      <ul className="space-y-2">
        {props.items.map((ev, idx) => (
          <li
            key={ev.id || `${ev.summary}-${idx}`}
            className="border-border/80 bg-surface-1/55 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <Calendar size={13} className="mt-0.5 shrink-0 text-[#0f766e]" />
            <div className="min-w-0">
              <div className="text-foreground font-medium">{ev.summary}</div>
              {ev.start ? (
                <div className="text-muted-foreground text-[10px]">
                  {ev.start} {ev.end ? `→ ${ev.end}` : ""}
                </div>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    );
  },
});

const NotificationListBlockComponent = defineComponent({
  name: "NotificationListBlock",
  description: "List of unread workspace notifications.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        title: z.string(),
        message: z.string().optional(),
        count: z.number().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">All caught up on notifications.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((n, idx) => (
          <li
            key={n.id || `${n.title}-${idx}`}
            className="border-border/80 bg-surface-1/55 rounded-lg border px-3 py-2 text-xs"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-foreground flex items-center gap-1.5 font-medium">
                <Bell size={12} className="text-[#0f766e]" />
                {n.title}
              </span>
              {n.count && n.count > 1 ? (
                <span className="border-border bg-surface-0/85 text-muted-foreground rounded-full border px-2 py-0.5 text-[10px]">
                  ×{n.count}
                </span>
              ) : null}
            </div>
            {n.message ? (
              <div className="text-muted-foreground mt-0.5 text-[11px]">{n.message}</div>
            ) : null}
          </li>
        ))}
      </ul>
    );
  },
});

const ScheduleListBlockComponent = defineComponent({
  name: "ScheduleListBlock",
  description: "List of active scheduled automations.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        name: z.string(),
        next_run_at: z.string().nullable().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">No active schedules configured.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((s, idx) => (
          <li
            key={s.id || `${s.name}-${idx}`}
            className="border-border/80 bg-surface-1/55 flex items-center gap-2 rounded-lg border px-3 py-2 text-xs"
          >
            <Clock size={13} className="shrink-0 text-[#0f766e]" />
            <div className="min-w-0">
              <div className="text-foreground font-medium">{s.name}</div>
              {s.next_run_at ? (
                <div className="text-muted-foreground text-[10px]">
                  Next run: {formatSafeDate(s.next_run_at)}
                </div>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    );
  },
});

const PinListBlockComponent = defineComponent({
  name: "PinListBlock",
  description: "List of recent pinned findings and bookmarks.",
  props: z.object({
    items: z.array(
      z.object({
        id: z.string().optional(),
        title: z.string(),
        excerpt: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    if (!props.items.length) {
      return <p className="text-muted-foreground text-xs">No pinned items yet.</p>;
    }
    return (
      <ul className="space-y-2">
        {props.items.map((p, idx) => (
          <li
            key={p.id || `${p.title}-${idx}`}
            className="border-border/80 bg-surface-1/55 rounded-lg border px-3 py-2 text-xs"
          >
            <div className="text-foreground flex items-center gap-1.5 font-medium">
              <Bookmark size={12} className="shrink-0 text-[#0f766e]" />
              <span className="truncate">{p.title}</span>
            </div>
            {p.excerpt ? (
              <div className="text-muted-foreground mt-0.5 line-clamp-2 text-[11px]">
                {p.excerpt}
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    );
  },
});

const BarChartBlockComponent = defineComponent({
  name: "BarChartBlock",
  description: "Bar chart rendered with @openuidev/react-ui BarChart for numeric comparisons.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
    seriesLabel: z.string().optional(),
  }),
  component: ({ props }) => {
    const key = props.seriesLabel || "Count";
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels.map((label, idx) => ({
      name: label,
      [key]: Number(values[idx] ?? 0),
    }));
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <BarChart
            data={data}
            categoryKey="name"
            variant="grouped"
            customPalette={["#0f766e", "#10b981", "#d97706", "#0284c7"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const HorizontalBarChartBlockComponent = defineComponent({
  name: "HorizontalBarChartBlock",
  description: "Horizontal ranked bar chart for comparing senders, categories, or priorities.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
    seriesLabel: z.string().optional(),
  }),
  component: ({ props }) => {
    const key = props.seriesLabel || "Count";
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels.map((label, idx) => ({
      name: label,
      [key]: Number(values[idx] ?? 0),
    }));
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <HorizontalBarChart
            data={data}
            categoryKey="name"
            customPalette={["#0f766e", "#10b981", "#0284c7", "#d97706"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const LineChartBlockComponent = defineComponent({
  name: "LineChartBlock",
  description: "Smooth line chart for trends or timelines.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
    seriesLabel: z.string().optional(),
  }),
  component: ({ props }) => {
    const key = props.seriesLabel || "Value";
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels.map((label, idx) => ({
      name: label,
      [key]: Number(values[idx] ?? 0),
    }));
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <LineChart
            data={data}
            categoryKey="name"
            variant="natural"
            showDots
            customPalette={["#0f766e", "#10b981", "#d97706"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const AreaChartBlockComponent = defineComponent({
  name: "AreaChartBlock",
  description: "Smooth filled area chart for volume, load, or activity curves.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
    seriesLabel: z.string().optional(),
  }),
  component: ({ props }) => {
    const key = props.seriesLabel || "Value";
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels.map((label, idx) => ({
      name: label,
      [key]: Number(values[idx] ?? 0),
    }));
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <AreaChart
            data={data}
            categoryKey="name"
            variant="natural"
            customPalette={["#0f766e", "#10b981", "#0284c7"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const PieChartBlockComponent = defineComponent({
  name: "PieChartBlock",
  description: "Pie/donut chart rendered with @openuidev/react-ui PieChart for distribution breakdowns.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
  }),
  component: ({ props }) => {
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels
      .map((label, idx) => ({
        name: label,
        value: Number(values[idx] ?? 0),
      }))
      .filter((item) => item.value > 0);
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <PieChart
            data={data}
            categoryKey="name"
            dataKey="value"
            variant="donut"
            customPalette={["#0f766e", "#10b981", "#0284c7", "#d97706", "#e11d48"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const RadialChartBlockComponent = defineComponent({
  name: "RadialChartBlock",
  description: "Radial ring gauge chart for share or completion overview.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
  }),
  component: ({ props }) => {
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels
      .map((label, idx) => ({
        name: label,
        value: Number(values[idx] ?? 0),
      }))
      .filter((item) => item.value > 0);
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <RadialChart
            data={data}
            categoryKey="name"
            dataKey="value"
            variant="circular"
            customPalette={["#0f766e", "#10b981", "#0284c7", "#d97706", "#e11d48"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const RadarChartBlockComponent = defineComponent({
  name: "RadarChartBlock",
  description: "Multi-axis radar chart for balancing workload across categories.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
    seriesLabel: z.string().optional(),
  }),
  component: ({ props }) => {
    const key = props.seriesLabel || "Count";
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels.map((label, idx) => ({
      name: label,
      [key]: Number(values[idx] ?? 0),
    }));
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <RadarChart
            data={data}
            categoryKey="name"
            variant="area"
            customPalette={["#0f766e", "#10b981", "#d97706"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const FunnelChartBlockComponent = defineComponent({
  name: "FunnelChartBlock",
  description: "Layered curved funnel chart for staged workflows or triage pipelines.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
  }),
  component: ({ props }) => {
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels
      .map((label, idx) => ({
        name: label,
        value: Number(values[idx] ?? 0),
      }))
      .filter((item) => item.value > 0);
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <FunnelChart
            data={data}
            categoryKey="name"
            dataKey="value"
            customPalette={["#0f766e", "#10b981", "#0284c7", "#d97706"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const SegmentedBarBlockComponent = defineComponent({
  name: "SegmentedBarBlock",
  description: "Infographic horizontal segmented share bar with interactive legend.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
  }),
  component: ({ props }) => {
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels
      .map((label, idx) => ({
        name: label,
        value: Number(values[idx] ?? 0),
      }))
      .filter((item) => item.value > 0);
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <SegmentedBar
            data={data}
            categoryKey="name"
            dataKey="value"
            legendVariant="stacked"
            customPalette={["#0f766e", "#10b981", "#0284c7", "#d97706", "#e11d48"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const SingleStackedBarBlockComponent = defineComponent({
  name: "SingleStackedBarBlock",
  description: "Compact single-line stacked breakdown bar with swatch legend.",
  props: z.object({
    title: z.string().optional(),
    labels: z.array(z.string()),
    values: z.array(z.number()),
  }),
  component: ({ props }) => {
    const labels = Array.isArray(props.labels) ? props.labels : [];
    const values = Array.isArray(props.values) ? props.values : [];
    const data = labels
      .map((label, idx) => ({
        name: label,
        value: Number(values[idx] ?? 0),
      }))
      .filter((item) => item.value > 0);
    if (!data.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <SingleStackedBar
            data={data}
            categoryKey="name"
            dataKey="value"
            legendVariant="default"
            customPalette={["#0f766e", "#10b981", "#0284c7", "#d97706", "#e11d48"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const ScatterChartBlockComponent = defineComponent({
  name: "ScatterChartBlock",
  description: "Scatter plot for correlations, clusters, or outlier points.",
  props: z.object({
    title: z.string().optional(),
    seriesName: z.string().optional(),
    points: z.array(
      z.object({
        x: z.number(),
        y: z.number(),
      }),
    ),
    xLabel: z.string().optional(),
    yLabel: z.string().optional(),
  }),
  component: ({ props }) => {
    const points = Array.isArray(props.points)
      ? props.points.filter(
          (p) => typeof p?.x === "number" && typeof p?.y === "number",
        )
      : [];
    if (!points.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <ScatterChart
            data={[{ name: props.seriesName || "Items", data: points }]}
            xAxisLabel={props.xLabel}
            yAxisLabel={props.yLabel}
            customPalette={["#0f766e", "#10b981", "#d97706"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const HeatmapChartBlockComponent = defineComponent({
  name: "HeatmapChartBlock",
  description: "Matrix heatmap chart showing activity intensity across columns and rows.",
  props: z.object({
    title: z.string().optional(),
    columns: z.array(z.string()),
    rows: z.array(
      z.object({
        label: z.string(),
        values: z.array(z.number()),
      }),
    ),
  }),
  component: ({ props }) => {
    const columns = Array.isArray(props.columns) ? props.columns : [];
    const rows = Array.isArray(props.rows) ? props.rows : [];
    if (!columns.length || !rows.length) return null;
    const data = columns.map((col, cIdx) => {
      const entry: Record<string, string | number> = { category: col };
      for (const row of rows) {
        entry[row.label] = Number(row.values?.[cIdx] ?? 0);
      }
      return entry;
    });
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <HeatmapChart
            data={data}
            categoryKey="category"
            customPalette={["#e6f4f1", "#99d5cc", "#2da499", "#0f766e", "#0a4f4a"]}
          />
        </div>
      </StreamReveal>
    );
  },
});

const CalendarHeatmapBlockComponent = defineComponent({
  name: "CalendarHeatmapBlock",
  description: "Calendar activity heatmap for daily intensity over ISO dates (YYYY-MM-DD).",
  props: z.object({
    title: z.string().optional(),
    entries: z.array(
      z.object({
        date: z.string(),
        value: z.number(),
      }),
    ),
  }),
  component: ({ props }) => {
    const entries = Array.isArray(props.entries)
      ? props.entries.filter((e) => typeof e?.date === "string" && e.date.length >= 8)
      : [];
    if (!entries.length) return null;
    return (
      <StreamReveal>
        <div className="space-y-2">
          {props.title ? (
            <div className="text-foreground text-xs font-semibold">{props.title}</div>
          ) : null}
          <CalendarHeatmap data={entries} />
        </div>
      </StreamReveal>
    );
  },
});

const MiniSparklineBlockComponent = defineComponent({
  name: "MiniSparklineBlock",
  description: "Compact axis-free sparkline (bar, line, or area) with label and current metric.",
  props: z.object({
    label: z.string(),
    value: z.union([z.string(), z.number()]).optional(),
    kind: z.enum(["bar", "line", "area"]).optional(),
    values: z.array(z.number()),
  }),
  component: ({ props }) => {
    const values = Array.isArray(props.values)
      ? props.values.filter((v) => typeof v === "number")
      : [];
    if (!values.length) return null;
    const kind = props.kind || "area";
    return (
      <StreamReveal>
        <div className="border-border bg-surface-0/90 flex items-center justify-between gap-4 rounded-xl border px-3.5 py-2.5 shadow-sm">
          <div className="min-w-0">
            <div className="text-muted-foreground truncate text-[11px] font-medium">
              {props.label}
            </div>
            {props.value !== undefined ? (
              <div className="text-foreground mt-0.5 text-lg font-bold tabular-nums">
                {props.value}
              </div>
            ) : null}
          </div>
          <div className="h-14 w-28 shrink-0">
            {kind === "bar" ? (
              <MiniBarChart data={values} size={100} barColor="#0f766e" />
            ) : kind === "line" ? (
              <MiniLineChart data={values} size={100} lineColor="#0f766e" variant="natural" />
            ) : (
              <MiniAreaChart data={values} size={100} areaColor="#0f766e" variant="natural" />
            )}
          </div>
        </div>
      </StreamReveal>
    );
  },
});

const TagRowBlockComponent = defineComponent({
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

const ProgressListBlockComponent = defineComponent({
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

const AccordionBlockComponent = defineComponent({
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

const DataTableBlockComponent = defineComponent({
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

const MarkdownNoteComponent = defineComponent({
  name: "MarkdownNote",
  description: "Short plain text note or recommendation.",
  props: z.object({
    text: z.string(),
  }),
  component: ({ props }) => (
    <p className="text-foreground/85 text-xs leading-relaxed">{props.text}</p>
  ),
});

interface WeatherHourlyPoint {
  label: string;
  temp_c: number;
  rain_pct?: number;
}

interface WeatherDailyPoint {
  date: string;
  max_c: number;
  min_c: number;
  rain_pct?: number;
  weather_code?: number;
  condition?: string;
}

interface WeatherWidgetData {
  city: string;
  condition: string;
  temp_c: number;
  feels_like_c: number;
  humidity: number;
  wind_kmh: number;
  uv_max: number;
  weather_code?: number;
  is_day?: boolean;
  hourly: WeatherHourlyPoint[];
  daily: WeatherDailyPoint[];
}

type WeatherKind =
  | "clear"
  | "partly-cloudy"
  | "cloudy"
  | "fog"
  | "drizzle"
  | "rain"
  | "snow"
  | "storm";

function getWeatherKind(code?: number, condition?: string): WeatherKind {
  if (typeof code === "number" && !Number.isNaN(code)) {
    if (code >= 95) return "storm";
    if (code >= 71 && code <= 77) return "snow";
    if (code === 85 || code === 86) return "snow";
    if (code >= 80 && code <= 82) return "rain";
    if (code >= 61 && code <= 67) return "rain";
    if (code >= 51 && code <= 57) return "drizzle";
    if (code === 45 || code === 48) return "fog";
    if (code === 3) return "cloudy";
    if (code === 1 || code === 2) return "partly-cloudy";
    if (code === 0) return "clear";
  }
  const c = (condition || "").toLowerCase();
  if (c.includes("thunder") || c.includes("storm")) return "storm";
  if (c.includes("snow") || c.includes("sleet")) return "snow";
  if (c.includes("drizzle")) return "drizzle";
  if (c.includes("rain") || c.includes("shower")) return "rain";
  if (c.includes("fog") || c.includes("mist") || c.includes("haze")) return "fog";
  if (c.includes("overcast") || c.includes("cloudy")) {
    return c.includes("partly") ? "partly-cloudy" : "cloudy";
  }
  return "clear";
}

function getWeatherAtmosphere(kind: WeatherKind, isDay: boolean) {
  if (!isDay) {
    return {
      bg: "linear-gradient(135deg, #0f172a 0%, #162a3d 48%, #134e4a 100%)",
      glow: "radial-gradient(circle at 82% 18%, rgba(56,189,248,0.22), transparent 45%), radial-gradient(circle at 18% 85%, rgba(20,184,166,0.20), transparent 50%)",
      isDarkText: false,
    };
  }
  switch (kind) {
    case "clear":
      return {
        bg: "linear-gradient(135deg, #e0f2fe 0%, #bae6fd 42%, #fef3c7 100%)",
        glow: "radial-gradient(circle at 14% 20%, rgba(251,191,36,0.42), transparent 42%), radial-gradient(circle at 88% 80%, rgba(14,165,233,0.22), transparent 50%)",
        isDarkText: true,
      };
    case "partly-cloudy":
      return {
        bg: "linear-gradient(135deg, #dbeafe 0%, #e7f0f5 52%, #f5f2e8 100%)",
        glow: "radial-gradient(circle at 16% 18%, rgba(251,191,36,0.28), transparent 42%), radial-gradient(circle at 85% 22%, rgba(15,118,110,0.14), transparent 48%)",
        isDarkText: true,
      };
    case "rain":
    case "drizzle":
      return {
        bg: "linear-gradient(135deg, #1e293b 0%, #274055 50%, #155e63 100%)",
        glow: "radial-gradient(circle at 20% 15%, rgba(125,211,252,0.22), transparent 46%), radial-gradient(circle at 86% 84%, rgba(20,184,166,0.22), transparent 48%)",
        isDarkText: false,
      };
    case "storm":
      return {
        bg: "linear-gradient(135deg, #0f172a 0%, #1f2937 52%, #312e81 100%)",
        glow: "radial-gradient(circle at 24% 18%, rgba(250,204,21,0.18), transparent 36%), radial-gradient(circle at 82% 76%, rgba(99,102,241,0.24), transparent 48%)",
        isDarkText: false,
      };
    case "snow":
      return {
        bg: "linear-gradient(135deg, #e2e8f0 0%, #eef2f6 52%, #dbeafe 100%)",
        glow: "radial-gradient(circle at 20% 20%, rgba(255,255,255,0.75), transparent 45%), radial-gradient(circle at 84% 78%, rgba(147,197,253,0.35), transparent 52%)",
        isDarkText: true,
      };
    case "fog":
      return {
        bg: "linear-gradient(135deg, #d6dce2 0%, #e5e7e2 55%, #cfd9d6 100%)",
        glow: "radial-gradient(circle at 50% 0%, rgba(255,255,255,0.45), transparent 60%)",
        isDarkText: true,
      };
    default:
      return {
        bg: "linear-gradient(135deg, #cbd5e1 0%, #e2e8f0 50%, #d8e4e2 100%)",
        glow: "radial-gradient(circle at 18% 18%, rgba(15,118,110,0.14), transparent 46%)",
        isDarkText: true,
      };
  }
}

function WeatherArtwork({
  kind,
  isDay,
  size = 84,
}: {
  kind: WeatherKind;
  isDay: boolean;
  size?: number;
}) {
  const uid = useId().replace(/:/g, "");
  const showSun = isDay && (kind === "clear" || kind === "partly-cloudy");
  const showMoon = !isDay && (kind === "clear" || kind === "partly-cloudy");
  const showCloud = kind !== "clear";
  const isStorm = kind === "storm";
  const isRain = kind === "rain" || kind === "drizzle" || kind === "storm";
  const isSnow = kind === "snow";
  const isFog = kind === "fog";
  const rainCount = kind === "drizzle" ? 3 : 5;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 96 96"
      fill="none"
      aria-hidden="true"
      className="shrink-0 drop-shadow-md"
    >
      <defs>
        <radialGradient id={`sun-${uid}`} cx="38%" cy="35%" r="65%">
          <stop offset="0%" stopColor="#fef08a" />
          <stop offset="55%" stopColor="#f59e0b" />
          <stop offset="100%" stopColor="#ea580c" />
        </radialGradient>
        <linearGradient id={`moon-${uid}`} x1="20%" y1="15%" x2="80%" y2="85%">
          <stop offset="0%" stopColor="#f8fafc" />
          <stop offset="100%" stopColor="#bae6fd" />
        </linearGradient>
        <linearGradient id={`cloud-top-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={isStorm ? "#64748b" : isRain ? "#cbd5e1" : "#ffffff"} />
          <stop offset="100%" stopColor={isStorm ? "#334155" : isRain ? "#64748b" : "#cbd5e1"} />
        </linearGradient>
        <linearGradient id={`cloud-front-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={isStorm ? "#475569" : isRain ? "#94a3b8" : "#f8fafc"} />
          <stop offset="100%" stopColor={isStorm ? "#1e293b" : isRain ? "#475569" : "#94a3b8"} />
        </linearGradient>
        <linearGradient id={`rain-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#7dd3fc" stopOpacity="0.95" />
          <stop offset="100%" stopColor="#0284c7" stopOpacity="0.25" />
        </linearGradient>
      </defs>

      {showSun ? (
        <g className={kind === "clear" ? "wx-anim-spin-slow" : ""}>
          <circle
            cx={kind === "clear" ? 48 : 34}
            cy={kind === "clear" ? 48 : 34}
            r={kind === "clear" ? 28 : 20}
            fill="#fbbf24"
            opacity="0.22"
          />
          {Array.from({ length: 8 }).map((_, i) => {
            const cx = kind === "clear" ? 48 : 34;
            const cy = kind === "clear" ? 48 : 34;
            const r1 = kind === "clear" ? 23 : 16;
            const r2 = kind === "clear" ? 31 : 22;
            const a = (i * Math.PI) / 4;
            return (
              <line
                key={i}
                x1={cx + Math.cos(a) * r1}
                y1={cy + Math.sin(a) * r1}
                x2={cx + Math.cos(a) * r2}
                y2={cy + Math.sin(a) * r2}
                stroke="#f59e0b"
                strokeWidth="3"
                strokeLinecap="round"
              />
            );
          })}
          <circle
            cx={kind === "clear" ? 48 : 34}
            cy={kind === "clear" ? 48 : 34}
            r={kind === "clear" ? 18 : 13}
            fill={`url(#sun-${uid})`}
          />
        </g>
      ) : null}

      {showMoon ? (
        <g>
          <path
            d={
              kind === "clear"
                ? "M56 26A22 22 0 1 0 70 60 18 18 0 0 1 56 26Z"
                : "M38 18A15 15 0 1 0 49 41 12 12 0 0 1 38 18Z"
            }
            fill={`url(#moon-${uid})`}
          />
          <circle cx="24" cy="24" r="1.8" fill="#fef08a" className="wx-anim-twinkle" />
          <circle cx="72" cy="28" r="1.5" fill="#e0f2fe" className="wx-anim-twinkle" style={{ animationDelay: "0.7s" }} />
          <circle cx="64" cy="18" r="1.2" fill="#fef9c3" className="wx-anim-twinkle" style={{ animationDelay: "1.4s" }} />
        </g>
      ) : null}

      {showCloud ? (
        <g>
          <path
            d="M36 48a14 14 0 0 1 26-7 11 11 0 0 1 13 11H28a9 9 0 0 1 8-4Z"
            fill={`url(#cloud-top-${uid})`}
            opacity="0.72"
            className="wx-anim-drift"
          />
          <path
            d="M27 64h44a12 12 0 0 0 2-23.8 16 16 0 0 0-30.8-4.4A11 11 0 0 0 27 64Z"
            fill={`url(#cloud-front-${uid})`}
            className="wx-anim-float"
          />
        </g>
      ) : null}

      {isRain ? (
        <g>
          {Array.from({ length: rainCount }).map((_, i) => {
            const x = 30 + i * (rainCount === 3 ? 16 : 9);
            return (
              <line
                key={i}
                x1={x}
                y1={66}
                x2={x - 3}
                y2={75}
                stroke={`url(#rain-${uid})`}
                strokeWidth="2.6"
                strokeLinecap="round"
                className="wx-anim-rain"
                style={{ animationDelay: `${i * 0.24}s` }}
              />
            );
          })}
        </g>
      ) : null}

      {isSnow ? (
        <g>
          {[32, 46, 60].map((x, i) => (
            <circle
              key={i}
              cx={x}
              cy={69}
              r={i === 1 ? 3 : 2.3}
              fill="#e0f2fe"
              className="wx-anim-snow"
              style={{ animationDelay: `${i * 0.75}s` }}
            />
          ))}
        </g>
      ) : null}

      {isStorm ? (
        <polygon
          points="49,60 41,73 48,73 44,85 57,69 50,69 54,60"
          fill="#facc15"
          className="wx-anim-bolt"
        />
      ) : null}

      {isFog ? (
        <g opacity="0.78">
          <rect x="18" y="66" width="56" height="4" rx="2" fill="#94a3b8" className="wx-anim-drift" />
          <rect
            x="24"
            y="74"
            width="48"
            height="3.5"
            rx="1.75"
            fill="#cbd5e1"
            className="wx-anim-drift"
            style={{ animationDelay: "1.1s" }}
          />
        </g>
      ) : null}
    </svg>
  );
}

function WeatherMiniIcon({ code, condition }: { code?: number; condition?: string }) {
  const kind = getWeatherKind(code, condition);
  switch (kind) {
    case "clear":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <circle cx="12" cy="12" r="5" fill="#f59e0b" />
          <path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1" stroke="#f59e0b" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case "partly-cloudy":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <circle cx="9" cy="9" r="4" fill="#f59e0b" />
          <path d="M8 18h9a4 4 0 0 0 .5-7.9A5 5 0 0 0 8 11.4 3.5 3.5 0 0 0 8 18Z" fill="#94a3b8" />
        </svg>
      );
    case "rain":
    case "drizzle":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 15h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 8.4 3.5 3.5 0 0 0 6 15Z" fill="#64748b" />
          <path d="M9 17l-1 3M13 17l-1 3M17 17l-1 3" stroke="#0284c7" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case "storm":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 14h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 7.4 3.5 3.5 0 0 0 6 14Z" fill="#475569" />
          <polygon points="12,13 9,18 12,18 11,22 16,16 13,16" fill="#eab308" />
        </svg>
      );
    case "snow":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 14h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 7.4 3.5 3.5 0 0 0 6 14Z" fill="#94a3b8" />
          <circle cx="9" cy="18" r="1.4" fill="#38bdf8" />
          <circle cx="13" cy="19.5" r="1.4" fill="#38bdf8" />
          <circle cx="16.5" cy="17.5" r="1.4" fill="#38bdf8" />
        </svg>
      );
    default:
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 17h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 10.4 3.5 3.5 0 0 0 6 17Z" fill="#94a3b8" />
        </svg>
      );
  }
}

function toDisplayTemp(tempC: number, unit: "C" | "F"): string {
  const val = unit === "F" ? (tempC * 9) / 5 + 32 : tempC;
  return `${Math.round(val)}°${unit}`;
}

function WeatherWidgetRenderer(initial: WeatherWidgetData) {
  const [data, setData] = useState<WeatherWidgetData>(initial);
  const [unit, setUnit] = useState<"C" | "F">("C");
  const [cityInput, setCityInput] = useState("");
  const [loading, setLoading] = useState(false);

  const handleCitySearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = cityInput.trim();
    if (!q) return;
    setLoading(true);
    try {
      const resp = await fetchWithAuth(
        `/workspace/briefing/weather?city=${encodeURIComponent(q)}`,
        { method: "GET" },
      );
      if (resp.ok) {
        const next = (await resp.json()) as WeatherWidgetData | null;
        if (next && next.city) {
          setData(next);
          setCityInput("");
        }
      }
    } finally {
      setLoading(false);
    }
  };

  const kind = getWeatherKind(data.weather_code, data.condition);
  const isDay = data.is_day !== false;
  const atm = getWeatherAtmosphere(kind, isDay);
  const darkSurface = !atm.isDarkText;

  const hourly = Array.isArray(data.hourly) ? data.hourly : [];
  const hourlyChart = hourly.map((h) => ({
    name: h.label,
    Temp: unit === "F" ? Math.round(((h.temp_c || 0) * 9) / 5 + 32) : h.temp_c || 0,
  }));
  const daily = Array.isArray(data.daily) ? data.daily : [];
  const weekMin = daily.length ? Math.min(...daily.map((d) => Number(d.min_c ?? 0))) : 0;
  const weekMax = daily.length ? Math.max(...daily.map((d) => Number(d.max_c ?? 1))) : 1;
  const weekSpan = Math.max(weekMax - weekMin, 1);

  const scopeClass = darkSurface ? "wx-atmos-dark" : "wx-atmos-light";

  return (
    <StreamReveal>
      <div
        className={`${scopeClass} relative w-full overflow-hidden rounded-2xl border p-4 shadow-sm sm:p-5`}
        style={{ background: `${atm.glow}, ${atm.bg}` }}
      >
        {/* Top atmospheric hero + controls */}
        <div className="relative flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <WeatherArtwork kind={kind} isDay={isDay} size={82} />
            <div>
              <div className="flex flex-wrap items-baseline gap-2.5">
                <span className="wx-text-strong text-3xl font-bold tracking-tight tabular-nums sm:text-4xl">
                  {toDisplayTemp(Number(data.temp_c || 0), unit)}
                </span>
                <span className="wx-text-strong text-base font-semibold">{data.city}</span>
              </div>
              <div className="wx-text-muted mt-0.5 text-xs font-medium">
                {data.condition} · Feels like {toDisplayTemp(Number(data.feels_like_c || 0), unit)}
              </div>
              <div className="wx-glass-tile mt-1.5 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-medium">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                Live Open-Meteo Forecast
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <form onSubmit={handleCitySearch} className="flex items-center gap-1.5">
              <div className="relative">
                <Search
                  size={12}
                  className="wx-text-muted pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2"
                />
                <input
                  value={cityInput}
                  onChange={(e) => setCityInput(e.target.value)}
                  placeholder="Switch city…"
                  className="wx-input h-8 w-36 rounded-lg pr-2 pl-7 text-xs focus:outline-none sm:w-44"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="wx-glass-tile h-8 rounded-lg px-2.5 text-[11px] font-semibold transition hover:opacity-90 disabled:opacity-50"
              >
                {loading ? "…" : "Go"}
              </button>
            </form>

            <div className="wx-glass-tile inline-flex rounded-lg p-0.5 text-[11px] font-semibold">
              {(["C", "F"] as const).map((u) => (
                <button
                  key={u}
                  type="button"
                  data-active={unit === u ? "true" : "false"}
                  onClick={() => setUnit(u)}
                  className="wx-unit-btn rounded-md px-2.5 py-1 transition"
                >
                  °{u}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Lower forecasting grid */}
        <div className="relative mt-4 grid gap-4 xl:grid-cols-12">
          <div className="space-y-3 xl:col-span-6">
            <div className="grid grid-cols-3 gap-2">
              <div className="wx-glass-tile rounded-xl p-2.5 text-xs">
                <div className="wx-text-muted flex items-center gap-1 text-[10px]">
                  <Droplets size={11} className={darkSurface ? "text-sky-300" : "text-[#0f766e]"} /> Humidity
                </div>
                <div className="wx-text-strong mt-0.5 text-sm font-bold tabular-nums">
                  {data.humidity}%
                </div>
              </div>
              <div className="wx-glass-tile rounded-xl p-2.5 text-xs">
                <div className="wx-text-muted flex items-center gap-1 text-[10px]">
                  <Wind size={11} className={darkSurface ? "text-teal-300" : "text-[#0f766e]"} /> Wind
                </div>
                <div className="wx-text-strong mt-0.5 text-sm font-bold tabular-nums">
                  {data.wind_kmh} km/h
                </div>
              </div>
              <div className="wx-glass-tile rounded-xl p-2.5 text-xs">
                <div className="wx-text-muted flex items-center gap-1 text-[10px]">
                  <Sun size={11} className={darkSurface ? "text-amber-300" : "text-amber-600"} /> Max UV
                </div>
                <div className="wx-text-strong mt-0.5 text-sm font-bold tabular-nums">
                  {data.uv_max}
                </div>
              </div>
            </div>

            {daily.length > 0 ? (
              <div className="wx-glass-tile rounded-xl p-2.5">
                <div className="wx-text-muted mb-2 text-[10px] font-semibold tracking-wide uppercase">
                  7-Day Outlook
                </div>
                <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
                  {daily.map((d, idx) => {
                    const dt = new Date(`${d.date}T12:00:00`);
                    const dayLabel = Number.isNaN(dt.getTime())
                      ? d.date.slice(5)
                      : dt.toLocaleDateString([], { weekday: "short" });
                    const leftPct = ((Number(d.min_c ?? 0) - weekMin) / weekSpan) * 100;
                    const widthPct = Math.max(
                      12,
                      ((Number(d.max_c ?? 0) - Number(d.min_c ?? 0)) / weekSpan) * 100,
                    );
                    return (
                      <div
                        key={`${d.date}-${idx}`}
                        className="wx-day-tile rounded-lg px-1.5 py-2 text-center text-[10px]"
                      >
                        <div className="wx-text-muted font-semibold">{dayLabel}</div>
                        <div className="my-1">
                          <WeatherMiniIcon code={d.weather_code} condition={d.condition} />
                        </div>
                        <div className="wx-text-strong font-bold tabular-nums">
                          {toDisplayTemp(Number(d.max_c || 0), unit)}
                        </div>
                        <div className="wx-range-track mx-auto my-1 h-1.5 w-full overflow-hidden rounded-full">
                          <div
                            className="h-full rounded-full"
                            style={{
                              marginLeft: `${Math.min(Math.max(leftPct, 0), 88)}%`,
                              width: `${Math.min(widthPct, 100 - Math.min(Math.max(leftPct, 0), 88))}%`,
                              background: "linear-gradient(90deg, #38bdf8 0%, #f59e0b 100%)",
                            }}
                          />
                        </div>
                        <div className="wx-text-muted tabular-nums">
                          {toDisplayTemp(Number(d.min_c || 0), unit)}
                        </div>
                        {typeof d.rain_pct === "number" && d.rain_pct > 0 ? (
                          <div className="wx-text-rain mt-0.5 text-[9px] font-medium">
                            {d.rain_pct}%
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </div>

          {hourlyChart.length > 0 ? (
            <div className="wx-glass-tile space-y-2 rounded-xl p-3 xl:col-span-6">
              <div className="flex items-center justify-between">
                <span className="wx-text-strong text-[11px] font-semibold">
                  Next 12 Hours (°{unit})
                </span>
                <span className="wx-text-muted text-[10px]">Temperature & rain chance</span>
              </div>
              <div className="wx-chart-shell overflow-hidden rounded-lg px-2 py-1.5">
                <AreaChart
                  data={hourlyChart}
                  categoryKey="name"
                  variant="natural"
                  customPalette={[darkSurface ? "#5eead4" : "#0f766e"]}
                />
              </div>
              <div className="grid grid-cols-12 items-end gap-1 pt-1">
                {hourly.slice(0, 12).map((h, idx) => {
                  const pct = Math.max(0, Math.min(100, Number(h.rain_pct ?? 0)));
                  return (
                    <div key={`${h.label}-${idx}`} className="flex flex-col items-center gap-0.5" title={`${h.label}: ${pct}% rain`}>
                      <div className="wx-range-track flex h-7 w-full items-end overflow-hidden rounded-sm">
                        <div
                          className="w-full rounded-sm transition-all"
                          style={{
                            height: `${Math.max(pct, pct > 0 ? 14 : 4)}%`,
                            background: pct > 0 ? "linear-gradient(180deg, #38bdf8, #0284c7)" : "transparent",
                          }}
                        />
                      </div>
                      <span className="wx-text-muted text-[8px] tabular-nums">
                        {h.label.slice(0, 2)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </StreamReveal>
  );
}

const WeatherWidgetBlockComponent = defineComponent({
  name: "WeatherWidgetBlock",
  description: "Interactive live weather widget with realistic animated SVG vector, atmospheric background, °C/°F toggle, city switcher, 12-hour area chart + rain probability, and 7-day thermal range forecast.",
  props: z.object({
    city: z.string(),
    condition: z.string(),
    temp_c: z.number(),
    feels_like_c: z.number(),
    humidity: z.number(),
    wind_kmh: z.number(),
    uv_max: z.number(),
    hourly: z.array(
      z.object({
        label: z.string(),
        temp_c: z.number(),
        rain_pct: z.number().optional(),
      }),
    ),
    daily: z.array(
      z.object({
        date: z.string(),
        max_c: z.number(),
        min_c: z.number(),
        rain_pct: z.number().optional(),
        weather_code: z.number().optional(),
        condition: z.string().optional(),
      }),
    ),
    weather_code: z.number().optional(),
    is_day: z.boolean().optional(),
  }),
  component: ({ props }) => <WeatherWidgetRenderer {...props} />,
});

function safeHttpUrl(raw?: string | null): string | null {
  if (typeof raw !== "string" || !raw.trim()) return null;
  try {
    const parsed = new URL(raw.trim());
    if ((parsed.protocol === "https:" || parsed.protocol === "http:") && parsed.hostname.includes(".")) {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

function extractDomain(url: string, fallback?: string): string {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return host.startsWith("www.") ? host.slice(4) : host;
  } catch {
    return fallback || "Web";
  }
}

interface RichFeedItem {
  title: string;
  url: string;
  source?: string;
  source_domain?: string;
  favicon?: string;
  thumbnail?: string;
  snippet?: string;
}

function SourceBadge({
  domain,
  favicon,
  overlay = false,
}: {
  domain: string;
  favicon?: string | null;
  overlay?: boolean;
}) {
  const [iconFailed, setIconFailed] = useState(false);
  const safeIcon = safeHttpUrl(favicon);
  return (
    <span
      className={`inline-flex max-w-full items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-medium ${
        overlay
          ? "border border-white/25 bg-black/55 text-white backdrop-blur-md"
          : "border border-[#0f766e]/25 bg-[#0f766e]/10 text-[#0f766e] dark:text-teal-300"
      }`}
    >
      {safeIcon && !iconFailed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={safeIcon}
          alt=""
          width={14}
          height={14}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setIconFailed(true)}
          className="h-3.5 w-3.5 shrink-0 rounded-sm object-contain"
        />
      ) : (
        <Newspaper size={10} className="shrink-0" />
      )}
      <span className="truncate">{domain}</span>
    </span>
  );
}

function ArticleThumbnail({
  item,
  domain,
  favicon,
  kind,
}: {
  item: RichFeedItem;
  domain: string;
  favicon?: string | null;
  kind: "news" | "discover";
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const safeThumb = safeHttpUrl(item.thumbnail);
  const safeIcon = safeHttpUrl(favicon);

  return (
    <div className="relative aspect-[16/9] w-full overflow-hidden bg-gradient-to-br from-[#0f766e]/20 via-[#e8e3d6] to-[#134e4a]/25 dark:from-[#0f766e]/30 dark:via-slate-800 dark:to-slate-900">
      {safeThumb && !imgFailed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={safeThumb}
          alt={item.title}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setImgFailed(true)}
          className="h-full w-full object-cover transition-transform duration-500 ease-out group-hover:scale-105"
        />
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 px-3 text-center">
          {safeIcon ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={safeIcon}
              alt=""
              width={28}
              height={28}
              loading="lazy"
              referrerPolicy="no-referrer"
              className="h-7 w-7 rounded-md opacity-85 shadow-sm"
            />
          ) : kind === "news" ? (
            <Newspaper size={22} className="text-[#0f766e]/70" />
          ) : (
            <Compass size={22} className="text-[#0f766e]/70" />
          )}
          <span className="text-foreground/65 max-w-[90%] truncate text-[10px] font-medium">
            {domain}
          </span>
        </div>
      )}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-black/65 via-black/25 to-transparent" />
      <div className="absolute bottom-2 left-2 right-2 flex items-center justify-between gap-2">
        <SourceBadge domain={domain} favicon={favicon} overlay />
        <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-white/25 bg-black/45 text-white/90 backdrop-blur-sm">
          <ExternalLink size={10} />
        </span>
      </div>
    </div>
  );
}

const NewsFeedBlockComponent = defineComponent({
  name: "NewsFeedBlock",
  description: "Live morning headlines grid with HD thumbnails, publisher favicons, source domains, snippets, and external article links.",
  props: z.object({
    items: z.array(
      z.object({
        title: z.string(),
        url: z.string(),
        source: z.string().optional(),
        source_domain: z.string().optional(),
        favicon: z.string().optional(),
        thumbnail: z.string().optional(),
        snippet: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    const items = (Array.isArray(props.items) ? props.items : []).filter((it) => Boolean(safeHttpUrl(it?.url)));
    if (!items.length) return null;
    return (
      <StreamReveal>
        <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {items.map((item, idx) => {
            const href = safeHttpUrl(item.url) || "#";
            const domain = item.source_domain || extractDomain(href, item.source);
            const favicon = item.favicon || `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`;
            return (
              <a
                key={`${href}-${idx}`}
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="border-border/80 bg-surface-1/60 group flex flex-col overflow-hidden rounded-xl border text-xs shadow-sm transition hover:border-[#0f766e]/45 hover:bg-surface-0/95 hover:shadow-md"
              >
                <ArticleThumbnail item={item} domain={domain} favicon={favicon} kind="news" />
                <div className="flex flex-1 flex-col justify-between p-3">
                  <div>
                    <div className="text-foreground line-clamp-2 text-[13px] leading-snug font-semibold group-hover:text-[#0f766e]">
                      {item.title}
                    </div>
                    {item.snippet ? (
                      <p className="text-muted-foreground mt-1.5 line-clamp-2 text-[11px] leading-relaxed">
                        {item.snippet}
                      </p>
                    ) : null}
                  </div>
                </div>
              </a>
            );
          })}
        </div>
      </StreamReveal>
    );
  },
});

function DiscoverCardsRenderer({
  topic,
  items,
}: {
  topic?: string;
  items: RichFeedItem[];
}) {
  const [pinned, setPinned] = useState<Record<string, boolean>>({});
  const safe = items.filter((it) => Boolean(safeHttpUrl(it?.url)));
  if (!safe.length) return null;

  return (
    <StreamReveal>
      <div className="space-y-3">
        {topic ? (
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#0f766e] dark:text-teal-300">
            <Compass size={12} />
            <span>Curated for: {topic}</span>
          </div>
        ) : null}
        <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {safe.map((item, idx) => {
            const href = safeHttpUrl(item.url) || "#";
            const domain = item.source_domain || extractDomain(href, item.source);
            const favicon = item.favicon || `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`;
            const isPinned = Boolean(pinned[href]);
            return (
              <div
                key={`${href}-${idx}`}
                className="border-border/80 bg-surface-1/60 group flex flex-col justify-between overflow-hidden rounded-xl border text-xs shadow-sm transition hover:border-[#0f766e]/40 hover:shadow-md"
              >
                <a href={href} target="_blank" rel="noopener noreferrer" className="block">
                  <ArticleThumbnail item={item} domain={domain} favicon={favicon} kind="discover" />
                  <div className="p-3 pb-2">
                    <div className="text-foreground line-clamp-2 text-[13px] leading-snug font-semibold group-hover:text-[#0f766e]">
                      {item.title}
                    </div>
                    {item.snippet ? (
                      <p className="text-muted-foreground mt-1.5 line-clamp-2 text-[11px] leading-relaxed">
                        {item.snippet}
                      </p>
                    ) : null}
                  </div>
                </a>
                <div className="flex items-center justify-between gap-2 px-3 pb-3 pt-1">
                  <Link
                    href={`/dashboard/deepspace?prompt=${encodeURIComponent(`Summarize and analyze: ${item.title} (${href})`)}`}
                    prefetch={false}
                    className="inline-flex items-center gap-1 rounded-md border border-[#0f766e]/30 bg-[#0f766e]/10 px-2.5 py-1 text-[10px] font-medium text-[#0f766e] hover:bg-[#0f766e]/20"
                  >
                    <Sparkles size={10} />
                    Ask DeepSpace
                  </Link>
                  <button
                    type="button"
                    disabled={isPinned}
                    onClick={async () => {
                      await workspaceApi.createPin({
                        source_surface: "deepspace",
                        title: item.title.slice(0, 200),
                        excerpt: `${item.snippet || item.title}\n${href}`.slice(0, 4000),
                        tags: ["discover"],
                      });
                      setPinned((prev) => ({ ...prev, [href]: true }));
                    }}
                    className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[10px] font-medium transition ${
                      isPinned
                        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700"
                        : "border-border bg-surface-0/85 text-foreground/80 hover:border-[#0f766e]/40"
                    }`}
                  >
                    <Bookmark size={10} />
                    {isPinned ? "Saved" : "Pin"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </StreamReveal>
  );
}

const DiscoverCardsBlockComponent = defineComponent({
  name: "DiscoverCardsBlock",
  description: "Personalized Discover story cards with HD thumbnails, publisher favicons, Ask DeepSpace, and Save to Pins buttons.",
  props: z.object({
    topic: z.string().optional(),
    items: z.array(
      z.object({
        title: z.string(),
        url: z.string(),
        source: z.string().optional(),
        source_domain: z.string().optional(),
        favicon: z.string().optional(),
        thumbnail: z.string().optional(),
        snippet: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => (
    <DiscoverCardsRenderer
      topic={props.topic}
      items={Array.isArray(props.items) ? props.items : []}
    />
  ),
});

const ActionLinksComponent = defineComponent({
  name: "ActionLinks",
  description: "Quick navigation links to AverQel workspace pages.",
  props: z.object({
    links: z.array(
      z.object({
        label: z.string().optional(),
        href: z.string().optional(),
      }),
    ),
  }),
  component: ({ props }) => {
    const safeLinks = Array.isArray(props.links)
      ? props.links.filter(
          (link): link is { label?: string; href: string } =>
            typeof link?.href === "string" &&
            link.href.startsWith("/dashboard/") &&
            link.href.length > "/dashboard/".length + 2,
        )
      : [];
    if (safeLinks.length === 0) return null;
    return (
      <StreamReveal>
        <div className="flex flex-wrap gap-2 pt-1">
          {safeLinks.map((link, idx) => (
            <Link
              key={`${link.href}-${idx}`}
              href={link.href}
              prefetch={false}
              className="border-border bg-surface-0/90 text-foreground/85 inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-medium transition hover:border-[#0f766e]/40 hover:text-[#0f766e]"
            >
              {link.label || link.href}
              <ArrowUpRight size={12} />
            </Link>
          ))}
        </div>
      </StreamReveal>
    );
  },
});

export const briefingOpenUILibrary = createLibrary({
  root: "BriefingPage",
  components: [
    BriefingPageComponent,
    HeroBannerComponent,
    KpiRowComponent,
    KpiCardComponent,
    SectionGridComponent,
    CardSectionComponent,
    CalloutBannerComponent,
    TabsPanelComponent,
    TabItemComponent,
    TodoListBlockComponent,
    EmailListBlockComponent,
    CalendarListBlockComponent,
    NotificationListBlockComponent,
    ScheduleListBlockComponent,
    PinListBlockComponent,
    BarChartBlockComponent,
    HorizontalBarChartBlockComponent,
    LineChartBlockComponent,
    AreaChartBlockComponent,
    PieChartBlockComponent,
    RadialChartBlockComponent,
    RadarChartBlockComponent,
    FunnelChartBlockComponent,
    SegmentedBarBlockComponent,
    SingleStackedBarBlockComponent,
    ScatterChartBlockComponent,
    HeatmapChartBlockComponent,
    CalendarHeatmapBlockComponent,
    MiniSparklineBlockComponent,
    TagRowBlockComponent,
    ProgressListBlockComponent,
    AccordionBlockComponent,
    DataTableBlockComponent,
    WeatherWidgetBlockComponent,
    NewsFeedBlockComponent,
    DiscoverCardsBlockComponent,
    MarkdownNoteComponent,
    ActionLinksComponent,
  ],
  componentGroups: [
    {
      name: "Layout",
      components: [
        "BriefingPage",
        "HeroBanner",
        "KpiRow",
        "KpiCard",
        "SectionGrid",
        "CardSection",
        "TabsPanel",
        "TabItem",
        "AccordionBlock",
        "CalloutBanner",
      ],
    },
    {
      name: "Workspace Data",
      components: [
        "TodoListBlock",
        "EmailListBlock",
        "CalendarListBlock",
        "NotificationListBlock",
        "ScheduleListBlock",
        "PinListBlock",
        "WeatherWidgetBlock",
        "NewsFeedBlock",
        "DiscoverCardsBlock",
        "TagRowBlock",
      ],
    },
    {
      name: "Charts & Infographics",
      components: [
        "BarChartBlock",
        "HorizontalBarChartBlock",
        "LineChartBlock",
        "AreaChartBlock",
        "PieChartBlock",
        "RadialChartBlock",
        "RadarChartBlock",
        "FunnelChartBlock",
        "SegmentedBarBlock",
        "SingleStackedBarBlock",
        "ScatterChartBlock",
        "HeatmapChartBlock",
        "CalendarHeatmapBlock",
        "MiniSparklineBlock",
        "ProgressListBlock",
        "DataTableBlock",
        "MarkdownNote",
        "ActionLinks",
      ],
    },
  ],
});

/** Generate the exact OpenUI Lang system prompt directly from the live component library. */
export function getBriefingOpenUIPrompt(): string {
  return briefingOpenUILibrary.prompt({
    additionalRules: [
      "Compose the layout freely based on what actually matters in the live snapshot.",
      "Do not emit markdown code fences or prose outside OpenUI Lang assignments.",
      "Only pass real values from the snapshot; never invent emails, tasks, events, or metrics.",
    ],
  });
}
