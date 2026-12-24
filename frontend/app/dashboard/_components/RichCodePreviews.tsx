"use client";

import { Check, Copy } from "lucide-react";
import { memo, useState } from "react";

export function buildRichWidgetHtml(
  rawHtml: string,
  widgetId: string,
  messageType: string,
): string {
  const trimmed = rawHtml.trim();
  const hasHtmlShell = /<!doctype|<html[\s>]/i.test(trimmed);
  const isStandaloneSvg = /^<svg[\s>]/i.test(trimmed);
  const cspMeta = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'" />`;
  const errorGuardScript = `<script>(function(){window.addEventListener("error",function(e){if(e&&typeof e.preventDefault==="function"){e.preventDefault();}});window.addEventListener("unhandledrejection",function(e){if(e&&typeof e.preventDefault==="function"){e.preventDefault();}});})();</script>`;
  const resizeScript = `<script>
(function(){
  var id = ${JSON.stringify(widgetId)};
  function post(){
    try {
      var h = Math.max(
        document.body ? document.body.scrollHeight : 0,
        document.documentElement ? document.documentElement.scrollHeight : 0
      );
      window.parent.postMessage({ type: ${JSON.stringify(messageType)}, id: id, height: h }, "*");
    } catch (_) {}
  }
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(post).observe(document.documentElement);
  }
  window.addEventListener("load", post);
  setTimeout(post, 60);
  setTimeout(post, 250);
})();
</script>`;

  const baseStyles = `<style>
  :root {
    color-scheme: dark;
    --bg-surface: rgba(255, 255, 255, 0.035);
    --bg-elevated: rgba(255, 255, 255, 0.06);
    --border-subtle: rgba(255, 255, 255, 0.1);
    --text-primary: #e8edf4;
    --text-muted: #9ca3af;
    --accent: #83b5ff;
    --success: #34d399;
    --warning: #fbbf24;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: transparent;
    color: var(--text-primary);
    font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    text-rendering: optimizeLegibility;
  }
  svg { shape-rendering: geometricPrecision; max-width: 100%; height: auto; display: block; overflow: visible; }
  body {
    padding: ${isStandaloneSvg ? "24px" : "14px"};
    ${
      isStandaloneSvg
        ? "min-height: max(220px, 100vh); display: flex; align-items: center; justify-content: center;"
        : ""
    }
  }
  ${isStandaloneSvg ? "svg { max-height: 520px; }" : ""}
  h1, h2, h3, h4 { margin: 0 0 8px; color: var(--text-primary); letter-spacing: -0.01em; }
  p { margin: 0 0 8px; }
  button, input, select, textarea { font: inherit; color: inherit; }
  .bento { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
  .card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 14px;
    padding: 14px;
  }
  .muted { color: var(--text-muted); font-size: 12px; }
  .kpi { font-size: 26px; font-weight: 700; letter-spacing: -0.02em; }
  .pill {
    display: inline-flex;
    align-items: center;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    border: 1px solid var(--border-subtle);
    background: var(--bg-elevated);
  }
</style>`;

  if (hasHtmlShell) {
    let html = trimmed;
    if (/<head\b[^>]*>/i.test(html)) {
      html = html.replace(/<head\b[^>]*>/i, (head) => `${head}\n${cspMeta}\n${errorGuardScript}`);
    } else if (/<html\b[^>]*>/i.test(html)) {
      html = html.replace(/<html\b[^>]*>/i, (root) => `${root}\n<head>${cspMeta}\n${errorGuardScript}</head>`);
    } else {
      html = html.replace(/^(<!doctype[^>]*>\s*)/i, `$1${cspMeta}\n${errorGuardScript}\n`);
      if (!html.includes(cspMeta)) html = `${cspMeta}\n${errorGuardScript}\n${html}`;
    }
    if (/<\/body>/i.test(html)) {
      return html.replace(/<\/body>/i, `${resizeScript}</body>`);
    }
    return `${html}${resizeScript}`;
  }

  return `<!doctype html>
<html>
<head>
<meta charset="utf-8" />
${cspMeta}
${errorGuardScript}
<meta name="viewport" content="width=device-width, initial-scale=1" />
${baseStyles}
</head>
<body>
${trimmed}
${resizeScript}
</body>
</html>`;
}

export function isAsciiDiagram(source: string): boolean {
  const lines = source.split("\n").filter((line) => line.trim());
  if (lines.length < 3) return false;
  const structuralLines = lines.filter(
    (line) => /[│┌┐└┘├┤┬┴─]/.test(line) || /^\s*(?:\+[-=+]{2,}\+|\|[-=|]{2,}\|)\s*$/.test(line),
  ).length;
  const hasFlow = lines.some(
    (line) => /(?:↓|↑|←|→|-->|<-)/.test(line) || /^\s*(?:\||v|\^)\s*$/.test(line),
  );
  return structuralLines >= 2 && hasFlow;
}

export const AsciiDiagramPreview = memo(function AsciiDiagramPreview({ source }: { source: string }) {
  const [copied, setCopied] = useState(false);

  const copySource = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section
      data-testid="ascii-diagram-preview"
      className="group relative my-4 overflow-hidden rounded-xl border border-slate-300 bg-slate-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.8)] dark:border-white/10 dark:bg-black/25 dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.03)]"
    >
      <div className="absolute top-3 right-3 z-10 opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100">
        <button
          type="button"
          onClick={() => void copySource()}
          className="visual-block-action inline-flex h-8 w-8 items-center justify-center rounded-lg"
          aria-label="Copy ASCII diagram"
          title={copied ? "Copied" : "Copy ASCII diagram"}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
        </button>
      </div>
      <div className="overflow-x-auto p-5 sm:p-6">
        <pre className="m-0 w-max min-w-full font-mono text-[11px] leading-6 whitespace-pre text-slate-800 [font-variant-ligatures:none] sm:text-xs dark:text-cyan-100">
          <code>{source}</code>
        </pre>
      </div>
    </section>
  );
});

export const DiffPreview = memo(function DiffPreview({ source }: { source: string }) {
  return (
    <pre
      data-testid="diff-preview"
      className="my-4 overflow-x-auto rounded-xl border border-white/10 bg-black/30 py-3 text-xs leading-6"
    >
      <code className="block min-w-max font-mono">
        {source.split("\n").map((line, index) => {
          const tone =
            line.startsWith("+++") ||
            line.startsWith("---") ||
            line.startsWith("diff ") ||
            line.startsWith("index ")
              ? "text-violet-200"
              : line.startsWith("@@")
                ? "bg-cyan-300/10 text-cyan-100"
                : line.startsWith("+")
                  ? "bg-emerald-300/10 text-emerald-100"
                  : line.startsWith("-")
                    ? "bg-rose-300/10 text-rose-100"
                    : "text-cyan-100";
          return (
            <span key={`${index}-${line}`} className={`block min-h-6 px-4 ${tone}`}>
              {line || " "}
            </span>
          );
        })}
      </code>
    </pre>
  );
});
