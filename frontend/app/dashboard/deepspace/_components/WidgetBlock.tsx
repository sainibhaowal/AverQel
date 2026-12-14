"use client";

import WidgetPreview from "@/components/markdown/WidgetPreview";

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
    <WidgetPreview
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
