"use client";

import SharedWidgetBlock from "@/components/markdown/SharedWidgetBlock";

interface DeepSpaceWidgetBlockProps {
  source: string;
  language?: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function DeepSpaceWidgetBlock({
  source,
  language = "widget",
  streaming = false,
  defaultPreview = true,
}: DeepSpaceWidgetBlockProps) {
  return (
    <SharedWidgetBlock
      source={source}
      language={language}
      streaming={streaming}
      defaultPreview={defaultPreview}
      testId="deepspace-widget-block"
      heightMessageType="deepspace-widget-height"
      downloadPrefix="deepspace-widget"
      iframeTitle="DeepSpace Interactive Widget"
    />
  );
}
