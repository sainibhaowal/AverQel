"""AverQel Agent Skills package (``SKILL.md`` registry, built-ins, and GitHub installer)."""

from app.skills.api import router
from app.skills.parser import ParsedSkill, parse_skill_markdown, render_skill_markdown
from app.skills.services import SkillsRegistryService, format_enabled_skills_prompt

__all__ = [
    "ParsedSkill",
    "SkillsRegistryService",
    "format_enabled_skills_prompt",
    "parse_skill_markdown",
    "render_skill_markdown",
    "router",
]
