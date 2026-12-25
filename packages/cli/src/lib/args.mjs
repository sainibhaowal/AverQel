/** Minimal zero-dependency CLI flag and positional argument parser. */
export function parseArgs(argv) {
  const positionals = [];
  const flags = {};

  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === "--") {
      positionals.push(...argv.slice(i + 1));
      break;
    }
    if (!token.startsWith("--")) {
      if (token === "-h") {
        flags.help = true;
      } else if (token === "-v") {
        flags.version = true;
      } else if (token === "-y") {
        flags.yes = true;
      } else if (token === "-f") {
        flags.follow = true;
      } else {
        positionals.push(token);
      }
      continue;
    }
    const stripped = token.slice(2);
    const eqIndex = stripped.indexOf("=");
    if (eqIndex !== -1) {
      flags[stripped.slice(0, eqIndex)] = stripped.slice(eqIndex + 1);
      continue;
    }
    const next = argv[i + 1];
    if (
      next !== undefined &&
      !next.startsWith("-") &&
      ["env-file", "compose-file", "service", "file", "out", "tail", "url"].includes(stripped)
    ) {
      flags[stripped] = next;
      i += 1;
    } else {
      flags[stripped] = true;
    }
  }

  return {
    command: positionals[0] || "",
    positionals: positionals.slice(1),
    flags,
  };
}
