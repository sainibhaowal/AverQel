import { normalizeMarkdown } from "@/app/dashboard/deepspace/_lib/markdown";

describe("DeepSpace markdown normalization", () => {
  it("converts a safe details/summary wrapper to the supported collapsible callout", () => {
    const normalized = normalizeMarkdown(
      "<details><summary>Advanced header details</summary>\n\nExtra header guidance.\n\n</details>",
    );

    expect(normalized).toContain("> [!DETAILS] Advanced header details");
    expect(normalized).toContain("> Extra header guidance.");
    expect(normalized).not.toContain("<details>");
  });

  it("handles a research answer with a wide table and sources without recursion", () => {
    const content = `## Latest OpenAI API changes

| Date (2026) | Change | What it means |
| --- | --- | --- |
| Sep 10 | Agents API public beta | Durable sessions and tools. |
| Sep 8 | Prompt-cache diagnostics | Troubleshoot cache misses. |
| Sep 3 | New long-running work controls | Continue tools asynchronously. |

### Sources

[R1] [Changelog](https://developers.openai.com/api/docs/changelog)
[R2] [Release Notes](https://openai.com/products/release-notes/) — search snippet only
[7] [Changelog](https://developers.openai.com/api/docs/changelog)`;

    expect(() => normalizeMarkdown(content)).not.toThrow();
    expect(normalizeMarkdown(content)).toContain("| Date (2026) | Change | What it means |");
  });
  it("recovers a compact two-column table with an embedded separator", () => {
    const normalized = normalizeMarkdown(
      "| Detail | Value ||---| | Current Temp | 18.4 °C || Feels Like | ~18 °C || Conditions | Overcast / Light rain | | Wind | West, 18 km/h | | Humidity | 65% |",
    );

    expect(normalized).toContain("| Detail | Value |");
    expect(normalized).toContain("| --- | --- |");
    expect(normalized).toContain("| Current Temp | 18.4 °C |");
    expect(normalized).toContain("| Conditions | Overcast / Light rain |");
    expect(normalized).not.toContain("||---|");
  });

  it("recovers provider tables whose rows and separator are emitted on one line", () => {
    const normalized = normalizeMarkdown(
      "| Game | Release | Genre | |------|---------| | **Avowed** | Feb 18, 2025 | RPG (Game Pass) | | **Monster Hunter Wilds** | Feb 28, 2025 | Action | | **Battlefield 6** | 2025 | FPS (top player-rated) | | **Cronos: The New Dawn** | Sep 5, 2025 | Horror | | **Borderlands 4** | 2025 | Shooter |",
    );

    expect(normalized).toContain("| Game | Release | Genre |");
    expect(normalized).toContain("| **Avowed** | Feb 18, 2025 | RPG (Game Pass) |");
    expect(normalized).toContain("| **Borderlands 4** | 2025 | Shooter |");
  });

  it("pads a one-cell separator when compact rows clearly match a wider table", () => {
    const normalized = normalizeMarkdown(
      "| Component | Detail | |---| | Core architecture | Transformer + Mixture-of-Experts (MoE) | | How MoE works | A router selectively activates experts for each input. |",
    );

    expect(normalized).toContain("| Component | Detail |");
    expect(normalized).toContain("| --- | --- |");
    expect(normalized).toContain("| Core architecture | Transformer + Mixture-of-Experts (MoE) |");
    expect(normalized).toContain("| How MoE works | A router selectively activates experts for each input. |");
  });

  it("recognizes a one-cell table separator before the first streamed data row", () => {
    const normalized = normalizeMarkdown(
      "## TPU architecture\n\nA short introduction.\n\n| TPU System | Purpose | Key Specs |\n|---|",
    );

    expect(normalized).toContain(
      "A short introduction.\n\n| TPU System | Purpose | Key Specs |\n| --- | --- | --- |",
    );
  });

  it("recovers indexed repository rows when the source omitted the index header", () => {
    const normalized = normalizeMarkdown(
      "| Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |---|------------|--------|------------|--------|--------|----------------|----|----|------------|1 | Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |2 | Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );

    expect(normalized).toContain(
      "| # | Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |",
    );
    expect(normalized).toContain(
      "| 1 | Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |",
    );
    expect(normalized).toContain(
      "| 2 | Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );
  });

  it("joins a table header and separator when a provider inserts a blank line", () => {
    const normalized = normalizeMarkdown(
      "| Section | What's Inside |\n\n|---|---------------| | 1 | **PET Scans** — hospital imaging | | 2 | **Theranostics** — targeted therapy |",
    );

    expect(normalized).toBe(
      "| Section | What's Inside |\n| --- | --- |\n| 1 | **PET Scans** — hospital imaging |\n| 2 | **Theranostics** — targeted therapy |",
    );
  });

  it("repairs compact numbered sources and renders sequential numbering", () => {
    const normalized = normalizeMarkdown(
      "1. **First source** - brave site2. **Second source** - Google site3. **Third source** - Reuters\n\n- supporting detail",
    );

    expect(normalized).toContain("1. **First source**");
    expect(normalized).toContain("2. **Second source**");
    expect(normalized).toContain("3. **Third source**");
    expect(normalized).not.toContain("site2.");
  });

  it("recovers a repository table with an inline separator and rows", () => {
    const normalized = normalizeMarkdown(
      "| Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |---|------------|--------|------------|--------|--------|----------------|----|----|------------|1 | Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |2 | Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );

    expect(normalized).toContain(
      "| Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |",
    );
    expect(normalized).toContain(
      "| Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |",
    );
    expect(normalized).toContain(
      "| Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );
  });
});
