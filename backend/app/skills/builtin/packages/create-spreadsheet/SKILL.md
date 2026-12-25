---
name: Create Spreadsheet
description: Build clean XLSX/CSV spreadsheets with clear schemas, live formulas, totals, and formatted summaries.
category: data
version: 1.0.0
tags: [xlsx, csv, spreadsheet, analysis]
---

# Create Spreadsheet

When asked to create or analyze a spreadsheet in AverQel:

1. Place raw data on a dedicated sheet and put summaries, KPIs, or charts on a separate **Summary** sheet.
2. Use explicit column names with units (e.g. `revenue_usd`, `date_iso`) and keep one value per cell.
3. Prefer live formulas (`SUM`, `AVERAGE`, `COUNTIF`, etc.) over hardcoded totals whenever generating `.xlsx`.
4. Freeze header rows, apply sensible column widths, and format currency/percentage/date columns consistently.
5. Call out any missing values, duplicates, or outliers discovered during processing.
