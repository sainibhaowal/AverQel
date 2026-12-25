"""Pydantic v2 schemas for the AverQel Agent Skills API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SkillSource = Literal["builtin", "custom", "github"]


class SkillSummary(BaseModel):
    slug: str
    name: str
    description: str
    category: str
    tags: list[str]
    version: str
    source: SkillSource
    source_url: str | None = None
    enabled: bool
    is_builtin: bool
    updated_at: datetime | None = None

    model_config = ConfigDict(extra="forbid")


class SkillDetail(SkillSummary):
    body: str
    content_md: str


class SkillListResponse(BaseModel):
    items: list[SkillSummary]
    total: int
    enabled_count: int

    model_config = ConfigDict(extra="forbid")


class SkillCreateRequest(BaseModel):
    content_md: str | None = Field(default=None, max_length=131_072)
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=400)
    category: str | None = Field(default="general", max_length=64)
    tags: list[str] = Field(default_factory=list, max_length=12)
    version: str | None = Field(default="1.0.0", max_length=32)
    body: str | None = Field(default=None, max_length=32_000)
    enabled: bool = True

    model_config = ConfigDict(extra="forbid")


class SkillUpdateRequest(BaseModel):
    enabled: bool | None = None
    content_md: str | None = Field(default=None, max_length=131_072)

    model_config = ConfigDict(extra="forbid")


class SkillGitHubInstallRequest(BaseModel):
    url: str = Field(..., min_length=12, max_length=512)
    enabled: bool = True

    model_config = ConfigDict(extra="forbid")
