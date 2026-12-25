"use client";

import { createLibrary } from "@openuidev/react-lang";
import {
  BriefingActionsProvider,
  type BriefingEmailActionPayload,
  type BriefingOpenUIActions,
} from "./library/shared";
import {
  BriefingPageComponent,
  CalloutBannerComponent,
  CardSectionComponent,
  HeroBannerComponent,
  KpiCardComponent,
  KpiRowComponent,
  SectionGridComponent,
  TabItemComponent,
  TabsPanelComponent,
} from "./library/layout-blocks";
import {
  CalendarListBlockComponent,
  EmailListBlockComponent,
  NotificationListBlockComponent,
  PinListBlockComponent,
  ScheduleListBlockComponent,
  TodoListBlockComponent,
} from "./library/workspace-blocks";
import {
  AreaChartBlockComponent,
  BarChartBlockComponent,
  CalendarHeatmapBlockComponent,
  FunnelChartBlockComponent,
  HeatmapChartBlockComponent,
  HorizontalBarChartBlockComponent,
  LineChartBlockComponent,
  MiniSparklineBlockComponent,
  PieChartBlockComponent,
  RadarChartBlockComponent,
  RadialChartBlockComponent,
  ScatterChartBlockComponent,
  SegmentedBarBlockComponent,
  SingleStackedBarBlockComponent,
} from "./library/chart-blocks";
import {
  AccordionBlockComponent,
  DataTableBlockComponent,
  MarkdownNoteComponent,
  ProgressListBlockComponent,
  TagRowBlockComponent,
} from "./library/content-blocks";
import { WeatherWidgetBlockComponent } from "./library/weather-widget";
import {
  ActionLinksComponent,
  DiscoverCardsBlockComponent,
  NewsFeedBlockComponent,
} from "./library/feed-and-links";

export { BriefingActionsProvider, type BriefingEmailActionPayload, type BriefingOpenUIActions };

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
