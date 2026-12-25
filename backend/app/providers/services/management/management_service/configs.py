"""ProviderManagementService config CRUD and normalization (13 methods)."""

from __future__ import annotations

from app.providers.services.management.management_service._base import ProviderManagementMixinBase
from app.providers.services.management.management_service.constants import (
    MANAGED_EMBEDDINGS_PROVIDER_NAME,
    MANAGED_RERANKER_PROVIDER_NAME,
    MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE,
    SUPPORTED_PROVIDER_CATALOG,
    ApiError,
    AuditService,
    ProviderAssignmentsRepository,
    ProviderConfig,
    ProviderConfigsRepository,
    ProviderHealthChecksRepository,
    ProviderModelCacheRepository,
    ProviderSecretCryptoError,
    ProviderSecretService,
    SQLAlchemyError,
    get_settings,
    logger,
    text,
    uuid,
)


class ConfigsMixin(ProviderManagementMixinBase):
    def __post_init__(self) -> None:
        object.__setattr__(self, "configs", ProviderConfigsRepository(self.db))
        object.__setattr__(self, "assignments", ProviderAssignmentsRepository(self.db))
        object.__setattr__(self, "cache", ProviderModelCacheRepository(self.db))
        object.__setattr__(self, "secrets", ProviderSecretService(self.db))
        object.__setattr__(self, "health_checks", ProviderHealthChecksRepository(self.db))
        object.__setattr__(self, "audit", AuditService(self.db))

    def list_supported_types(self) -> list[dict[str, object]]:
        return [
            {"provider_type": provider_type, **catalog}
            for provider_type, catalog in sorted(SUPPORTED_PROVIDER_CATALOG.items())
        ]

    def list_providers(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
    ) -> list[ProviderConfig]:
        # Provider discovery is also responsible for keeping the built-in
        # embedding/reranker rows and their model cache current.  Multiple
        # browser surfaces can request this endpoint at the same time.  Use a
        # transaction-scoped PostgreSQL advisory lock so only one request does
        # that maintenance work for a tenant; other requests remain read-only
        # and can return the already persisted provider rows immediately.
        if self._try_acquire_managed_provider_seed_lock(tenant_id=tenant_id):
            self._ensure_managed_sentence_transformer_providers(tenant_id=tenant_id)
        return list(
            self.configs.list_by_workspace(
                tenant_id=tenant_id,
                workspace_id=None,
                owner_user_id=actor_user_id,
            )
        )

    def _try_acquire_managed_provider_seed_lock(self, *, tenant_id: uuid.UUID) -> bool:
        """Try to serialize managed-provider maintenance for one tenant.

        This is deliberately non-blocking.  A busy seed must never make the
        read-only provider list wait behind a row lock or turn a model picker
        request into a 500.  If the advisory-lock query itself is unavailable
        (for example during a database upgrade), fail open and retain the
        existing maintenance behavior rather than making provider listing
        unavailable.
        """

        try:
            acquired = self.db.execute(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
                {"lock_key": f"averqel:managed-provider-seed:{tenant_id}"},
            ).scalar_one()
            return bool(acquired)
        except SQLAlchemyError:
            # A failed statement leaves the transaction unusable until it is
            # rolled back.  The caller can still safely perform the original
            # maintenance path after the rollback.
            self.db.rollback()
            logger.warning(
                "Managed provider advisory lock unavailable; continuing without it.",
                extra={"tenant_id": str(tenant_id)},
                exc_info=True,
            )
            return True

    def get_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
    ) -> ProviderConfig:
        provider = (
            self.configs.get_accessible_by_id(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                owner_user_id=actor_user_id,
            )
            if actor_user_id is not None
            else self.configs.get_by_id(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
            )
        )
        if provider is None:
            raise ApiError(
                code="PROVIDER_NOT_FOUND",
                message="Provider configuration not found.",
                status_code=404,
            )
        return provider

    def create_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID | None,
        actor_user_id: uuid.UUID,
        provider_type: str,
        display_name: str,
        api_base_url: str | None,
        auth_mode: str,
        enabled: bool,
        is_local: bool,
        supports_chat: bool,
        supports_embeddings: bool,
        supports_model_listing: bool,
        supports_model_install: bool,
        default_chat_model: str | None,
        default_embedding_model: str | None,
        timeout_seconds: int,
        priority: int,
        metadata_json: dict[str, object],
        supports_web_search: bool | None = None,
        supports_voice: bool | None = None,
        supports_reranking: bool | None = None,
        default_reranker_model: str | None = None,
        api_key: str | None = None,
    ) -> ProviderConfig:
        effective_supports_reranking = (
            bool(SUPPORTED_PROVIDER_CATALOG[provider_type]["supports_reranking"])
            if supports_reranking is None
            else supports_reranking
        )
        if auth_mode == "codex_desktop":
            self._validate_codex_runtime_config(
                provider_type=provider_type,
                metadata_json=metadata_json,
                default_chat_model=default_chat_model,
                api_key=api_key,
                supports_chat=supports_chat,
                supports_embeddings=supports_embeddings,
                supports_reranking=effective_supports_reranking,
                supports_model_listing=supports_model_listing,
                supports_model_install=supports_model_install,
                is_local=is_local,
            )
        self._validate_provider_definition(
            provider_type=provider_type,
            api_base_url=api_base_url,
            auth_mode=auth_mode,
            supports_chat=supports_chat,
            supports_embeddings=supports_embeddings,
            supports_reranking=effective_supports_reranking,
            supports_model_listing=supports_model_listing,
            supports_model_install=supports_model_install,
            is_local=is_local,
            api_key=api_key,
        )
        normalized_endpoint = (api_base_url or "").strip().rstrip("/").casefold()
        existing = next(
            (
                candidate
                for candidate in self.configs.list_by_workspace(
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    owner_user_id=actor_user_id,
                )
                if candidate.visibility_scope != "system"
                and candidate.provider_type == provider_type
                and candidate.auth_mode == auth_mode
                and (candidate.api_base_url or "").strip().rstrip("/").casefold()
                == normalized_endpoint
            ),
            None,
        )
        if existing is not None:
            raise ApiError(
                # Keep this on the established public error vocabulary.  An
                # unknown code raises while constructing ApiError and turns a
                # straightforward duplicate into a 500 response.
                code="DUPLICATE_CONNECTION",
                message=(
                    f"{SUPPORTED_PROVIDER_CATALOG[provider_type]['display_name']} is already connected "
                    "for this account and endpoint. Update the existing connection instead."
                ),
                status_code=409,
            )
        effective_default_embedding_model = default_embedding_model
        if (
            provider_type == "lmstudio"
            and supports_embeddings
            and self._managed_server_embeddings_enabled(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
            )
        ):
            effective_default_embedding_model = None

        owner_user_id = (
            None if provider_type == MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE else actor_user_id
        )
        visibility_scope = (
            "system" if provider_type == MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE else "user"
        )
        row = self.configs.create(
            ProviderConfig(
                tenant_id=tenant_id,
                workspace_id=None,
                owner_user_id=owner_user_id,
                visibility_scope=visibility_scope,
                provider_type=provider_type,
                display_name=display_name.strip(),
                api_base_url=api_base_url.strip() if api_base_url else None,
                auth_mode=auth_mode,
                enabled=enabled,
                is_local=is_local,
                supports_chat=supports_chat,
                supports_embeddings=supports_embeddings,
                supports_reranking=effective_supports_reranking,
                supports_model_listing=supports_model_listing,
                supports_model_install=supports_model_install,
                default_chat_model=default_chat_model,
                default_embedding_model=effective_default_embedding_model,
                default_reranker_model=default_reranker_model,
                timeout_seconds=timeout_seconds,
                priority=priority,
                metadata_json={
                    **dict(metadata_json),
                    "supports_web_search": bool(
                        supports_web_search
                        if supports_web_search is not None
                        else SUPPORTED_PROVIDER_CATALOG[provider_type].get(
                            "supports_web_search", False
                        )
                    ),
                    "supports_voice": bool(
                        supports_voice
                        if supports_voice is not None
                        else SUPPORTED_PROVIDER_CATALOG[provider_type].get("supports_voice", False)
                    ),
                },
            )
        )
        if api_key:
            try:
                self.secrets.upsert_secret(  # nosec B106
                    tenant_id=tenant_id,
                    provider_config_id=row.id,
                    secret_type="api_key",
                    secret_value=api_key,
                    actor_user_id=actor_user_id,
                )
            except ProviderSecretCryptoError as exc:
                raise ApiError(
                    code="PROVIDER_SECRET_STORAGE_UNAVAILABLE",
                    message="Provider secret encryption is not configured.",
                    status_code=503,
                ) from exc
        self.audit.write_event(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="provider.config.create",
            resource_type="provider_config",
            resource_id=str(row.id),
            details={
                "provider_type": provider_type,
                "workspace_id": str(workspace_id or ""),
            },
        )
        if row.provider_type == "sentence-transformers" and row.enabled:
            self._clear_lmstudio_embedding_defaults(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                reason="managed_embeddings_enabled",
            )
        return row

    def update_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        values: dict[str, object],
        api_key: str | None = None,
    ) -> ProviderConfig:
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
        update_values = dict(values)
        if "display_name" in update_values and isinstance(update_values["display_name"], str):
            update_values["display_name"] = update_values["display_name"].strip()
        if "api_base_url" in update_values and isinstance(update_values["api_base_url"], str):
            update_values["api_base_url"] = update_values["api_base_url"].strip()
        merged_auth_mode = (
            str(update_values["auth_mode"])
            if "auth_mode" in update_values and update_values["auth_mode"] is not None
            else provider.auth_mode
        )
        merged_api_base_url = (
            str(update_values["api_base_url"])
            if "api_base_url" in update_values and update_values["api_base_url"] is not None
            else provider.api_base_url
        )
        merged_provider_type = (
            str(update_values["provider_type"])
            if "provider_type" in update_values and update_values["provider_type"] is not None
            else provider.provider_type
        )
        merged_enabled = bool(update_values.get("enabled", provider.enabled))
        if "auth_mode" in update_values and merged_provider_type == "openai":
            codex_mode = merged_auth_mode == "codex_desktop"
            update_values.update(
                {
                    "supports_chat": True,
                    "supports_embeddings": not codex_mode,
                    "supports_reranking": False,
                    "supports_model_listing": True,
                    "supports_model_install": False,
                    "is_local": False,
                }
            )
            if codex_mode:
                update_values["default_embedding_model"] = None
                update_values["default_reranker_model"] = None
        merged_metadata = dict(provider.metadata_json or {})
        updated_metadata = update_values.get("metadata_json")
        if isinstance(updated_metadata, dict):
            merged_metadata = dict(updated_metadata)
        if merged_auth_mode == "codex_desktop":
            selected_model = update_values.get("default_chat_model", provider.default_chat_model)
            self._validate_codex_runtime_config(
                provider_type=merged_provider_type,
                metadata_json=merged_metadata,
                default_chat_model=(str(selected_model) if selected_model else None),
                api_key=api_key,
                supports_chat=bool(update_values.get("supports_chat", provider.supports_chat)),
                supports_embeddings=bool(
                    update_values.get("supports_embeddings", provider.supports_embeddings)
                ),
                supports_reranking=bool(
                    update_values.get("supports_reranking", provider.supports_reranking)
                ),
                supports_model_listing=bool(
                    update_values.get("supports_model_listing", provider.supports_model_listing)
                ),
                supports_model_install=bool(
                    update_values.get("supports_model_install", provider.supports_model_install)
                ),
                is_local=bool(update_values.get("is_local", provider.is_local)),
            )
        elif provider.auth_mode == "codex_desktop" and "metadata_json" not in update_values:
            merged_metadata.pop("codex_desktop", None)
            update_values["metadata_json"] = merged_metadata
        managed_embeddings_enabled = self._managed_server_embeddings_enabled(
            tenant_id=tenant_id,
            workspace_id=provider.workspace_id,
            exclude_provider_id=(
                provider.id if merged_provider_type == "sentence-transformers" else None
            ),
        )
        if (
            merged_provider_type == "lmstudio"
            and bool(update_values.get("supports_embeddings", provider.supports_embeddings))
            and managed_embeddings_enabled
        ):
            update_values["default_embedding_model"] = None
        # For capability fields not being explicitly updated, use the catalog value
        # as fallback rather than the DB value. This prevents stale DB data from
        # blocking updates to unrelated fields (e.g. changing default_chat_model).
        _catalog_caps = self._expected_catalog_capabilities(merged_provider_type, merged_auth_mode)
        self._validate_provider_definition(
            provider_type=merged_provider_type,
            api_base_url=merged_api_base_url,
            auth_mode=merged_auth_mode,
            supports_chat=bool(
                update_values.get(
                    "supports_chat",
                    _catalog_caps.get("supports_chat", provider.supports_chat),
                )
            ),
            supports_embeddings=bool(
                update_values.get(
                    "supports_embeddings",
                    _catalog_caps.get("supports_embeddings", provider.supports_embeddings),
                )
            ),
            supports_reranking=bool(
                update_values.get(
                    "supports_reranking",
                    _catalog_caps.get("supports_reranking", provider.supports_reranking),
                )
            ),
            supports_model_listing=bool(
                update_values.get(
                    "supports_model_listing",
                    _catalog_caps.get("supports_model_listing", provider.supports_model_listing),
                )
            ),
            supports_model_install=bool(
                update_values.get(
                    "supports_model_install",
                    _catalog_caps.get("supports_model_install", provider.supports_model_install),
                )
            ),
            is_local=bool(
                update_values.get("is_local", _catalog_caps.get("is_local", provider.is_local))
            ),
            api_key=api_key,
            existing_auth_mode=provider.auth_mode,
        )
        if update_values:
            self.configs.update_fields(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                values=update_values,
            )
        if provider.auth_mode == "api_key" and merged_auth_mode != "api_key":
            self.secrets.revoke_secret(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                secret_type="api_key",
                actor_user_id=actor_user_id,
            )
        if api_key:
            try:
                self.secrets.upsert_secret(  # nosec B106
                    tenant_id=tenant_id,
                    provider_config_id=provider_config_id,
                    secret_type="api_key",
                    secret_value=api_key,
                    actor_user_id=actor_user_id,
                )
            except ProviderSecretCryptoError as exc:
                raise ApiError(
                    code="PROVIDER_SECRET_STORAGE_UNAVAILABLE",
                    message="Provider secret encryption is not configured.",
                    status_code=503,
                ) from exc
        self.audit.write_event(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="provider.config.update",
            resource_type="provider_config",
            resource_id=str(provider.id),
            details={"updated_fields": ",".join(sorted(update_values.keys()))},
        )
        if (
            merged_provider_type == "sentence-transformers"
            and merged_enabled
            and bool(update_values.get("supports_embeddings", provider.supports_embeddings))
        ):
            self._clear_lmstudio_embedding_defaults(
                tenant_id=tenant_id,
                workspace_id=provider.workspace_id,
                actor_user_id=actor_user_id,
                reason="managed_embeddings_enabled",
                exclude_provider_id=provider.id,
            )
        return self.get_provider(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
            actor_user_id=actor_user_id,
        )

    def _managed_server_embeddings_enabled(
        self,
        *,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID | None,
        exclude_provider_id: uuid.UUID | None = None,
    ) -> bool:
        for candidate in self._providers_in_resolution_scope(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        ):
            if exclude_provider_id is not None and candidate.id == exclude_provider_id:
                continue
            if (
                candidate.provider_type == "sentence-transformers"
                and candidate.enabled
                and candidate.supports_embeddings
            ):
                return True
        return False

    def _providers_in_resolution_scope(
        self,
        *,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID | None,
        owner_user_id: uuid.UUID | None = None,
    ) -> list[ProviderConfig]:
        scoped = list(
            self.configs.list_by_workspace(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                owner_user_id=owner_user_id,
            )
        )
        if workspace_id is None:
            return scoped
        tenant_defaults = [
            candidate
            for candidate in self.configs.list_by_workspace(
                tenant_id=tenant_id,
                workspace_id=None,
                owner_user_id=owner_user_id,
            )
            if candidate.id not in {provider.id for provider in scoped}
        ]
        return scoped + tenant_defaults

    def _clear_lmstudio_embedding_defaults(
        self,
        *,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID | None,
        actor_user_id: uuid.UUID,
        reason: str,
        exclude_provider_id: uuid.UUID | None = None,
    ) -> None:
        for candidate in self._providers_in_resolution_scope(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            owner_user_id=actor_user_id,
        ):
            if exclude_provider_id is not None and candidate.id == exclude_provider_id:
                continue
            if (
                candidate.provider_type != "lmstudio"
                or not candidate.supports_embeddings
                or not candidate.default_embedding_model
            ):
                continue
            self.configs.update_fields(
                tenant_id=tenant_id,
                provider_config_id=candidate.id,
                values={"default_embedding_model": None},
            )
            self.audit.write_event(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="provider.config.clear_embedding_default",
                resource_type="provider_config",
                resource_id=str(candidate.id),
                details={"reason": reason},
            )

    def _ensure_managed_sentence_transformer_providers(self, *, tenant_id: uuid.UUID) -> None:
        tenant_defaults = list(
            self.configs.list_by_workspace(tenant_id=tenant_id, workspace_id=None)
        )
        managed_rows = [
            row
            for row in tenant_defaults
            if row.provider_type == MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE
        ]
        managed_rows = self._collapse_duplicate_managed_sentence_transformer_providers(
            tenant_id=tenant_id,
            managed_rows=managed_rows,
        )

        embeddings_provider = next(
            (
                row
                for row in managed_rows
                if row.display_name == MANAGED_EMBEDDINGS_PROVIDER_NAME
                or (row.supports_embeddings and not row.supports_reranking)
            ),
            None,
        )
        reranker_provider = next(
            (
                row
                for row in managed_rows
                if row.display_name == MANAGED_RERANKER_PROVIDER_NAME
                or (row.supports_reranking and not row.supports_embeddings)
            ),
            None,
        )
        mixed_provider = next(
            (row for row in managed_rows if row.supports_embeddings and row.supports_reranking),
            None,
        )

        changed = False
        if embeddings_provider is None and mixed_provider is None:
            embeddings_provider = self._create_managed_sentence_transformer_provider(
                tenant_id=tenant_id,
                display_name=MANAGED_EMBEDDINGS_PROVIDER_NAME,
                supports_embeddings=True,
                supports_reranking=False,
                default_embedding_model=get_settings().embedding_model,
                default_reranker_model=None,
                enabled=True,
            )
            changed = True

        if mixed_provider is not None:
            embeddings_provider = self._convert_mixed_provider_to_embeddings(
                tenant_id=tenant_id,
                provider=mixed_provider,
            )
            reranker_provider = self._ensure_split_reranker_provider(
                tenant_id=tenant_id,
                source_provider=mixed_provider,
                existing_reranker=reranker_provider,
            )
            assert reranker_provider is not None
            self._migrate_reranking_assignments(
                tenant_id=tenant_id,
                from_provider_id=mixed_provider.id,
                to_provider_id=reranker_provider.id,
                default_model_name=(
                    reranker_provider.default_reranker_model or get_settings().reranking_model
                ),
            )
            self._seed_managed_provider_model_cache(
                tenant_id=tenant_id,
                provider=embeddings_provider,
            )
            self._seed_managed_provider_model_cache(
                tenant_id=tenant_id,
                provider=reranker_provider,
            )
            changed = True
        else:
            if embeddings_provider is None:
                fallback_source = reranker_provider
                embeddings_provider = self._create_managed_sentence_transformer_provider(
                    tenant_id=tenant_id,
                    display_name=MANAGED_EMBEDDINGS_PROVIDER_NAME,
                    supports_embeddings=True,
                    supports_reranking=False,
                    default_embedding_model=get_settings().embedding_model,
                    default_reranker_model=None,
                    enabled=(fallback_source.enabled if fallback_source is not None else True),
                )
                changed = True
            if reranker_provider is None:
                reranker_provider = self._create_managed_sentence_transformer_provider(
                    tenant_id=tenant_id,
                    display_name=MANAGED_RERANKER_PROVIDER_NAME,
                    supports_embeddings=False,
                    supports_reranking=True,
                    default_embedding_model=None,
                    default_reranker_model=get_settings().reranking_model,
                    enabled=(
                        embeddings_provider.enabled if embeddings_provider is not None else True
                    ),
                )
                changed = True

        if embeddings_provider is not None:
            self._seed_managed_provider_model_cache(
                tenant_id=tenant_id,
                provider=embeddings_provider,
            )
        if reranker_provider is not None:
            self._seed_managed_provider_model_cache(
                tenant_id=tenant_id,
                provider=reranker_provider,
            )
        if changed:
            self.db.commit()

    def _collapse_duplicate_managed_sentence_transformer_providers(
        self,
        *,
        tenant_id: uuid.UUID,
        managed_rows: list[ProviderConfig],
    ) -> list[ProviderConfig]:
        embeddings_rows = [
            row
            for row in managed_rows
            if row.display_name == MANAGED_EMBEDDINGS_PROVIDER_NAME
            or (row.supports_embeddings and not row.supports_reranking)
        ]
        reranker_rows = [
            row
            for row in managed_rows
            if row.display_name == MANAGED_RERANKER_PROVIDER_NAME
            or (row.supports_reranking and not row.supports_embeddings)
        ]

        changed = False
        if len(embeddings_rows) > 1:
            self._delete_duplicate_managed_provider_rows(
                tenant_id=tenant_id,
                canonical=min(embeddings_rows, key=lambda row: row.created_at),
                duplicates=[
                    row
                    for row in embeddings_rows
                    if row.id != min(embeddings_rows, key=lambda candidate: candidate.created_at).id
                ],
            )
            changed = True
        if len(reranker_rows) > 1:
            self._delete_duplicate_managed_provider_rows(
                tenant_id=tenant_id,
                canonical=min(reranker_rows, key=lambda row: row.created_at),
                duplicates=[
                    row
                    for row in reranker_rows
                    if row.id != min(reranker_rows, key=lambda candidate: candidate.created_at).id
                ],
            )
            changed = True
        if changed:
            self.db.flush()
            refreshed_defaults = list(
                self.configs.list_by_workspace(tenant_id=tenant_id, workspace_id=None)
            )
            return [
                row
                for row in refreshed_defaults
                if row.provider_type == MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE
            ]
        return managed_rows

    def _delete_duplicate_managed_provider_rows(
        self,
        *,
        tenant_id: uuid.UUID,
        canonical: ProviderConfig,
        duplicates: list[ProviderConfig],
    ) -> None:
        if not duplicates:
            return
        canonical_enabled = canonical.enabled
        for duplicate in duplicates:
            if duplicate.enabled:
                canonical_enabled = True
            for assignment in self.assignments.list_for_provider(
                tenant_id=tenant_id,
                provider_config_id=duplicate.id,
                enabled_only=False,
            ):
                self.assignments.update_fields(
                    tenant_id=tenant_id,
                    assignment_id=assignment.id,
                    values={"provider_config_id": canonical.id},
                )
            self.configs.delete(
                tenant_id=tenant_id,
                provider_config_id=duplicate.id,
            )
        if canonical.enabled != canonical_enabled:
            self.configs.update_fields(
                tenant_id=tenant_id,
                provider_config_id=canonical.id,
                values={"enabled": canonical_enabled},
            )
