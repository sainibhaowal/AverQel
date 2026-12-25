"use client";

import React from "react";
import { z } from "zod/v4";
import { defineComponent } from "@openuidev/react-lang";
import {
  AreaChart, BarChart, CalendarHeatmap, FunnelChart, HeatmapChart,
  HorizontalBarChart, LineChart, MiniAreaChart, MiniBarChart, MiniLineChart,
  PieChart, RadarChart, RadialChart, ScatterChart, SegmentedBar, SingleStackedBar,
} from "@openuidev/react-ui";
import { StreamReveal } from "./shared";

export const BarChartBlockComponent = defineComponent({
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

export const HorizontalBarChartBlockComponent = defineComponent({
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

export const LineChartBlockComponent = defineComponent({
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

export const AreaChartBlockComponent = defineComponent({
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

export const PieChartBlockComponent = defineComponent({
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

export const RadialChartBlockComponent = defineComponent({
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

export const RadarChartBlockComponent = defineComponent({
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

export const FunnelChartBlockComponent = defineComponent({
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

export const SegmentedBarBlockComponent = defineComponent({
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

export const SingleStackedBarBlockComponent = defineComponent({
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

export const ScatterChartBlockComponent = defineComponent({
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

export const HeatmapChartBlockComponent = defineComponent({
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

export const CalendarHeatmapBlockComponent = defineComponent({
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

export const MiniSparklineBlockComponent = defineComponent({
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
