"""Stage 2 hybrid semantic retrieval helpers using cosine similarity and RRF fusion.

Zero external runtime dependencies: when embeddings are supplied (e.g. from
PostgreSQL ``pgvector`` or a local ONNX embedding provider), Stage 2 ranks
skills semantically and fuses the result with Stage 1 lexical rankings via
Reciprocal Rank Fusion (RRF). When embeddings are unavailable, callers fall
back cleanly to Stage 1 with zero latency penalty.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from app.skills.parser import ParsedSkill
from app.skills.services.retriever import (
    DEFAULT_TOP_K,
    MIN_MATCH_SCORE,
    SkillMatch,
    retrieve_relevant_skills,
)

DEFAULT_RRF_K = 60
DEFAULT_MIN_COSINE = 0.25


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two numeric vectors (0.0 on empty/mismatch)."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b, strict=True):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def reciprocal_rank_fusion(
    *ranked_lists: Sequence[SkillMatch],
    k: int = DEFAULT_RRF_K,
    top_k: int = DEFAULT_TOP_K,
) -> list[SkillMatch]:
    """Fuse multiple ranked skill lists using Reciprocal Rank Fusion (RRF)."""
    scores: dict[str, float] = {}
    by_slug: dict[str, ParsedSkill] = {}
    for ranking in ranked_lists:
        for rank_idx, match in enumerate(ranking, start=1):
            slug = match.skill.slug
            by_slug[slug] = match.skill
            scores[slug] = scores.get(slug, 0.0) + 1.0 / (k + rank_idx)
    fused = [
        SkillMatch(skill=by_slug[slug], score=round(score, 6)) for slug, score in scores.items()
    ]
    fused.sort(key=lambda item: (-item.score, item.skill.slug))
    return fused[: max(1, top_k)]


def hybrid_retrieve_skills(
    skills: Sequence[ParsedSkill],
    user_query: str,
    *,
    query_embedding: Sequence[float] | None = None,
    skill_embeddings: Mapping[str, Sequence[float]] | None = None,
    top_k: int = DEFAULT_TOP_K,
    min_lexical_score: float = MIN_MATCH_SCORE,
    min_cosine: float = DEFAULT_MIN_COSINE,
) -> list[SkillMatch]:
    """Run Stage 1 lexical retrieval and optionally fuse Stage 2 semantic cosine ranking.

    Falls back purely to Stage 1 when embeddings are omitted.
    """
    if not skills or not (user_query or "").strip():
        return []

    lexical_matches = retrieve_relevant_skills(
        skills,
        user_query,
        top_k=max(top_k * 3, 10),
        min_score=min_lexical_score,
    )

    if not query_embedding or not skill_embeddings:
        return lexical_matches[: max(1, top_k)]

    semantic_matches: list[SkillMatch] = []
    for skill in skills:
        vec = skill_embeddings.get(skill.slug)
        if not vec:
            continue
        sim = cosine_similarity(query_embedding, vec)
        if sim >= min_cosine:
            semantic_matches.append(SkillMatch(skill=skill, score=round(sim, 4)))
    semantic_matches.sort(key=lambda item: (-item.score, item.skill.slug))
    semantic_matches = semantic_matches[: max(top_k * 3, 10)]

    if not semantic_matches:
        return lexical_matches[: max(1, top_k)]
    if not lexical_matches:
        return semantic_matches[: max(1, top_k)]

    return reciprocal_rank_fusion(lexical_matches, semantic_matches, top_k=top_k)
