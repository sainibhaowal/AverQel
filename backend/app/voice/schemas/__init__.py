"""Pydantic schemas for Aevora Voice Assistant endpoints."""

from app.voice.schemas.aevora import (
    AevoraFileEditRequest,
    AevoraFileWriteRequest,
    AevoraFolderCreateRequest,
    AevoraPathMoveRequest,
    AevoraSessionCreateRequest,
    AevoraSessionUpdateRequest,
    VoiceIdentityResponse,
    VoiceSynthesizeRequest,
)

__all__ = [
    "AevoraFileEditRequest",
    "AevoraFileWriteRequest",
    "AevoraFolderCreateRequest",
    "AevoraPathMoveRequest",
    "AevoraSessionCreateRequest",
    "AevoraSessionUpdateRequest",
    "VoiceIdentityResponse",
    "VoiceSynthesizeRequest",
]
