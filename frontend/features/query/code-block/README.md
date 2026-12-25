# `code-block/`

Pure helper modules extracted from [`CodeBlock.tsx`](../../../app/dashboard/query/_components/CodeBlock.tsx) (keeping `renderHighlightedCode` and `sanitizeMermaidSyntax` re-exported from `CodeBlock.tsx`).

| File | Responsibility |
| --- | --- |
| `theme-and-files.ts` | Layout height constants, shell/variant class resolvers, file descriptor metadata, and blob URL helper |
| `syntax.tsx` | Language keyword sets, lightweight code tokenizer, token colors, and `renderHighlightedCode` |
| `mermaid-utils.ts` | Mermaid syntax sanitization, diagram family classification, SVG bounds measurement, and normalization |
