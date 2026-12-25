"""Core ProviderManagementService class composing split mixins."""

from __future__ import annotations

from app.providers.services.management.management_service.assignments import AssignmentsMixin
from app.providers.services.management.management_service.configs import ConfigsMixin
from app.providers.services.management.management_service.constants import (
    AuditService,
    ProviderAssignmentsRepository,
    ProviderConfigsRepository,
    ProviderHealthChecksRepository,
    ProviderModelCacheRepository,
    ProviderSecretService,
    Session,
    dataclass,
    field,
)
from app.providers.services.management.management_service.secrets_and_health import (
    SecretsAndHealthMixin,
)


@dataclass(slots=True)
class ProviderManagementService(
    ConfigsMixin,
    SecretsAndHealthMixin,
    AssignmentsMixin,
):
    db: Session
    configs: ProviderConfigsRepository = field(init=False)
    assignments: ProviderAssignmentsRepository = field(init=False)
    cache: ProviderModelCacheRepository = field(init=False)
    secrets: ProviderSecretService = field(init=False)
    health_checks: ProviderHealthChecksRepository = field(init=False)
    audit: AuditService = field(init=False)

    pass
