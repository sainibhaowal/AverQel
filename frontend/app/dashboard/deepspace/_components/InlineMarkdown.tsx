"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export default function InlineMarkdown({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{ p: ({ children }) => <>{children}</> }}
    >
      {content}
    </ReactMarkdown>
  );
}
