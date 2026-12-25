import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

function expandLocalCssImports(filePath: string): string {
  const content = readFileSync(filePath, "utf8");
  const baseDir = dirname(filePath);
  return content.replace(/@import\s+["']((?:\.\.\/styles\/|\.\/)[^"']+\.css)["'];/g, (_, relPath: string) => {
    const resolved = resolve(baseDir, relPath);
    if (resolved.includes("/styles/")) {
      return expandLocalCssImports(resolved);
    }
    return `@import "${relPath}";`;
  });
}

/**
 * Reads `app/globals.css` and recursively expands local `styles/**` `@import`
 * directives so style-contract unit tests inspect the real combined stylesheet.
 */
export function readGlobalStyles(): string {
  return expandLocalCssImports(resolve(process.cwd(), "app/globals.css"));
}
