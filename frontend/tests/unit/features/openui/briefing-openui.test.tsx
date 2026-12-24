import { describe, expect, it } from "vitest";
import {
  briefingOpenUILibrary,
  getBriefingOpenUIPrompt,
} from "@/features/openui";

describe("briefingOpenUILibrary", () => {
  it("exposes root BriefingPage and required workspace components", () => {
    expect(briefingOpenUILibrary.root).toBe("BriefingPage");
    const names = Object.keys(briefingOpenUILibrary.components);
    for (const required of [
      "BriefingPage",
      "HeroBanner",
      "KpiRow",
      "KpiCard",
      "CardSection",
      "CalloutBanner",
      "TabsPanel",
      "TabItem",
      "TodoListBlock",
      "EmailListBlock",
      "CalendarListBlock",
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
      "TagRowBlock",
      "ProgressListBlock",
      "AccordionBlock",
      "DataTableBlock",
      "WeatherWidgetBlock",
      "NewsFeedBlock",
      "DiscoverCardsBlock",
      "ActionLinks",
    ]) {
      expect(names).toContain(required);
    }
  });

  it("generates a real library-driven OpenUI Lang prompt", () => {
    const prompt = getBriefingOpenUIPrompt();
    expect(prompt).toContain("BriefingPage");
    expect(prompt).toContain("EmailListBlock");
    expect(prompt).toContain("BarChartBlock");
    expect(prompt).toContain("PieChartBlock");
  });
});
