"""Pydantic request and response models for Aevora Voice Assistant routes."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class VoiceSynthesizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=12000)
    provider_id: uuid.UUID | str | None = Field(default=None)
    model: str | None = Field(default=None, max_length=256)
    voice_name: str | None = Field(default=None, max_length=128)


class VoiceIdentityResponse(BaseModel):
    name: str
    system_instruction: str
    ticket_ttl_seconds: int


class AevoraFolderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(..., min_length=1, max_length=512)


class AevoraPathMoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    src: str = Field(
        ...,
        min_length=1,
        max_length=512,
        validation_alias=AliasChoices("src", "source_path"),
    )
    dst: str = Field(
        ...,
        min_length=1,
        max_length=512,
        validation_alias=AliasChoices("dst", "target_path"),
    )


class AevoraFileEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(..., min_length=1, max_length=512)
    target_text: str = Field(
        ...,
        min_length=1,
        max_length=50000,
        validation_alias=AliasChoices("target_text", "old_text"),
    )
    replacement: str = Field(
        ...,
        max_length=50000,
        validation_alias=AliasChoices("replacement", "new_text"),
    )


class AevoraSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default="New Aevora Session", max_length=200)
    provider_id: str | None = Field(default=None, max_length=128)
    model: str | None = Field(default=None, max_length=256)


class AevoraSessionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    pinned: bool | None = None
    provider_id: str | None = Field(default=None, max_length=128)
    model: str | None = Field(default=None, max_length=256)
    messages: list[dict[str, Any]] | None = None


class AevoraBrowserApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str = Field(pattern="^(approved|denied)$")
    note: str | None = Field(default=None, max_length=1000)


class AevoraFileWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., max_length=200000)
    session_id: uuid.UUID | None = None
