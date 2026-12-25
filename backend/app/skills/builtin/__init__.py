"""Load built-in AverQel ``SKILL.md`` recipes from ``builtin/packages/``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.skills.parser import ParsedSkill, parse_skill_markdown

PACKAGES_DIR = Path(__file__).resolve().parent / "packages"


@lru_cache(maxsize=1)
def load_builtin_skills() -> tuple[ParsedSkill, ...]:
    """Load and validate all bundled built-in ``SKILL.md`` files."""
    if not PACKAGES_DIR.exists():
        return ()
    skills: list[ParsedSkill] = []
    for skill_dir in sorted(PACKAGES_DIR.iterdir()):
        if not skill_dir.is_dir():
            continue
        skill_file = skill_dir / "SKILL.md"
        if not skill_file.is_file():
            continue
        raw = skill_file.read_text(encoding="utf-8")
        skills.append(parse_skill_markdown(raw, fallback_slug=skill_dir.name))
    return tuple(skills)


def get_builtin_skill(slug: str) -> ParsedSkill | None:
    for skill in load_builtin_skills():
        if skill.slug == slug:
            return skill
    return None
