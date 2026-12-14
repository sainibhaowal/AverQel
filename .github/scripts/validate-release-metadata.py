#!/usr/bin/env python3
"""Validate that a Release Please PR changes only consistent release metadata."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

ALLOWED_FILES = {
    ".release-please-manifest.json",
    "VERSION/VERSION.txt",
    "VERSION/CHANGELOG.md",
}
PER_VERSION_NOTES = re.compile(r"VERSION/v\d+\.\d+\.\d+\.md\Z")
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+\Z")


def validate_release_metadata(
    changed_files: list[str], manifest_text: str, version_text: str, changelog: str
) -> str:
    files = set(changed_files)
    if not files:
        raise ValueError("release PR contains no changed files")
    unexpected = sorted(
        name
        for name in files
        if name not in ALLOWED_FILES and not PER_VERSION_NOTES.fullmatch(name)
    )
    if unexpected:
        raise ValueError(f"release PR contains non-release files: {unexpected}")

    version = version_text.strip()
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"invalid release version: {version!r}")
    manifest = json.loads(manifest_text)
    if manifest != {".": version}:
        raise ValueError("manifest version does not match VERSION/VERSION.txt")

    for name in sorted(files):
        if PER_VERSION_NOTES.fullmatch(name) and name != f"VERSION/v{version}.md":
            raise ValueError(
                f"per-version changelog must be VERSION/v{version}.md, got {name}"
            )

    version_headings = re.findall(
        r"^## \[?(v?\d+\.\d+\.\d+)\]?(?=\s|\(|$)", changelog, re.MULTILINE
    )
    if not version_headings or version_headings[0].removeprefix("v") != version:
        raise ValueError("cumulative changelog does not start with the release version")
    return version


def changed_files(base_ref: str) -> list[str]:
    base = f"origin/{base_ref}"
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", required=True)
    args = parser.parse_args()
    try:
        version = validate_release_metadata(
            changed_files(args.base_ref),
            Path(".release-please-manifest.json").read_text(encoding="utf-8"),
            Path("VERSION/VERSION.txt").read_text(encoding="utf-8"),
            Path("VERSION/CHANGELOG.md").read_text(encoding="utf-8"),
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(f"Release metadata for {version} is consistent; no application code changed.")


if __name__ == "__main__":
    main()
