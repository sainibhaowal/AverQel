import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const projectRoot = fileURLToPath(new URL("../", import.meta.url));
const stylesheetPaths = [
  "node_modules/@blocknote/mantine/src/mantineStyles.css",
  "node_modules/@blocknote/mantine/src/blocknoteStyles.css",
];
const imports = [];
const rules = [];
const importRule = /^\s*@import\s+[^;]+;\s*$/gm;

for (const stylesheetPath of stylesheetPaths) {
  const source = readFileSync(new URL(stylesheetPath, `file://${projectRoot}/`), "utf8");
  const body = source.replace(importRule, (statement) => {
    imports.push(statement.trim());
    return "";
  });

  rules.push(body.trim());
}

if (imports.length === 0 || rules.some((body) => /@import\s/.test(body))) {
  throw new Error("Could not prepare BlockNote styles with imports before rules.");
}

const outputPath = new URL("../.generated/blocknote-styles.css", import.meta.url);
mkdirSync(dirname(fileURLToPath(outputPath)), { recursive: true });
writeFileSync(outputPath, `${imports.join("\n")}\n\n${rules.join("\n\n")}\n`);
