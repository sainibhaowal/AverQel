"""ProviderManagementService assignment and capability routing (12 methods)."""

from __future__ import annotations

from app.providers.services.management.management_service._base import ProviderManagementMixinBase
from app.providers.services.management.management_service.constants import (
    ALLOWED_SECRET_TYPES_BY_AUTH_MODE,
    MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE,
    SUPPORTED_PROVIDER_CATALOG,
    ApiError,
    EmbeddingRequest,
    ProviderConfig,
    ProviderHealthCheck,
    ProviderRegistry,
    ProviderSecretCryptoError,
    ProviderSelectionCandidate,
    SentenceTransformersEmbeddingProvider,
    get_settings,
    urlparse,
    uuid,
    validate_codex_desktop_settings,
)


class AssignmentsMixin(ProviderManagementMixinBase):
    def delete_assignment(
        self,
        *,
        tenant_id: uuid.UUID,
        assignment_id: uuid.UUID,
        actor_user_id: uuid.UUID,
    ) -> bool:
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
        deleted = self.assignments.delete(
            tenant_id=tenant_id,
            assignment_id=assignment_id,
        )
        if deleted:
            self.audit.write_event(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="provider.assignment.delete",
                resource_type="provider_assignment",
                resource_id=str(assignment_id),
                details={"feature_scope": assignment.feature_scope},
            )
        return deleted

    def disconnect_provider(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        actor_user_id: uuid.UUID,
    ) -> int:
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
        revoked_count = self.secrets.disconnect_provider(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
            actor_user_id=actor_user_id,
        )
        self.configs.disable(tenant_id=tenant_id, provider_config_id=provider_config_id)
        self.audit.write_event(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="provider.config.disconnect",
            resource_type="provider_config",
            resource_id=str(provider_config_id),
            details={"revoked_secret_count": str(revoked_count)},
        )
        return revoked_count

    def rotate_secret(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        secret_type: str,
        secret_value: str,
        actor_user_id: uuid.UUID,
    ) -> None:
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
        allowed_types = ALLOWED_SECRET_TYPES_BY_AUTH_MODE.get(provider.auth_mode, frozenset())
        if secret_type not in allowed_types:
            raise ApiError(
                code="PROVIDER_AUTH_MODE_NOT_ALLOWED",
                message="Secret type is not allowed for this provider auth mode.",
                status_code=400,
            )
        try:
            self.secrets.upsert_secret(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                secret_type=secret_type,
                secret_value=secret_value,
                actor_user_id=actor_user_id,
            )
        except ProviderSecretCryptoError as exc:
            raise ApiError(
                code="PROVIDER_SECRET_STORAGE_UNAVAILABLE",
                message="Provider secret encryption is not configured.",
                status_code=503,
            ) from exc

    def get_latest_health(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
    ) -> ProviderHealthCheck | None:
        return self.health_checks.get_latest_check(
            tenant_id=tenant_id,
            provider_config_id=provider_config_id,
        )

    @staticmethod
    def _expected_catalog_capabilities(provider_type: str, auth_mode: str) -> dict[str, object]:
        capabilities = dict(SUPPORTED_PROVIDER_CATALOG.get(provider_type, {}))
        if provider_type == "openai" and auth_mode == "codex_desktop":
            capabilities.update(
                {
                    "supports_chat": True,
                    "supports_embeddings": False,
                    "supports_reranking": False,
                    "supports_model_listing": True,
                    "supports_model_install": False,
                    "is_local": False,
                }
            )
        return capabilities

    @staticmethod
    def _validate_codex_runtime_config(
        *,
        provider_type: str,
        metadata_json: dict[str, object],
        default_chat_model: str | None,
        api_key: str | None,
        supports_chat: bool,
        supports_embeddings: bool,
        supports_reranking: bool,
        supports_model_listing: bool,
        supports_model_install: bool,
        is_local: bool,
    ) -> None:
        if (
            provider_type != "openai"
            or not supports_chat
            or supports_embeddings
            or supports_reranking
            or not supports_model_listing
            or supports_model_install
            or is_local
            or api_key
        ):
            raise ApiError(
                code="PROVIDER_AUTH_MODE_NOT_ALLOWED",
                message="Codex desktop login is an OpenAI chat-only connection and cannot use an API key.",
                status_code=400,
            )
        try:
            validate_codex_desktop_settings(
                metadata_json,
                default_chat_model=default_chat_model,
            )
        except ValueError as exc:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message=str(exc),
                status_code=400,
            ) from exc

    def _validate_provider_definition(
        self,
        *,
        provider_type: str,
        api_base_url: str | None,
        auth_mode: str,
        supports_chat: bool,
        supports_embeddings: bool,
        supports_reranking: bool,
        supports_model_listing: bool,
        supports_model_install: bool,
        is_local: bool,
        api_key: str | None,
        existing_auth_mode: str | None = None,
    ) -> None:
        catalog = SUPPORTED_PROVIDER_CATALOG.get(provider_type)
        if catalog is None:
            raise ApiError(
                code="PROVIDER_UNSUPPORTED_TYPE",
                message="Provider type is not supported.",
                status_code=400,
            )
        auth_modes = catalog.get("auth_modes")
        if not isinstance(auth_modes, list) or any(
            not isinstance(item, str) for item in auth_modes
        ):
            raise ApiError(
                code="PROVIDER_UNSUPPORTED_TYPE",
                message="Provider catalog is misconfigured.",
                status_code=500,
            )
        if auth_mode not in auth_modes:
            raise ApiError(
                code="PROVIDER_AUTH_MODE_NOT_ALLOWED",
                message="Authentication mode is not allowed for this provider.",
                status_code=400,
            )
        if api_base_url:
            parsed = urlparse(api_base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ApiError(
                    code="PROVIDER_ASSIGNMENT_INVALID",
                    message="Provider base URL must be a valid http or https URL.",
                    status_code=400,
                )
        if auth_mode == "api_key" and existing_auth_mode != "api_key" and not api_key:
            raise ApiError(
                code="PROVIDER_SECRET_REQUIRED",
                message="An API key is required for this provider.",
                status_code=400,
            )
        if auth_mode != "api_key" and api_key:
            raise ApiError(
                code="PROVIDER_AUTH_MODE_NOT_ALLOWED",
                message="API keys are only allowed when auth mode is api_key.",
                status_code=400,
            )
        expected_local = bool(catalog["is_local"])
        if expected_local != is_local:
            raise ApiError(
                code="PROVIDER_UNSUPPORTED_TYPE",
                message="Provider locality does not match the supported provider type.",
                status_code=400,
            )
        if is_local and auth_mode not in auth_modes:
            raise ApiError(
                code="PROVIDER_AUTH_MODE_NOT_ALLOWED",
                message="Authentication mode is not allowed for this local provider.",
                status_code=400,
            )
        if is_local and auth_mode not in {"local_no_key", "api_key"}:
            raise ApiError(
                code="PROVIDER_AUTH_MODE_NOT_ALLOWED",
                message="Local providers must use a supported local authentication mode.",
                status_code=400,
            )
        expected_capabilities = self._expected_catalog_capabilities(provider_type, auth_mode)
        if provider_type == MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE:
            if supports_chat:
                raise ApiError(
                    code="PROVIDER_UNSUPPORTED_TYPE",
                    message="Sentence-transformers providers do not support chat.",
                    status_code=400,
                )
            if not supports_embeddings and not supports_reranking:
                raise ApiError(
                    code="PROVIDER_UNSUPPORTED_TYPE",
                    message="Sentence-transformers providers must support embeddings or reranking.",
                    status_code=400,
                )
            for field_name, value in {
                "supports_model_listing": supports_model_listing,
                "supports_model_install": supports_model_install,
                "is_local": is_local,
            }.items():
                if bool(expected_capabilities[field_name]) != value:
                    raise ApiError(
                        code="PROVIDER_UNSUPPORTED_TYPE",
                        message=f"Provider capability mismatch for {field_name}.",
                        status_code=400,
                    )
            return
        for field_name, value in {
            "supports_chat": supports_chat,
            "supports_embeddings": supports_embeddings,
            "supports_reranking": supports_reranking,
            "supports_model_listing": supports_model_listing,
            "supports_model_install": supports_model_install,
            "is_local": is_local,
        }.items():
            if bool(expected_capabilities[field_name]) != value:
                raise ApiError(
                    code="PROVIDER_UNSUPPORTED_TYPE",
                    message=f"Provider capability mismatch for {field_name}.",
                    status_code=400,
                )

    @staticmethod
    def _validate_assignment(*, feature_scope: str, provider: ProviderConfig) -> None:
        if not provider.enabled:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Disabled providers cannot be assigned.",
                status_code=400,
            )
        if feature_scope in {"chat", "fallback_chat"} and not provider.supports_chat:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Selected provider does not support chat.",
                status_code=400,
            )
        if (
            feature_scope in {"embeddings", "fallback_embeddings"}
            and not provider.supports_embeddings
        ):
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Selected provider does not support embeddings.",
                status_code=400,
            )
        if feature_scope in {"reranking", "fallback_reranking"} and not provider.supports_reranking:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Selected provider does not support reranking.",
                status_code=400,
            )
        if feature_scope in {
            "web_search",
            "fallback_web_search",
        } and provider.provider_type not in {"tavily", "searxng"}:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Selected provider does not support web search.",
                status_code=400,
            )

    @staticmethod
    def _resolve_assignment_model_name(
        *,
        provider: ProviderConfig,
        feature_scope: str,
        model_name: object,
    ) -> str | None:
        resolved = model_name if isinstance(model_name, str) and model_name else None
        if resolved is not None:
            return resolved
        if feature_scope in {"embeddings", "fallback_embeddings"}:
            return provider.default_embedding_model
        if feature_scope in {"reranking", "fallback_reranking"}:
            return provider.default_reranker_model
        if feature_scope in {"chat", "fallback_chat"}:
            return provider.default_chat_model
        if feature_scope in {"web_search", "fallback_web_search"}:
            return None
        return None

    def _validate_embedding_assignment(
        self,
        *,
        tenant_id: uuid.UUID,
        provider: ProviderConfig,
        feature_scope: str,
        model_name: str | None,
    ) -> None:
        if feature_scope not in {"embeddings", "fallback_embeddings"} or not model_name:
            return

        settings = get_settings()
        expected_dimension = settings.embedding_dimension
        cached_model = self.cache.get_model(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            model_name=model_name,
            model_kind="embedding",
        )

        cached_dimension: int | None = None
        if cached_model is not None:
            raw_dimension = cached_model.capabilities_json.get("embedding_dimension")
            if isinstance(raw_dimension, int) and raw_dimension > 0:
                cached_dimension = raw_dimension

        static_dimension: int | None = None
        if provider.provider_type == MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE:
            static_dimension = SentenceTransformersEmbeddingProvider.get_embedding_dimension(
                model_name
            )

        discovered_dimension = (
            cached_dimension
            or static_dimension
            or self._probe_embedding_dimension(
                tenant_id=tenant_id,
                provider=provider,
                model_name=model_name,
            )
        )
        if cached_model is not None and discovered_dimension != cached_dimension:
            cached_model.capabilities_json = {
                **dict(cached_model.capabilities_json or {}),
                "embedding_dimension": discovered_dimension,
            }

        if discovered_dimension != expected_dimension:
            raise ApiError(
                code="EMBEDDING_DIMENSION_MISMATCH",
                message=(
                    f'Selected embedding model "{model_name}" is incompatible with this '
                    f"workspace. Expected {expected_dimension} dimensions, got "
                    f"{discovered_dimension}."
                ),
                status_code=400,
            )

    def _probe_embedding_dimension(
        self,
        *,
        tenant_id: uuid.UUID,
        provider: ProviderConfig,
        model_name: str,
    ) -> int:
        settings = get_settings()
        api_key = self._resolve_secret_value(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            auth_mode=provider.auth_mode,
        )
        provider_client = ProviderRegistry(settings).get_embedding_provider_from_selection(
            ProviderSelectionCandidate(
                provider_type=provider.provider_type,
                model_name=model_name,
                feature_scope="embeddings",
                source="tenant",
                provider_config_id=provider.id,
                tenant_id=tenant_id,
                workspace_id=provider.workspace_id,
                base_url=provider.api_base_url,
                api_key=api_key,
                auth_mode=provider.auth_mode,
                priority=provider.priority,
                metadata={
                    **dict(provider.metadata_json or {}),
                    **(
                        {"owner_user_id": str(provider.owner_user_id)}
                        if provider.owner_user_id
                        else {}
                    ),
                },
            )
        )
        try:
            response = provider_client.embed_many(
                EmbeddingRequest(
                    texts=["dimension probe"],
                    model=model_name,
                    batch_size=1,
                    normalize=settings.embedding_normalize,
                    dimension=settings.embedding_dimension,
                    timeout_seconds=min(provider.timeout_seconds, 15),
                    provider_name=provider.provider_type,
                    metadata={
                        "base_url": provider.api_base_url,
                        "api_key": api_key,
                    },
                )
            )
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message=(
                    f'Unable to validate embedding model "{model_name}". Refresh the '
                    "provider models or choose a different embedding model."
                ),
                status_code=400,
            ) from exc

        if not response.vectors or not response.vectors[0]:
            raise ApiError(
                code="PROVIDER_ASSIGNMENT_INVALID",
                message="Selected embedding model did not return a probe vector.",
                status_code=400,
            )
        return len(response.vectors[0])

    def _resolve_secret_value(
        self,
        *,
        tenant_id: uuid.UUID,
        provider_config_id: uuid.UUID,
        auth_mode: str,
    ) -> str | None:
        if auth_mode in {"none", "local_no_key"}:
            return None
        for secret_type in ("api_key", "oauth_access_token", "session_token"):
            value = self.secrets.get_secret_value(
                tenant_id=tenant_id,
                provider_config_id=provider_config_id,
                secret_type=secret_type,
            )
            if value:
                return value
        return None
