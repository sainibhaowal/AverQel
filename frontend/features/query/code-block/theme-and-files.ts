export type CodeFileDescriptor = {
  extension: string;
  mimeType: string;
  baseName: string;
};


export type CodeBlockVariant = "plain" | "mermaid" | "preview";

export const COLLAPSED_BODY_MIN_HEIGHT = 260;
export const COLLAPSED_BODY_MAX_HEIGHT = 560;
export const COLLAPSED_MERMAID_MAX_HEIGHT = 640;
export const MERMAID_PREVIEW_MIN_HEIGHT = 420;
export const MERMAID_PREVIEW_MAX_HEIGHT = 900;
export const MERMAID_EXPORT_ITEM_CLASS =
  "text-foreground rounded-md px-3 py-2 text-left text-xs transition-colors duration-150 enabled:hover:bg-primary/10 enabled:hover:text-primary focus-visible:bg-primary/10 focus-visible:text-primary focus-visible:ring-2 focus-visible:ring-primary/30 focus-visible:outline-none motion-reduce:transition-none disabled:cursor-not-allowed disabled:opacity-40";


export function getCodeBlockVariant(language: string, supportsRichPreview: boolean): CodeBlockVariant {
  if (language === "mermaid") {
    return "mermaid";
  }
  if (supportsRichPreview) {
    return "preview";
  }
  return "plain";
}

export function getShellClasses(variant: CodeBlockVariant) {
  switch (variant) {
    case "mermaid":
      return {
        shell:
          "my-6 overflow-hidden rounded-[1.35rem] border border-primary/20 bg-card shadow-[0_20px_60px_-34px_rgba(var(--primary),0.32)]",
        header:
          "flex flex-wrap items-center justify-between gap-3 border-b border-border/70 bg-muted/45 px-4 py-3",
        label: "text-primary text-[10px] font-semibold tracking-[0.24em] uppercase",
        button:
          "inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/10 px-2.5 py-1.5 text-[11px] font-medium text-primary transition hover:border-primary/50 hover:bg-primary/20 disabled:cursor-not-allowed disabled:opacity-40",
        codeSurface: "overflow-auto bg-muted/20 px-4 py-4 text-sm leading-5",
      };
    case "preview":
      return {
        shell:
          "my-6 overflow-hidden rounded-[1.2rem] border border-border bg-card shadow-[0_18px_44px_-32px_rgba(15,23,42,0.18)]",
        header:
          "flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted/45 px-4 py-3",
        label: "text-muted-foreground text-[10px] font-semibold tracking-[0.22em] uppercase",
        button:
          "inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-[11px] font-medium text-foreground transition hover:bg-muted hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40",
        codeSurface: "overflow-auto bg-card px-4 py-4 text-sm leading-5",
      };
    case "plain":
    default:
      return {
        shell:
          "my-6 overflow-hidden rounded-[0.95rem] border border-border bg-card shadow-[0_12px_30px_-26px_rgba(15,23,42,0.18)]",
        header:
          "flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted/45 px-4 py-3",
        label: "text-muted-foreground text-[10px] font-medium tracking-[0.18em] uppercase",
        button:
          "inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-[11px] font-medium text-foreground transition hover:border-primary/40 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40",
        codeSurface: "overflow-auto bg-card px-4 py-4 text-sm leading-5",
      };
  }
}

export function getCollapsedBodyHeightLimit(language: string): number {
  if (language === "mermaid") {
    return COLLAPSED_MERMAID_MAX_HEIGHT;
  }
  return COLLAPSED_BODY_MAX_HEIGHT;
}

export function getCodeFileDescriptor(language: string, mermaidFamily?: string): CodeFileDescriptor {
  switch (language) {
    case "svg":
      return { extension: "svg", mimeType: "image/svg+xml", baseName: "diagram" };
    case "html":
      return { extension: "html", mimeType: "text/html", baseName: "report" };
    case "xml":
      return { extension: "xml", mimeType: "application/xml", baseName: "document" };
    case "json":
      return { extension: "json", mimeType: "application/json", baseName: "data" };
    case "markdown":
    case "md":
      return { extension: "md", mimeType: "text/markdown", baseName: "notes" };
    case "python":
    case "py":
      return { extension: "py", mimeType: "text/x-python", baseName: "snippet" };
    case "javascript":
    case "js":
      return { extension: "js", mimeType: "text/javascript", baseName: "snippet" };
    case "typescript":
    case "ts":
      return { extension: "ts", mimeType: "text/typescript", baseName: "snippet" };
    case "jsx":
      return { extension: "jsx", mimeType: "text/javascript", baseName: "snippet" };
    case "tsx":
      return { extension: "tsx", mimeType: "text/typescript", baseName: "snippet" };
    case "css":
      return { extension: "css", mimeType: "text/css", baseName: "styles" };
    case "sql":
      return { extension: "sql", mimeType: "application/sql", baseName: "query" };
    case "yaml":
    case "yml":
      return { extension: "yaml", mimeType: "application/yaml", baseName: "config" };
    case "bash":
    case "sh":
      return { extension: "sh", mimeType: "text/x-shellscript", baseName: "script" };
    case "mermaid":
      return {
        extension: "mmd",
        mimeType: "text/plain",
        baseName: mermaidFamily === "classdiagram" ? "class-diagram" : "diagram",
      };
    default:
      return { extension: language || "txt", mimeType: "text/plain", baseName: "snippet" };
  }
}

export function createObjectUrl(content: string, mimeType: string): string {
  return URL.createObjectURL(new Blob([content], { type: `${mimeType};charset=utf-8` }));
}

// FIX: Stable random ID — generated once per mount, never on re-render.
// Mermaid caches renders by ID. The old code used Math.random() on every
// effect run which broke the cache and leaked orphaned SVG elements into the DOM.
