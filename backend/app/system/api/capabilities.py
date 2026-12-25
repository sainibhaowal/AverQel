from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.schemas.capabilities import (
    CapabilitiesResponse,
    SupportedFormat,
    SystemLimits,
)
from app.core.config import Settings, get_settings
from app.deepspace.services.voice.stt_service import list_local_stt_models
from app.deepspace.services.voice.tts_service import list_local_tts_models
from app.infra.database.session import get_db, set_db_tenant_context
from app.ingestion.services.extractors.router import ExtractorRouter
from app.providers.repositories.configs import ProviderConfigsRepository
from app.providers.services.adapters.voice_api_provider import VOICE_PROVIDER_TYPES
from app.voice.services.aevora.transport.webrtc_transport import is_webrtc_available

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/capabilities", tags=["capabilities"])

_NATIVE_VOICE_PROVIDER_TYPES = VOICE_PROVIDER_TYPES | {"groq", "lmstudio", "ollama"}


def _provider_supports_voice(provider: Any) -> bool:
    metadata = getattr(provider, "metadata_json", None)
    return getattr(provider, "provider_type", None) in _NATIVE_VOICE_PROVIDER_TYPES or bool(
        isinstance(metadata, dict) and metadata.get("supports_voice")
    )


def has_enabled_voice_provider(
    db: Session | None,
    *,
    tenant_id: Any,
    user_id: Any,
) -> bool:
    if db is None or not callable(getattr(db, "execute", None)):
        return False
    try:
        set_db_tenant_context(db, tenant_id)
        providers = ProviderConfigsRepository(db).list_by_tenant(
            tenant_id=tenant_id,
            owner_user_id=user_id,
        )
    except Exception:  # noqa: BLE001
        logger.debug("Voice provider capability lookup skipped", exc_info=True)
        return False
    return any(
        bool(getattr(provider, "enabled", False)) and _provider_supports_voice(provider)
        for provider in providers
    )


def _local_catalog_available(loader: Any) -> bool:
    try:
        return bool(loader())
    except Exception:  # noqa: BLE001
        logger.debug("Local voice model catalog lookup skipped", exc_info=True)
        return False


@router.get("", response_model=CapabilitiesResponse)
def get_capabilities(
    settings: Settings = Depends(get_settings),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CapabilitiesResponse:
    extractor_router = ExtractorRouter(settings=settings)

    supported_formats = [
        SupportedFormat(
            extension=item.extension,
            category=item.category,
            extraction_method=item.extraction_method,
            needs_conversion=item.needs_conversion,
        )
        for item in extractor_router.describe_supported_formats()
    ]

    voice_webrtc_available = _local_catalog_available(is_webrtc_available)
    voice_local_stt_available = _local_catalog_available(list_local_stt_models)
    voice_local_tts_available = _local_catalog_available(list_local_tts_models)
    voice_provider_configured = has_enabled_voice_provider(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    voice_enabled = any(
        (
            voice_webrtc_available,
            voice_local_stt_available,
            voice_local_tts_available,
            voice_provider_configured,
        )
    )

    return CapabilitiesResponse(
        supported_formats=supported_formats,
        ocr_enabled=settings.ocr_enabled,
        vision_enabled=settings.vision_enabled,
        research_enabled=settings.deepspace_research_enabled,
        browser_renderer_enabled=settings.deepspace_research_browser_enabled,
        sandbox_enabled=settings.deepspace_sandbox_enabled,
        voice_enabled=voice_enabled,
        voice_webrtc_available=voice_webrtc_available,
        voice_local_stt_available=voice_local_stt_available,
        voice_local_tts_available=voice_local_tts_available,
        voice_provider_configured=voice_provider_configured,
        limits=SystemLimits(
            max_upload_size_bytes=settings.upload_max_bytes,
            max_tenant_storage_bytes=settings.tenant_max_storage_bytes,
            max_pdf_pages=settings.parser_max_pdf_pages,
            max_text_chars=settings.parser_max_text_chars,
            ocr_max_pages=settings.ocr_max_pages,
            vision_max_pages=settings.vision_max_pages,
        ),
    )
