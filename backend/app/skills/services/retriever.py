"""Fast, zero-latency dynamic skill retriever scaling smoothly to 100+ installed skills.

Scores every enabled ``SKILL.md`` against the user's actual request using
normalized tokens, lightweight stemming, exact slug/name phrase matches, tags,
category cues, and capped body matches. Only strongly matching skills are
promoted with their full instruction body, avoiding prompt bloat and noise.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.skills.parser import ParsedSkill

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")

STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "do",
        "does",
        "for",
        "from",
        "help",
        "how",
        "i",
        "in",
        "into",
        "is",
        "it",
        "make",
        "me",
        "my",
        "need",
        "of",
        "on",
        "or",
        "please",
        "should",
        "some",
        "that",
        "the",
        "this",
        "to",
        "use",
        "using",
        "want",
        "with",
        "would",
        "you",
        "your",
    }
)

# High-precision intent synonyms so natural requests activate the right skill
# even when the user never mentions the skill name directly.
INTENT_ALIASES: dict[str, tuple[str, ...]] = {
    "pdf": ("pdf", "report", "whitepaper", "print", "export"),
    "docx": ("docx", "word", "doc", "memo", "letter"),
    "pptx": ("pptx", "slide", "slides", "deck", "presentation", "powerpoint", "pitch"),
    "spreadsheet": ("spreadsheet", "excel", "xlsx", "csv", "sheet", "table", "pivot"),
    "email": ("email", "emails", "mail", "gmail", "outlook", "inbox", "unread", "triage"),
    "plan": ("plan", "agenda", "schedule", "today", "day", "priorities", "timeblock"),
    "pr": ("pr", "pull", "diff", "review", "commit", "merge", "patch"),
    "research": ("research", "compare", "comparison", "sources", "cite", "investigate", "brief"),
}

MIN_MATCH_SCORE = 3.0
DEFAULT_TOP_K = 3


@dataclass(frozen=True, slots=True)
class SkillMatch:
    """Scored skill match returned by ``retrieve_relevant_skills``."""

    skill: ParsedSkill
    score: float


def _stem(token: str) -> str:
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    return token


def tokenize_query(text: str) -> set[str]:
    """Extract meaningful normalized & stemmed tokens from free text."""
    if not text:
        return set()
    raw_tokens = TOKEN_PATTERN.findall(text.lower())
    out: set[str] = set()
    for token in raw_tokens:
        if len(token) < 2 or token in STOPWORDS:
            continue
        out.add(token)
        out.add(_stem(token))
    return out


def _expand_intent_tokens(query_tokens: set[str]) -> set[str]:
    expanded = set(query_tokens)
    for canonical, aliases in INTENT_ALIASES.items():
        if any(alias in query_tokens for alias in aliases):
            expanded.add(canonical)
            expanded.update(aliases)
    return expanded


def score_skill(skill: ParsedSkill, user_query: str) -> float:
    """Score how strongly ``skill`` matches ``user_query`` (0.0 = no match)."""
    query_lower = (user_query or "").strip().lower()
    if not query_lower:
        return 0.0

    raw_q_tokens = tokenize_query(query_lower)
    if not raw_q_tokens:
        return 0.0
    expanded_q_tokens = _expand_intent_tokens(raw_q_tokens)

    score = 0.0

    # 1) Exact slug or skill name mentioned in request
    slug_phrase = skill.slug.replace("-", " ")
    if skill.slug in query_lower or slug_phrase in query_lower:
        score += 12.0
    name_lower = skill.name.lower()
    if name_lower and name_lower in query_lower:
        score += 12.0

    # 2) Tag matches (strong explicit signal)
    tag_tokens: set[str] = set()
    for tag in skill.tags:
        tag_tokens.update(tokenize_query(tag))
    direct_tag_hits = raw_q_tokens & tag_tokens
    expanded_tag_hits = (expanded_q_tokens - raw_q_tokens) & tag_tokens
    score += len(direct_tag_hits) * 5.0
    score += len(expanded_tag_hits) * 2.5

    # 3) Name token matches
    name_tokens = tokenize_query(skill.name)
    score += len(raw_q_tokens & name_tokens) * 4.0
    score += len((expanded_q_tokens - raw_q_tokens) & name_tokens) * 1.5

    # 4) Category match
    cat_tokens = tokenize_query(skill.category)
    score += len(raw_q_tokens & cat_tokens) * 3.0

    # 5) Description matches
    desc_tokens = tokenize_query(skill.description)
    score += min(len(raw_q_tokens & desc_tokens), 4) * 2.0

    # 6) Body keyword matches (capped so long skills don't dominate short precise ones)
    body_tokens = tokenize_query(skill.body)
    score += min(len(raw_q_tokens & body_tokens), 5) * 0.6

    return round(score, 2)


def retrieve_relevant_skills(
    skills: Sequence[ParsedSkill],
    user_query: str,
    *,
    top_k: int = DEFAULT_TOP_K,
    min_score: float = MIN_MATCH_SCORE,
) -> list[SkillMatch]:
    """Return the highest-scoring enabled skills for ``user_query``."""
    if not skills or not (user_query or "").strip():
        return []
    matches: list[SkillMatch] = []
    for skill in skills:
        s = score_skill(skill, user_query)
        if s >= min_score:
            matches.append(SkillMatch(skill=skill, score=s))
    matches.sort(key=lambda item: (-item.score, item.skill.slug))
    return matches[: max(1, top_k)]
