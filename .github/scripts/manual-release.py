#!/usr/bin/env python3
"""Generate a reviewed, deterministic changelog for the manual release flow."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG_DIR = ROOT / "CHANGELOGS"
VERSION_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
COMMIT_RE = re.compile(r"^(?P<type>[a-z]+)(?:\([^)]*\))?(?P<breaking>!)?: (?P<subject>.+)$")
CATEGORIES = {
    "feat": "New features",
    "fix": "Bug fixes",
    "perf": "Performance changes",
    "security": "Security changes",
    "docs": "Documentation changes",
    "refactor": "Improvements",
    "revert": "Bug fixes",
    "deps": "Dependencies",
    "dependencies": "Dependencies",
}
ORDER = [
    "Breaking changes",
    "New features",
    "Bug fixes",
    "Security changes",
    "Performance changes",
    "Improvements",
    "Documentation changes",
    "Dependencies",
    "Maintenance",
]


def run(*args: str) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def versions() -> list[tuple[int, int, int, str]]:
    result = []
    for tag in run("git", "tag", "--list", "v*", "--sort=-version:refname").splitlines():
        match = VERSION_RE.fullmatch(tag)
        if match:
            result.append((*map(int, match.groups()), tag))
    return result


def documented_versions() -> list[tuple[int, int, int, str]]:
    result = []
    for path in CHANGELOG_DIR.glob('v*.md'):
        match = VERSION_RE.fullmatch(path.stem)
        if match:
            result.append((*map(int, match.groups()), path.stem))
    return sorted(result, reverse=True)


def next_version() -> tuple[str, str]:
    tags = versions()
    docs = documented_versions()
    current = max(tags + docs, default=(0, 0, 0, ""), key=lambda item: item[:3])
    previous_tag = tags[0][3] if tags else ""
    commits = run("git", "log", "--format=%s", f"{previous_tag}..HEAD" if previous_tag else "HEAD").splitlines()
    level = 0
    for subject in commits:
        match = COMMIT_RE.match(subject)
        if not match:
            continue
        if match.group("breaking") or "BREAKING CHANGE" in subject:
            level = max(level, 2)
        elif match.group("type") == "feat":
            level = max(level, 1)
        elif match.group("type") in {"fix", "perf", "revert", "security"}:
            level = max(level, 0)
    major, minor, patch = current[:3]
    if level == 2:
        major, minor, patch = major + 1, 0, 0
    elif level == 1:
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"v{major}.{minor}.{patch}", previous_tag


def commits(previous: str) -> dict[str, list[tuple[str, str, str, list[str]]]]:
    range_arg = f"{previous}..HEAD" if previous else "HEAD"
    lines = run("git", "log", "--format=%H%x09%s", range_arg).splitlines()
    result = {category: [] for category in ORDER}
    for line in lines:
        sha, subject = line.split("\t", 1)
        match = COMMIT_RE.match(subject)
        commit_type = match.group("type") if match else "chore"
        category = (
            "Breaking changes"
            if match and (match.group("breaking") or "BREAKING CHANGE" in subject)
            else CATEGORIES.get(commit_type, "Maintenance")
        )
        paths = run("git", "show", "--format=", "--name-only", sha).splitlines()
        result[category].append((sha, subject, commit_type, [path for path in paths if path]))
    return result


def render(version: str, previous: str, grouped: dict[str, list[tuple]]) -> str:
    date = dt.date.today().isoformat()
    compare = f"https://github.com/sainibhaowal/AverQel/compare/{previous}...{version}" if previous else ""
    title = f"# [{version.removeprefix('v')}]({compare}) ({date})" if compare else f"# {version.removeprefix('v')} ({date})"
    all_entries = [entry for entries in grouped.values() for entry in entries]
    lines = [title, ""]
    if all_entries:
        populated = [category for category in ORDER if grouped[category]]
        lines += ["### Release summary", "", f"- This release contains {len(all_entries)} change(s) across: {', '.join(populated)}.", ""]

    def paths(entry: tuple) -> list[str]:
        return entry[3] if len(entry) > 3 else []

    def professional_summary(entry: tuple) -> str:
        """Turn a conventional commit into factual, release-ready prose.

        The wording is deliberately deterministic: it improves readability
        without adding claims that are not present in the commit subject.
        """
        _, subject, commit_type = entry[:3]
        match = COMMIT_RE.match(subject)
        detail = match.group("subject").strip() if match else subject.strip()
        detail = re.sub(r"\s+", " ", detail).rstrip(".")
        replacements = {
            "add": "Added",
            "adds": "Added",
            "build": "Built",
            "change": "Changed",
            "changes": "Changed",
            "create": "Created",
            "creates": "Created",
            "deprecate": "Deprecated",
            "deprecates": "Deprecated",
            "document": "Documented",
            "documents": "Documented",
            "enable": "Enabled",
            "enables": "Enabled",
            "fix": "Fixed",
            "improve": "Improved",
            "improves": "Improved",
            "make": "Improved",
            "makes": "Improved",
            "prevent": "Prevented",
            "prevents": "Prevented",
            "remove": "Removed",
            "removes": "Removed",
            "rename": "Renamed",
            "renames": "Renamed",
            "support": "Added support for",
            "supports": "Added support for",
            "update": "Updated",
            "updates": "Updated",
        }
        first, _, remainder = detail.partition(" ")
        if first.lower() in replacements:
            detail = f"{replacements[first.lower()]} {remainder}".strip()
        elif detail and detail[0].islower():
            detail = detail[0].upper() + detail[1:]
        if not detail:
            detail = {
                "feat": "Delivered the requested feature changes",
                "fix": "Delivered the requested bug fix",
                "perf": "Improved runtime performance",
                "security": "Strengthened the security controls",
                "docs": "Updated the product documentation",
                "refactor": "Improved internal implementation quality",
            }.get(commit_type, "Updated the product")
        return detail + "."

    def bullet(entry: tuple) -> str:
        sha = entry[0]
        summary = professional_summary(entry)
        return f"- {summary} ([commit {sha[:8]}](https://github.com/sainibhaowal/AverQel/commit/{sha}))"

    highlights = grouped.get("Breaking changes", []) + grouped.get("New features", []) + grouped.get("Security changes", [])
    if highlights:
        lines += ["### Highlights", ""] + [bullet(entry) for entry in highlights[:5]] + [""]
    for category in ORDER:
        entries = grouped[category]
        if not entries:
            continue
        lines += [f"### {category}", ""]
        lines.extend(bullet(entry) for entry in entries)
        lines.append("")

    migration_entries = [entry for entry in all_entries if any(re.search(r"(^|/)(alembic|migrations?)(/|$)|requirements|pnpm-lock|package(-lock)?\.json", path, re.I) for path in paths(entry))]
    if migration_entries:
        lines += ["### Migrations and compatibility", "", "- Review the following migration or dependency changes before rollout:", ""] + [bullet(entry) for entry in migration_entries] + [""]

    platform_entries = [entry for entry in all_entries if any(re.search(r"applications/desktop|Dockerfile|docker-compose|\.github/workflows|package\.json", path, re.I) for path in paths(entry))]
    if platform_entries:
        lines += ["### Platform and package changes", "", "- Review platform, packaging, or build workflow changes:", ""] + [bullet(entry) for entry in platform_entries] + [""]

    operational_entries = [entry for entry in all_entries if any(re.search(r"(^|/)(ops|deploy|release|\.env)|workflow|compose", path, re.I) for path in paths(entry))]
    if operational_entries:
        lines += ["### Operational impact", "", "- Review the following operational changes and rollout procedures:", ""] + [bullet(entry) for entry in operational_entries] + [""]

    testing_entries = [entry for entry in all_entries if any(re.search(r"(^|/)(tests?|benchmarks?)(/|$)|workflow|ci", path, re.I) for path in paths(entry))]
    if testing_entries:
        lines += ["### Testing and verification", "", "- The following changes include test or automation coverage:", ""] + [bullet(entry) for entry in testing_entries] + [""]
    else:
        lines += ["### Testing and verification", "", "- The manual release workflow requires a successful `CI Passed` check for the exact source commit.", "- Verify the published tag, checksums, manifest, and release assets after publication.", ""]

    limitation_entries = [entry for entry in all_entries if re.search(r"known limitation|unsupported|deprecat|workaround|warning", entry[1], re.I)]
    if limitation_entries:
        lines += ["### Known limitations", ""] + [bullet(entry) for entry in limitation_entries] + [""]
    return "\n".join(lines)


def update_index(version: str, body: str) -> str:
    index = CHANGELOG_DIR / "CHANGELOG.md"
    existing = index.read_text() if index.exists() else "# Changelog\n\nRelease notes are split into one Markdown file per version.\n"
    date = re.search(r"\((\d{4}-\d{2}-\d{2})\)", body)
    date_text = date.group(1) if date else dt.date.today().isoformat()
    entry = f"- [{version.removeprefix('v')} ({date_text})]({version}.md)"
    lines = existing.splitlines()
    if entry not in lines:
        insert = next((i for i, line in enumerate(lines) if line.startswith("- [")), len(lines))
        lines.insert(insert, entry)
    return "\n".join(lines).rstrip() + "\n"


def release_body_from_pr(version: str, pr_body: str) -> str:
    """Convert the reviewed release PR body into the published release note."""
    sections: list[tuple[str, list[str]]] = []
    heading: str | None = None
    content: list[str] = []
    for raw_line in pr_body.splitlines():
        match = re.match(r"^##\s+(.+?)\s*$", raw_line)
        if match:
            if heading is not None:
                sections.append((heading, content))
            heading, content = match.group(1).strip(), []
        elif heading is not None:
            content.append(raw_line)
    if heading is not None:
        sections.append((heading, content))

    lines = [f"# {version.removeprefix('v')}", ""]
    for name, raw_content in sections:
        if name.casefold() == "author checklist":
            continue
        cleaned = re.sub(r"<!--.*?-->", "", "\n".join(raw_content), flags=re.S)
        cleaned_lines = [line.rstrip() for line in cleaned.splitlines()]
        while cleaned_lines and not cleaned_lines[0].strip():
            cleaned_lines.pop(0)
        while cleaned_lines and not cleaned_lines[-1].strip():
            cleaned_lines.pop()
        meaningful = [line.strip() for line in cleaned_lines if line.strip()]
        if not meaningful or all(line.casefold() in {"n/a", "na", "none", "not applicable"} for line in meaningful):
            continue
        lines.extend([f"## {name}", "", *cleaned_lines, ""])
    return "\n".join(lines).rstrip() + "\n"


def release_body_from_prs(version: str, prs: list[dict[str, object]]) -> str:
    """Build release notes from the already merged PR titles and bodies."""
    if not prs:
        raise ValueError("no merged pull requests found since the previous release")
    lines = [f"# {version.removeprefix('v')}", "", "## Pull requests", ""]
    for pr in sorted(prs, key=lambda item: str(item.get("merged_at") or "")):
        number = pr.get("number", "?")
        title = re.sub(r"\s+", " ", str(pr.get("title") or "Untitled change")).strip()
        body = re.sub(r"<!--.*?-->", "", str(pr.get("body") or ""), flags=re.S).strip()
        lines.extend([f"### PR #{number} — {title}", ""])
        lines.extend(body.splitlines() if body else ["No additional description was provided."])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def merged_prs_since(path: Path, previous: str) -> list[dict[str, object]]:
    """Select merged PRs whose merge commits are in the release commit range."""
    raw = path.read_text().strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        records = [item for page in parsed for item in page] if parsed and isinstance(parsed[0], list) else parsed
    except json.JSONDecodeError:
        records = [json.loads(line) for line in raw.splitlines() if line.strip()]
    head = run("git", "rev-parse", "HEAD")

    def is_ancestor(ancestor: str, descendant: str) -> bool:
        return subprocess.run(
            ["git", "merge-base", "--is-ancestor", ancestor, descendant],
            cwd=ROOT,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0

    selected = []
    for item in records:
        if not isinstance(item, dict) or not item.get("merged_at") or not item.get("merge_commit_sha"):
            continue
        merge_sha = str(item["merge_commit_sha"])
        if is_ancestor(merge_sha, head) and (not previous or is_ancestor(previous, merge_sha)):
            selected.append(item)
    return sorted(selected, key=lambda item: str(item.get("merged_at") or ""))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", help="explicit vX.Y.Z version; otherwise calculate it")
    parser.add_argument("--pr-body-file", help="use the reviewed release PR body as the release note")
    parser.add_argument("--pr-data-file", help="JSON or JSONL merged PR data from GitHub")
    args = parser.parse_args()
    calculated, previous = next_version()
    version = args.version or calculated
    if not VERSION_RE.fullmatch(version):
        raise SystemExit("version must match vX.Y.Z")
    if version in {item[3] for item in versions()}:
        raise SystemExit(f"tag already exists: {version}")
    if args.pr_data_file:
        body = release_body_from_prs(version, merged_prs_since(Path(args.pr_data_file), previous))
    elif args.pr_body_file:
        body = release_body_from_pr(version, Path(args.pr_body_file).read_text())
        if body.count("\n## ") == 0:
            raise SystemExit("release PR body has no publishable sections")
    else:
        body = render(version, previous, commits(previous))
    CHANGELOG_DIR.mkdir(exist_ok=True)
    (CHANGELOG_DIR / f"{version}.md").write_text(body)
    (CHANGELOG_DIR / "CHANGELOG.md").write_text(update_index(version, body))
    print(version)


if __name__ == "__main__":
    main()
