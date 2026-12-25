"""Typed attribute base stub for ProviderManagementService mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.observability.services.audit_service import AuditService
    from app.providers.models.provider_config import ProviderConfig
    from app.providers.repositories.assignments import ProviderAssignmentsRepository
    from app.providers.repositories.configs import ProviderConfigsRepository
    from app.providers.repositories.health_checks import ProviderHealthChecksRepository
    from app.providers.repositories.model_cache import ProviderModelCacheRepository
    from app.providers.services.security.secret_service import ProviderSecretService


class ProviderManagementMixinBase:
    """Attribute/method stub so mypy resolves cross-mixin references cleanly."""

    db: Session
    configs: ProviderConfigsRepository
    assignments: ProviderAssignmentsRepository
    cache: ProviderModelCacheRepository
    secrets: ProviderSecretService
    health_checks: ProviderHealthChecksRepository
    audit: AuditService

    def get_provider(
        self, *, tenant_id: Any, provider_config_id: Any, actor_user_id: Any = None
    ) -> ProviderConfig:
        raise NotImplementedError

    def _ensure_split_reranker_provider(
        self,
        *,
        tenant_id: Any,
        source_provider: ProviderConfig,
        existing_reranker: ProviderConfig | None,
    ) -> ProviderConfig:
        raise NotImplementedError

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)
