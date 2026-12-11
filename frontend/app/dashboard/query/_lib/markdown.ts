/**
 * Small, shared cleanup for answer Markdown before it reaches the renderer.
 *
 * The renderer itself is intentionally delegated to react-markdown. These
 * normalizations only repair common model formatting mistakes that would make
 * otherwise valid Markdown unreadable while an answer is streaming.
 */
export function normalizeMarkdown(content: string): string {
  if (!content) return "";

  const unwrapped = unwrapMarkdownFence(content).replace(/\r\n?/g, "\n");
  const next = unwrapped
    .split(/(```[\s\S]*?```)/g)
    .map((segment, index) => (index % 2 === 1 ? segment : normalizeMarkdownText(segment)))
    .join("");

  const lines = next.split("\n");
  const compacted: string[] = [];
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index] ?? "";
    const previous = compacted[compacted.length - 1] ?? "";
    const following = lines[index + 1] ?? "";
    if (
      line.trim() === "" &&
      previous.includes("|") &&
      following.includes("|") &&
      (isTableSeparator(previous) || isTableSeparator(following))
    ) {
      continue;
    }
    compacted.push(line);
  }

  for (let i = 1; i < compacted.length; i += 1) {
    const cur = compacted[i]?.trim() ?? "";
    if (/^\|(?:\s*:?-{2,}:?\s*\|)+$/.test(cur)) {
      const headerCols = countPipeCells(compacted[i - 1] ?? "");
      const sepCols = countPipeCells(cur);
      if (headerCols > 1 && sepCols > 0 && sepCols < headerCols) {
        compacted[i] = `|${Array.from({ length: headerCols }, () => " --- ").join("|")}|`;
      }
    }
  }

  return compacted
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function countPipeCells(line: string): number {
  const trimmed = line.trim();
  if (!trimmed.startsWith("|") || !trimmed.endsWith("|")) return 0;
  return trimmed.slice(1, -1).split("|").length;
}

function normalizeMarkdownText(content: string): string {
  return (
    content
      // Providers frequently emit HTML line breaks in otherwise plain Markdown.
      .replace(/<br\s*\/?\s*>/gi, "\n")
      .replace(/([^#\n])(#{1,6}\s)/g, "$1\n\n$2")
      .replace(/(^|\n)\s*\\\|/g, "$1|")
      .split("\n")
      .map((line) => line.replace(/^(\s*)#\s*\|/, "$1| # |"))
      .map(repairDanglingStrongMarker)
      .flatMap((line) => {
        if (line.trim() === "|") return [];
        const recoveredTable = recoverCompactTable(line);
        if (recoveredTable) return recoveredTable.split("\n");

        const trimmed = line.trim();
        if (!trimmed.startsWith("|")) return [line];

        // Repair compact tables such as `| A | B | | --- | --- | | 1 | 2 |`.
        if (/\|\s*\|\s*:?-{2,}:?\s*\|/.test(line)) {
          return line.replace(/\|\s*\|/g, "|\n|").split("\n");
        }
        return [line.replace(/\|\|/g, "|\n|").replace(/\|\s+\|(?=\s*:?-{2,})/g, "|\n|")];
      })
      .join("\n")
      .split("\n")
      .map(repairDanglingStrongMarker)
      .join("\n")
  );
}

function repairDanglingStrongMarker(line: string): string {
  if (line.includes("|")) {
    return repairPipeDelimitedLine(line);
  }

  return repairStrongMarkersOutsideCode(line);
}

function repairStrongMarkersOutsideCode(line: string): string {
  const segments = line.split(/(`+[^`]*`+)/g);
  return segments
    .map((segment, index) => (index % 2 === 1 ? segment : repairStrongMarkerText(segment)))
    .join("");
}

function repairPipeDelimitedLine(line: string): string {
  const parts: string[] = [];
  let segmentStart = 0;
  let codeTicks = 0;

  for (let index = 0; index < line.length; ) {
    if (line[index] === "`") {
      let end = index + 1;
      while (end < line.length && line[end] === "`") end += 1;
      const runLength = end - index;
      if (codeTicks === 0) codeTicks = runLength;
      else if (runLength === codeTicks) codeTicks = 0;
      index = end;
      continue;
    }
    if (line[index] === "|" && codeTicks === 0) {
      // Do not recurse once per table cell. Provider output can contain many
      // thousands of pipes and previously overflowed the browser call stack.
      parts.push(repairStrongMarkersOutsideCode(line.slice(segmentStart, index)));
      segmentStart = index + 1;
    }
    index += 1;
  }

  parts.push(repairStrongMarkersOutsideCode(line.slice(segmentStart)));
  return parts.join("|");
}

function repairStrongMarkerText(text: string): string {
  const markers = [...text.matchAll(/(?<!\\)(?:\*\*|__)/g)];
  if (markers.length === 0) return text;

  const unmatched: number[] = [];
  const openMarkers: Array<{ index: number; value: string }> = [];
  for (const marker of markers) {
    const index = marker.index ?? -1;
    if (index < 0) continue;
    const value = marker[0];
    const before = text[index - 1] ?? "";
    const after = text[index + value.length] ?? "";
    const canOpen =
      (!before || /\s/.test(before) || "([{\"'“‘—–-|".includes(before)) &&
      Boolean(after) &&
      !/\s/.test(after);
    const canClose =
      Boolean(before) &&
      !/\s/.test(before) &&
      (!after || /\s/.test(after) || ".,!?;:)]}\"'”’—–-|".includes(after));

    if (canClose && openMarkers.length) {
      const opening = openMarkers.pop()!;
      if (opening.value !== value) {
        unmatched.push(opening.index, index);
      }
      continue;
    }
    if (canOpen) openMarkers.push({ index, value });
    else unmatched.push(index);
  }
  unmatched.push(...openMarkers.map(({ index }) => index));

  return unmatched
    .sort((left, right) => right - left)
    .reduce((result, index) => `${result.slice(0, index)}${result.slice(index + 2)}`, text);
}

/**
 * Recover a table whose rows were concatenated into one provider paragraph.
 * This only runs when a real Markdown separator row is present, so ordinary
 * prose containing pipes is left untouched.
 */
function recoverCompactTable(line: string): string | null {
  if (!line.trim().startsWith("|")) return null;

  const separator = line.match(/(?:^|\|)\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?/);
  if (!separator || separator.index === undefined) return null;

  const header = pipeCells(line.slice(0, separator.index));
  if (header.length < 2) return null;

  const remainder = pipeCells(line.slice(separator.index + separator[0].length));
  if (remainder.length > 0 && remainder.length % header.length !== 0) return null;

  const rows = [`| ${header.join(" | ")} |`, `| ${header.map(() => "---").join(" | ")} |`];
  for (let index = 0; index < remainder.length; index += header.length) {
    rows.push(`| ${remainder.slice(index, index + header.length).join(" | ")} |`);
  }
  return rows.join("\n");
}

function pipeCells(value: string): string[] {
  return value
    .split("|")
    .map((cell) => cell.trim())
    .filter(Boolean);
}

function unwrapMarkdownFence(content: string): string {
  const trimmed = content.trim();
  const match = trimmed.match(/^```(?:markdown|md)\s*\n([\s\S]*?)\n?```$/i);
  return match ? match[1]!.trim() : content;
}

function isTableSeparator(line: string): boolean {
  return /^\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$/.test(line.trim());
}
