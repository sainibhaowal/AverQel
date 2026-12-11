"use client";

import SharedWidgetBlock from "@/components/markdown/SharedWidgetBlock";

interface QueryWidgetBlockProps {
  source: string;
  language?: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function QueryWidgetBlock({
  source,
  language = "widget",
  streaming = false,
  defaultPreview = true,
}: QueryWidgetBlockProps) {
  return (
    <SharedWidgetBlock
      source={source}
      language={language}
      streaming={streaming}
      defaultPreview={defaultPreview}
      testId="query-widget-block"
      heightMessageType="query-widget-height"
      downloadPrefix="query-widget"
      fullscreenLabel="Expanded Query Widget"
      iframeTitle="Query Interactive Widget"
    />
  );
}
