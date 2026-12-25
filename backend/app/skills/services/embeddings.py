"""Embedding persistence helpers for Agent Skills (Stage 2 semantic retrieval)."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.skills.models.skill import AgentSkill
from app.skills.parser import ParsedSkill

DEFAULT_HASH_DIM = 64
HASH_MODEL_NAME = "averqel-hash-v1"
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def build_skill_embedding_text(skill: ParsedSkill) -> str:
    tags = " ".join(skill.tags)
    return f"{skill.name}\n{skill.slug}\n{skill.category}\n{tags}\n{skill.description}\n{skill.body[:1200]}"


def hash_embedding(text: str, *, dim: int = DEFAULT_HASH_DIM) -> list[float]:
    """Deterministic zero-dependency normalized bag-of-tokens embedding."""
    size = max(8, dim)
    vec = [0.0] * size
    tokens = _TOKEN_RE.findall((text or "").lower())
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest, "little") % size
        sign = 1.0 if (digest[0] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0.0:
        return vec
    return [round(v / norm, 6) for v in vec]


def store_skill_embedding(
    db: Session,
    *,
    row: AgentSkill,
    vector: Sequence[float],
    model_name: str = HASH_MODEL_NAME,
) -> AgentSkill:
    row.embedding_json = [round(float(v), 6) for v in vector]
    row.embedding_model = model_name[:120]
    row.embedding_updated_at = datetime.now(UTC)
    db.flush()
    return row


def load_skill_embeddings(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, list[float]]:
    """Return ``{slug: embedding_vector}`` for all persisted user skills."""
    rows = db.scalars(
        select(AgentSkill).where(
            AgentSkill.tenant_id == tenant_id,
            AgentSkill.user_id == user_id,
            AgentSkill.enabled.is_(True),
            AgentSkill.embedding_json.is_not(None),
        )
    ).all()
    out: dict[str, list[float]] = {}
    for row in rows:
        if isinstance(row.embedding_json, list) and row.embedding_json:
            out[row.slug] = [float(v) for v in row.embedding_json]
    return out
