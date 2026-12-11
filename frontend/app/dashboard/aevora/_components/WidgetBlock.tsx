"use client";

import SharedWidgetBlock from "@/components/markdown/SharedWidgetBlock";

interface WidgetBlockProps {
  source: string;
  language?: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function WidgetBlock({
  source,
  language = "widget",
  streaming = false,
  defaultPreview = true,
}: WidgetBlockProps) {
  return (
    <SharedWidgetBlock
      source={source}
      language={language}
      streaming={streaming}
      defaultPreview={defaultPreview}
      testId="aevora-widget-block"
      heightMessageType="aevora-widget-height"
      downloadPrefix="aevora-widget"
      fullscreenLabel="Expanded Aevora Widget"
      iframeTitle="Aevora Interactive Widget"
    />
  );
}
