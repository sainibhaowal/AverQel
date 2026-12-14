#!/usr/bin/env python3
"""Write the per-version changelog file VERSION/v<version>.md.

Release Please maintains the cumulative VERSION/CHANGELOG.md. This script
extracts the section for the pending release version and stores it as a
standalone notes file, matching the historical VERSION/vX.Y.Z.md files.
It is idempotent: unchanged content produces no write.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+\Z")


def extract_version_section(changelog: str, version: str) -> str:
    heading = re.compile(rf"^## \[?{re.escape(version)}\]?(?=\s|\(|$)", re.MULTILINE)
    match = heading.search(changelog)
    if match is None:
        raise ValueError(f"no changelog section found for version {version}")
    next_heading = re.compile(r"^## \[", re.MULTILINE).search(changelog, match.end())
    end = next_heading.start() if next_heading else len(changelog)
    section = changelog[match.start() : end].strip() + "\n"
    lines = section.splitlines(keepends=True)
    if lines and lines[0].startswith("## "):
        lines[0] = "# " + lines[0][3:]
    return "".join(lines)


def main() -> int:
    version = (ROOT / "VERSION/VERSION.txt").read_text(encoding="utf-8").strip()
    if not VERSION_PATTERN.fullmatch(version):
        print(f"invalid version in VERSION/VERSION.txt: {version!r}", file=sys.stderr)
        return 1
    changelog = (ROOT / "VERSION/CHANGELOG.md").read_text(encoding="utf-8")
    try:
        content = extract_version_section(changelog, version)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    target = ROOT / "VERSION" / f"v{version}.md"
    if target.exists() and target.read_text(encoding="utf-8") == content:
        print(f"{target.relative_to(ROOT)} is already up to date")
        return 0
    target.write_text(content, encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
