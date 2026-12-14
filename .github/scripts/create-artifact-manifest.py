#!/usr/bin/env python3
"""Validate built desktop assets and write provenance and SHA-256 metadata."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

TARGETS = {
    "linux-x64": ".AppImage",
    "linux-arm64": ".AppImage",
    "linux-x64-deb": ".deb",
    "linux-arm64-deb": ".deb",
    "linux-x64-rpm": ".rpm",
    "linux-arm64-rpm": ".rpm",
    "windows-x64": ".exe",
    "windows-arm64": ".exe",
    "macos-x64": ".dmg",
    "macos-arm64": ".dmg",
    "macos-universal": ".dmg",
}


def build_manifest(tag: str, source_sha: str, artifact_dir: Path) -> dict[str, object]:
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("tag must use canonical vMAJOR.MINOR.PATCH form")
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("source SHA must be a full lowercase commit SHA")
    files = sorted(path for path in artifact_dir.iterdir() if path.is_file())
    selected: dict[str, Path] = {}
    for path in files:
        for target, suffix in TARGETS.items():
            if path.name.startswith(f"{target}-") and path.name.endswith(suffix):
                if target in selected:
                    raise ValueError(f"duplicate asset for target {target}")
                selected[target] = path
                break
    if set(selected) != set(TARGETS):
        missing = sorted(set(TARGETS) - set(selected))
        extra = sorted(set(selected) - set(TARGETS))
        raise ValueError(
            f"release asset set mismatch: missing={missing}, extra={extra}"
        )
    entries = []
    for target, path in sorted(selected.items()):
        content = path.read_bytes()
        entries.append(
            {
                "target": target,
                "name": path.name,
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    return {"tag": tag, "source_sha": source_sha, "artifacts": entries}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = build_manifest(args.tag, args.source_sha, args.artifact_dir)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
