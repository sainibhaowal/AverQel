"""ProviderManagementService secret updates and health checks (12 methods)."""

from __future__ import annotations

from app.providers.services.management.management_service._base import ProviderManagementMixinBase
from app.providers.services.management.management_service.constants import (
    MANAGED_EMBEDDINGS_PROVIDER_NAME,
    MANAGED_RERANKER_PROVIDER_NAME,
    MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE,
    ApiError,
    MaskedProviderSecret,
    ProviderAssignment,
    ProviderConfig,
    ProviderModelCache,
    ProviderModelInfo,
    ProviderRegistry,
    get_settings,
    uuid,
)


class SecretsAndHealthMixin(ProviderManagementMixinBase):
    def _create_managed_sentence_transformer_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        display_name: str,
        supports_embeddings: bool,
        supports_reranking: bool,
        default_embedding_model: str | None,
        default_reranker_model: str | None,
        enabled: bool,
    ) -> ProviderConfig:
        row = ProviderConfig(
            tenant_id=tenant_id,
            workspace_id=None,
            owner_user_id=None,
            visibility_scope="system",
            provider_type=MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE,
            display_name=display_name,
            api_base_url=None,
            auth_mode="none",
            enabled=enabled,
            is_local=False,
            supports_chat=False,
            supports_embeddings=supports_embeddings,
            supports_reranking=supports_reranking,
            supports_model_listing=True,
            supports_model_install=False,
            default_chat_model=None,
            default_embedding_model=default_embedding_model,
            default_reranker_model=default_reranker_model,
            timeout_seconds=30,
            priority=100,
            metadata_json={"managed_by_averqel": True},
        )
        return self.configs.create(row)

    def _convert_mixed_provider_to_embeddings(
        self, *, tenant_id: uuid.UUID, provider: ProviderConfig
    ) -> ProviderConfig:
        self.configs.update_fields(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            values={
                "display_name": MANAGED_EMBEDDINGS_PROVIDER_NAME,
                "supports_embeddings": True,
                "supports_reranking": False,
                "default_reranker_model": None,
                "metadata_json": {
                    **dict(provider.metadata_json or {}),
                    "managed_by_averqel": True,
                },
            },
        )
        refreshed: ProviderConfig = self.get_provider(
            tenant_id=tenant_id, provider_config_id=provider.id
        )
        return refreshed

    def _ensure_split_reranker_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        source_provider: ProviderConfig,
        existing_reranker: ProviderConfig | None,
    ) -> ProviderConfig:
        if existing_reranker is not None:
            self.configs.update_fields(
                tenant_id=tenant_id,
                provider_config_id=existing_reranker.id,
                values={
                    "display_name": MANAGED_RERANKER_PROVIDER_NAME,
                    "supports_embeddings": False,
                    "supports_reranking": True,
                    "default_embedding_model": None,
                    "default_reranker_model": existing_reranker.default_reranker_model
                    or source_provider.default_reranker_model
                    or get_settings().reranking_model,
                    "enabled": source_provider.enabled,
                    "metadata_json": {
                        **dict(existing_reranker.metadata_json or {}),
                        "managed_by_averqel": True,
                    },
                },
            )
            refreshed_reranker: ProviderConfig = self.get_provider(
                tenant_id=tenant_id, provider_config_id=existing_reranker.id
            )
            return refreshed_reranker

        return self._create_managed_sentence_transformer_provider(
            tenant_id=tenant_id,
            display_name=MANAGED_RERANKER_PROVIDER_NAME,
            supports_embeddings=False,
            supports_reranking=True,
            default_embedding_model=None,
            default_reranker_model=source_provider.default_reranker_model
            or get_settings().reranking_model,
            enabled=source_provider.enabled,
        )

    def _migrate_reranking_assignments(
        self,
        *,
        tenant_id: uuid.UUID,
        from_provider_id: uuid.UUID,
        to_provider_id: uuid.UUID,
        default_model_name: str | None,
    ) -> None:
        rows = list(
            self.assignments.list_for_provider(
                tenant_id=tenant_id,
                provider_config_id=from_provider_id,
                enabled_only=False,
            )
        )
        for row in rows:
            if row.feature_scope not in {"reranking", "fallback_reranking"}:
                continue
            self.assignments.update_fields(
                tenant_id=tenant_id,
                assignment_id=row.id,
                values={
                    "provider_config_id": to_provider_id,
                    "model_name": row.model_name or default_model_name,
                },
            )

    def _seed_managed_provider_model_cache(
        self, *, tenant_id: uuid.UUID, provider: ProviderConfig
    ) -> None:
        if provider.provider_type != MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE:
            return
        registry = ProviderRegistry(get_settings())
        discovery = registry.get_model_discovery_provider_from_config(provider)
        model_infos: list[ProviderModelInfo] = []
        if provider.supports_embeddings:
            model_infos.extend(list(discovery.list_embedding_models()))
        if provider.supports_reranking:
            model_infos.extend(list(discovery.list_reranker_models()))
        rows = [
            ProviderModelCache(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
                model_name=model.name,
                model_kind=model.kind,
                display_name=model.display_name,
                context_window=model.context_window,
                capabilities_json=dict(model.capabilities),
                is_available=True,
            )
            for model in model_infos
        ]
        self.cache.upsert_models(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            models=rows,
        )
        seen = {(model.model_name, model.model_kind) for model in rows}
        self.cache.purge_stale_models(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            seen_names=seen,
        )

    def delete_or_disable_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        actor_user_id: uuid.UUID,
    ) -> str:
        provider = self.get_provider(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
            actor_user_id=actor_user_id,
        )
        if provider.owner_user_id is not None and provider.owner_user_id != actor_user_id:
            raise ApiError(
                code="PROVIDER_CONFIG_NOT_FOUND",
                message="Provider configuration not found.",
                status_code=404,
            )
        is_managed_builtin = self._is_managed_sentence_transformer_provider(provider)
        provider_assignments = list(
            self.assignments.list_for_provider(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
                enabled_only=False,
            )
        )
        active_assignments = [
            assignment for assignment in provider_assignments if assignment.enabled
        ]
        if active_assignments:
            replacement = self._find_replacement_provider(
                tenant_id=tenant_id,
                provider=provider,
            )
            if replacement is not None:
                for assignment in active_assignments:
                    migrated_model_name = assignment.model_name
                    if assignment.feature_scope == "chat":
                        migrated_model_name = replacement.default_chat_model or migrated_model_name
                    elif assignment.feature_scope == "embeddings":
                        migrated_model_name = (
                            replacement.default_embedding_model or migrated_model_name
                        )
                    self.assignments.update_fields(
                        tenant_id=tenant_id,
                        assignment_id=assignment.id,
                        values={
                            "provider_config_id": replacement.id,
                            "model_name": migrated_model_name,
                            "enabled": True,
                            "priority": replacement.priority,
                        },
                    )
                    self.audit.write_event(
                        tenant_id=tenant_id,
                        actor_user_id=actor_user_id,
                        action="provider.assignment.migrate",
                        resource_type="provider_assignment",
                        resource_id=str(assignment.id),
                        details={
                            "from_provider_config_id": str(provider.id),
                            "to_provider_config_id": str(replacement.id),
                            "feature_scope": assignment.feature_scope,
                        },
                    )
                provider_assignments = [
                    assignment
                    for assignment in provider_assignments
                    if assignment.id not in {active.id for active in active_assignments}
                ]

        for assignment in provider_assignments:
            deleted = self.assignments.delete(
                tenant_id=tenant_id,
                assignment_id=assignment.id,
            )
            if not deleted:
                continue
            self.audit.write_event(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="provider.assignment.delete",
                resource_type="provider_assignment",
                resource_id=str(assignment.id),
                details={
                    "feature_scope": assignment.feature_scope,
                    "provider_config_id": str(provider.id),
                    "reason": "provider_deleted",
                },
            )

        if is_managed_builtin:
            self.configs.disable(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
            )
            self.audit.write_event(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="provider.config.disable",
                resource_type="provider_config",
                resource_id=str(provider.id),
                details={"reason": "managed_provider_delete_requested"},
            )
            return "disabled"

        self.secrets.disconnect_provider(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            actor_user_id=actor_user_id,
        )
        self.configs.delete(tenant_id=tenant_id, provider_config_id=provider.id)
        self.audit.write_event(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="provider.config.delete",
            resource_type="provider_config",
            resource_id=str(provider.id),
            details={},
        )
        return "deleted"

    def _is_managed_sentence_transformer_provider(self, provider: ProviderConfig) -> bool:
        if provider.provider_type != MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE:
            return False
        metadata = dict(provider.metadata_json or {})
        if metadata.get("managed_by_averqel") is True:
            return True
        return provider.workspace_id is None and provider.display_name in {
            MANAGED_EMBEDDINGS_PROVIDER_NAME,
            MANAGED_RERANKER_PROVIDER_NAME,
        }

    def _find_replacement_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        provider: ProviderConfig,
    ) -> ProviderConfig | None:
        candidates = self.configs.list_by_workspace(
            tenant_id=tenant_id,
            workspace_id=provider.workspace_id,
            owner_user_id=provider.owner_user_id,
        )
        for candidate in candidates:
            if candidate.id == provider.id or not candidate.enabled:
                continue
            if (
                provider.visibility_scope == "user"
                and candidate.owner_user_id != provider.owner_user_id
            ):
                continue
            if provider.visibility_scope != "user" and candidate.visibility_scope == "user":
                continue
            if candidate.provider_type != provider.provider_type:
                continue
            if (candidate.api_base_url or "") != (provider.api_base_url or ""):
                continue
            return candidate
        return None

    def list_masked_secrets(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
    ) -> list[MaskedProviderSecret]:
        secret_types = self.secrets.repo.list_secret_types_for_provider(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
        )
        results: list[MaskedProviderSecret] = []
        for secret_type in secret_types:
            masked = self.secrets.get_masked_secret(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                secret_type=secret_type,
            )
            if masked is not None:
                results.append(masked)
        return results

    def create_assignment(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        workspace_id: uuid.UUID | None,
        feature_scope: str,
        provider_config_id: uuid.UUID,
        model_name: str | None,
        enabled: bool,
        priority: int,
    ) -> ProviderAssignment:
        provider = self.get_provider(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
            actor_user_id=actor_user_id,
        )
        self._validate_assignment(feature_scope=feature_scope, provider=provider)
        resolved_model_name = self._resolve_assignment_model_name(
            provider=provider,
            feature_scope=feature_scope,
            model_name=model_name,
        )
        self._validate_embedding_assignment(
            tenant_id=tenant_id,
            provider=provider,
            feature_scope=feature_scope,
            model_name=resolved_model_name,
        )
        assignment = self.assignments.upsert_assignment(
            ProviderAssignment(
                tenant_id=tenant_id,
                workspace_id=None,
                owner_user_id=actor_user_id,
                visibility_scope="user",
                feature_scope=feature_scope,
                provider_config_id=provider_config_id,
                model_name=resolved_model_name,
                enabled=enabled,
                priority=priority,
            )
        )
        self.audit.write_event(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="provider.assignment.upsert",
            resource_type="provider_assignment",
            resource_id=str(assignment.id),
            details={
                "feature_scope": feature_scope,
                "provider_config_id": str(provider_config_id),
            },
        )
        return assignment

    def list_assignments(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        workspace_id: uuid.UUID | None,
    ) -> list[ProviderAssignment]:
        self._ensure_managed_sentence_transformer_providers(tenant_id=tenant_id)
        rows = list(
            self.assignments.list_assignments(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                owner_user_id=actor_user_id,
            )
        )
        if workspace_id is not None:
            tenant_rows = [
                row
                for row in self.assignments.list_assignments(
                    tenant_id=tenant_id,
                    workspace_id=None,
                    owner_user_id=actor_user_id,
                )
                if row.id not in {item.id for item in rows}
            ]
            rows.extend(tenant_rows)
        return rows

    def update_assignment(
        self,
        *,
        tenant_id: uuid.UUID,
        assignment_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        values: dict[str, object],
    ) -> ProviderAssignment:
        assignment = self.assignments.get_by_id(tenant_id=tenant_id, assignment_id=assignment_id)
        if assignment is None:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Provider assignment not found.",
                status_code=404,
            )
        if assignment.owner_user_id is not None and assignment.owner_user_id != actor_user_id:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Provider assignment not found.",
                status_code=404,
            )
        if "provider_config_id" in values:
            provider_id = values["provider_config_id"]
            if not isinstance(provider_id, uuid.UUID):
                raise ApiError(
                    code="PROVIDER_ASSIGNMENT_INVALID",
                    message="Provider assignment references an invalid provider.",
                    status_code=400,
                )
            provider = self.get_provider(
                tenant_id=tenant_id,
                provider_config_id=provider_id,
                actor_user_id=actor_user_id,
            )
            self._validate_assignment(feature_scope=assignment.feature_scope, provider=provider)
        else:
            provider = self.get_provider(
                tenant_id=tenant_id,
                provider_config_id=assignment.provider_config_id,
                actor_user_id=actor_user_id,
            )

        resolved_model_name = self._resolve_assignment_model_name(
            provider=provider,
            feature_scope=assignment.feature_scope,
            model_name=values.get("model_name", assignment.model_name),
        )
        self._validate_embedding_assignment(
            tenant_id=tenant_id,
            provider=provider,
            feature_scope=assignment.feature_scope,
            model_name=resolved_model_name,
        )
        if "model_name" in values or "provider_config_id" in values:
            values["model_name"] = resolved_model_name
        self.assignments.update_fields(
            tenant_id=tenant_id,
            assignment_id=assignment_id,
            values=values,
        )
        self.audit.write_event(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="provider.assignment.update",
            resource_type="provider_assignment",
            resource_id=str(assignment_id),
            details={"updated_fields": ",".join(sorted(values.keys()))},
        )
        refreshed = self.assignments.get_by_id(tenant_id=tenant_id, assignment_id=assignment_id)
        if refreshed is None:  # pragma: no cover - defensive
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Provider assignment update could not be reloaded.",
                status_code=500,
            )
        return refreshed
