"""Strict parser and validator for Agent Skills ``SKILL.md`` files.

Supports standard YAML frontmatter delimited by ``---`` followed by the
Markdown instruction body. Uses a minimal safe parser so untrusted input never
executes arbitrary YAML constructors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_SKILL_BYTES = 128 * 1024  # 128 KiB hard limit per SKILL.md file
MAX_BODY_CHARS = 32_000
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")


@dataclass(frozen=True)
class ParsedSkill:
    """Validated ``SKILL.md`` metadata and instruction body."""

    slug: str
    name: str
    description: str
    body: str
    category: str = "general"
    tags: tuple[str, ...] = field(default_factory=tuple)
    version: str = "1.0.0"
    raw_content: str = ""


def normalize_slug(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", (raw or "").strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug[:64].strip("-")


def _strip_quotes(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1].strip()
    return text


def _parse_frontmatter(block: str) -> dict[str, object]:
    """Parse flat key/value and list entries from a SKILL.md frontmatter block."""
    data: dict[str, object] = {}
    current_list_key: str | None = None
    for raw_line in block.splitlines():
        line = raw_line.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.lstrip().startswith("- ") and current_list_key:
            items = data.setdefault(current_list_key, [])
            if isinstance(items, list):
                item = _strip_quotes(line.lstrip()[2:])
                if item:
                    items.append(item)
            continue
        if ":" not in line:
            current_list_key = None
            continue
        key, _, rest = line.partition(":")
        key = key.strip().lower().replace("-", "_")
        value = rest.strip()
        if not value:
            data[key] = []
            current_list_key = key
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key] = [_strip_quotes(part) for part in inner.split(",") if _strip_quotes(part)]
            current_list_key = None
        else:
            data[key] = _strip_quotes(value)
            current_list_key = None
    return data


def parse_skill_markdown(raw_content: str, *, fallback_slug: str | None = None) -> ParsedSkill:
    """Parse and validate a ``SKILL.md`` document. Raises ``ValueError`` if invalid."""
    if not isinstance(raw_content, str):
        raise ValueError("SKILL.md content must be text.")
    encoded = raw_content.encode("utf-8")
    if len(encoded) > MAX_SKILL_BYTES:
        raise ValueError(f"SKILL.md exceeds the {MAX_SKILL_BYTES // 1024} KiB size limit.")

    text = raw_content.replace("\r\n", "\n").lstrip("\ufeff")
    frontmatter: dict[str, object] = {}
    body = text

    if text.startswith("---\n"):
        closing = text.find("\n---\n", 4)
        if closing == -1:
            raise ValueError("SKILL.md frontmatter is missing its closing '---' marker.")
        frontmatter = _parse_frontmatter(text[4:closing])
        body = text[closing + 5 :].strip()
    else:
        body = text.strip()

    if not body:
        raise ValueError("SKILL.md must include an instruction body after the frontmatter.")
    if len(body) > MAX_BODY_CHARS:
        raise ValueError(f"SKILL.md body exceeds {MAX_BODY_CHARS} characters.")

    raw_name = str(frontmatter.get("name") or fallback_slug or "").strip()
    if not raw_name:
        raise ValueError("SKILL.md frontmatter must include a 'name' field.")
    name = raw_name[:120]

    raw_slug = str(frontmatter.get("slug") or fallback_slug or name)
    slug = normalize_slug(raw_slug)
    if not SLUG_PATTERN.fullmatch(slug):
        raise ValueError("Skill slug must be 3-64 lowercase letters, digits, or hyphens.")

    description = str(frontmatter.get("description") or "").strip()[:400]
    if not description:
        first_line = next(
            (ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()),
            name,
        )
        description = first_line[:400]

    category = normalize_slug(str(frontmatter.get("category") or "general")) or "general"
    version = str(frontmatter.get("version") or "1.0.0").strip()[:32] or "1.0.0"

    raw_tags = frontmatter.get("tags")
    tags: tuple[str, ...] = ()
    if isinstance(raw_tags, list):
        tags = tuple(
            dict.fromkeys(
                normalize_slug(str(item)) for item in raw_tags if normalize_slug(str(item))
            )
        )[:12]

    return ParsedSkill(
        slug=slug,
        name=name,
        description=description,
        body=body,
        category=category,
        tags=tags,
        version=version,
        raw_content=text.strip() + "\n",
    )


def render_skill_markdown(
    *,
    name: str,
    description: str,
    body: str,
    category: str = "general",
    tags: list[str] | tuple[str, ...] = (),
    version: str = "1.0.0",
) -> str:
    """Render clean ``SKILL.md`` markdown with standard frontmatter."""
    lines = [
        "---",
        f"name: {name.strip()}",
        f"description: {description.strip()}",
        f"category: {normalize_slug(category) or 'general'}",
        f"version: {version.strip() or '1.0.0'}",
    ]
    cleaned_tags = [normalize_slug(tag) for tag in tags if normalize_slug(tag)]
    if cleaned_tags:
        lines.append(f"tags: [{', '.join(dict.fromkeys(cleaned_tags))}]")
    lines.extend(["---", "", body.strip(), ""])
    return "\n".join(lines)
