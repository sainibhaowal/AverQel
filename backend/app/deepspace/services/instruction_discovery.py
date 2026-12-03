"""OpenCode-aligned project instruction discovery (AGENTS.md, CLAUDE.md, GEMINI.md)."""

from __future__ import annotations

from pathlib import Path

INSTRUCTION_FILENAMES: tuple[str, ...] = (
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".cursorrules",
)
MAX_INSTRUCTION_CHARS = 16_000


def discover_workspace_instructions(
    workspace_root: str | Path | None,
    *,
    max_chars: int = MAX_INSTRUCTION_CHARS,
) -> list[dict[str, str]]:
    """Discover instruction files in workspace_root and its parent directories."""
    if not workspace_root:
        return []
    root = Path(workspace_root).expanduser().resolve()
    if not root.exists():
        return []

    seen: set[Path] = set()
    found: list[dict[str, str]] = []
    total_chars = 0

    candidates: list[Path] = [root]
    for parent in root.parents:
        candidates.append(parent)
        if (parent / ".git").exists():
            break

    for directory in reversed(candidates):
        for filename in INSTRUCTION_FILENAMES:
            path = directory / filename
            if path in seen or not path.is_file():
                continue
            seen.add(path)
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if not text:
                continue
            remaining = max_chars - total_chars
            if remaining <= 0:
                return found
            if len(text) > remaining:
                text = text[:remaining].rstrip() + "\n...[truncated]"
            found.append({"path": str(path), "name": filename, "content": text})
            total_chars += len(text)
    return found


def format_workspace_instructions_prompt(workspace_root: str | Path | None) -> str:
    """Format discovered instruction files into a bounded system-context block."""
    items = discover_workspace_instructions(workspace_root)
    if not items:
        return ""
    sections = [
        f"## Workspace instructions ({item['name']})\nSource: {item['path']}\n\n{item['content']}"
        for item in items
    ]
    return "\n\n".join(sections)
