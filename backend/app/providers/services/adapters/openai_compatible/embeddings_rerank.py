"""OpenAICompatibleProvider embeddings, rerank, and model discovery (16 methods)."""

from __future__ import annotations

from app.providers.services.adapters.openai_compatible._base import OpenAICompatibleMixinBase
from app.providers.services.adapters.openai_compatible.constants import (
    Any,
    ChatGenerateRequest,
    EmbeddingRequest,
    EmbeddingResponse,
    HealthCheckResult,
    ProviderCapabilityError,
    cast,
    image_data_url,
    is_deepseek_v4_model,
    math,
    merge_reasoning_capabilities,
    model_supports_reasoning,
    replace,
    resolve_provider_base_url,
    supports_required_tool_choice,
    time,
    uses_gemma_think_trigger,
)


class EmbeddingsRerankMixin(OpenAICompatibleMixinBase):
    def embed_many(self, request: EmbeddingRequest) -> EmbeddingResponse:
        if not self.supports_embeddings:
            raise ProviderCapabilityError("embeddings not supported by this provider adapter")
        httpx_module = self._httpx()
        base_url = resolve_provider_base_url(
            str(request.metadata.get("base_url") or ""),
            provider_type=request.provider_name,
        )
        if not base_url:
            raise ProviderCapabilityError("embedding request requires a configured base URL")
        if self.endpoint_settings.embeddings_path is None:
            raise ProviderCapabilityError("embeddings are disabled for this endpoint")
        payload: dict[str, Any] = {"model": request.model, "input": request.texts}
        if request.provider_name == "nvidia-nim" and request.input_type in {"query", "passage"}:
            if any(
                token in request.model.casefold()
                for token in ("embedqa", "nemoretriever", "nemotron-embed", "nv-embed-v")
            ):
                payload["input_type"] = request.input_type
        if self.endpoint_settings.send_embedding_dimensions:
            payload["dimensions"] = request.dimension
        response = httpx_module.post(
            self._endpoint_url(
                base_url, self.endpoint_settings.embeddings_path, model=request.model
            ),
            headers=self._build_headers(
                str(request.metadata.get("api_key") or "") or None,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
            timeout=float(request.timeout_seconds),
        )
        if response.status_code >= 400:
            self._raise_provider_error(response)
        payload_obj = self._unwrap_success_envelope(response.json(), operation="Embedding")
        if not isinstance(payload_obj, dict):
            raise RuntimeError("embedding endpoint returned an invalid response object")
        if isinstance(payload_obj.get("error"), dict):
            self._raise_provider_error(response, payload=payload_obj)
        data = payload_obj.get("data")
        if not isinstance(data, list):
            raise RuntimeError("provider response missing embedding data")
        if len(data) != len(request.texts):
            raise RuntimeError("provider returned a different number of embeddings than requested")
        if all(isinstance(item, dict) and isinstance(item.get("index"), int) for item in data):
            data = sorted(data, key=lambda item: item["index"])
        vectors: list[list[float]] = []
        for item in data:
            embedding = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(embedding, list):
                raise RuntimeError("provider response missing embedding vector")
            if any(
                isinstance(value, bool) or not isinstance(value, int | float) for value in embedding
            ):
                raise RuntimeError("provider returned a non-numeric embedding value")
            vector = [float(value) for value in embedding]
            if any(not math.isfinite(value) for value in vector):
                raise RuntimeError("provider returned a non-finite embedding value")
            if request.dimension > 0 and len(vector) != request.dimension:
                raise RuntimeError(
                    f"provider returned {len(vector)} embedding dimensions; "
                    f"AverQel expects {request.dimension}"
                )
            vectors.append(vector)
        return EmbeddingResponse(vectors=vectors)

    def health_check(self) -> HealthCheckResult:
        start = time.monotonic()
        try:
            discovered = list(self.list_models())
            if not discovered and self.supports_embeddings:
                discovered = list(self.list_embedding_models())
            if self.provider_name == "cline" and discovered:
                return HealthCheckResult(
                    status="degraded",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    error_code="chat_access_not_verified",
                    error_message_redacted=(
                        "Cline's public model catalog is reachable; chat access was not probed."
                    ),
                    metadata={
                        "listing": "public_catalog",
                        "chat_probe": "not_run",
                        "model_count": len(discovered),
                    },
                )
            if not discovered:
                return HealthCheckResult(
                    status="degraded",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    error_code="provider_models_unavailable",
                    error_message_redacted="The endpoint returned no discoverable models.",
                    metadata={"listing": "empty", "chat_probe": "not_run"},
                )
        except ProviderCapabilityError:
            return HealthCheckResult(
                status="degraded",
                latency_ms=0,
                error_code="model_listing_unsupported",
                error_message_redacted=(
                    "Model discovery is disabled; chat connectivity was not probed."
                ),
                metadata={"listing": "unsupported", "chat_probe": "not_run"},
            )
        except Exception as exc:  # noqa: BLE001
            return HealthCheckResult(
                status="unhealthy",
                latency_ms=int((time.monotonic() - start) * 1000),
                error_code="provider_health_failed",
                error_message_redacted=str(exc),
            )
        return HealthCheckResult(
            status="healthy", latency_ms=int((time.monotonic() - start) * 1000)
        )

    def model_supports_reasoning(self, model_name: str) -> bool:
        if self.provider_name == "custom":
            return bool(self.endpoint_settings.reasoning.supported_efforts)
        return model_supports_reasoning(self.provider_name, model_name)

    def _reasoning_capabilities_for_model(self, model_info: dict[str, Any]) -> dict[str, Any]:
        if self.provider_name != "custom":
            return merge_reasoning_capabilities(
                self.provider_name,
                str(model_info.get("id") or ""),
                base_url=self.base_url,
                advertised=model_info,
            )
        configured = self.endpoint_settings.reasoning
        discovered = merge_reasoning_capabilities(
            "custom",
            str(model_info.get("id") or ""),
            base_url=self.base_url,
            advertised=model_info,
        )
        advertised_efforts = self._advertised_reasoning_efforts(model_info)
        efforts = [
            effort
            for effort in configured.supported_efforts
            if effort in configured.effort_values
            and (advertised_efforts is None or effort in advertised_efforts)
        ]
        if not configured.effort_parameter:
            efforts = []
        configured_capabilities = {
            "supports_reasoning": bool(efforts or configured.toggle_parameter),
            "reasoning_capabilities_known": True,
            "reasoning_visibility": "provider_exposed" if efforts else "hidden",
            "supports_thinking_summary_stream": bool(efforts)
            and configured.expose_response_reasoning,
            "supported_reasoning_efforts": efforts,
            "reasoning_effort_values": {
                effort: configured.effort_values[effort]
                for effort in efforts
                if effort in configured.effort_values
            },
            "supports_thinking_toggle": bool(
                configured.toggle_parameter or configured.effort_off_value is not None
            ),
            "request_controls_on": (
                [configured.effort_parameter] if configured.effort_parameter else []
            )
            + ([configured.toggle_parameter] if configured.toggle_parameter else []),
            "request_controls_off": (
                [configured.toggle_parameter] if configured.toggle_parameter else []
            )
            + ([configured.effort_parameter] if configured.effort_off_value is not None else []),
            "response_formats": (
                ["reasoning_content"] if configured.expose_response_reasoning else []
            ),
        }
        if discovered.get("reasoning_capabilities_known") is True:
            if configured.effort_parameter:
                # A provider setting supplies the wire field; the model catalog
                # supplies the exact values that are safe for this model.
                discovered_efforts = discovered.get("supported_reasoning_efforts")
                supported_efforts = list(efforts)
                if isinstance(discovered_efforts, list):
                    supported_efforts = [
                        effort for effort in efforts if effort in discovered_efforts
                    ]
                configured_capabilities["supported_reasoning_efforts"] = supported_efforts
                discovered_values = discovered.get("reasoning_effort_values")
                configured_values = dict(configured.effort_values)
                if isinstance(discovered_values, dict):
                    for effort in supported_efforts:
                        native_value = discovered_values.get(effort)
                        if isinstance(native_value, str):
                            configured_values[effort] = native_value
                configured_capabilities["reasoning_effort_values"] = configured_values
                configured_capabilities["supports_reasoning"] = bool(
                    configured_capabilities["supported_reasoning_efforts"]
                    or configured.toggle_parameter
                )
            else:
                # A native catalog descriptor is sufficient for a custom
                # OpenAI-compatible endpoint; request shaping below applies
                # the standard reasoning_effort dialect when no custom field
                # was configured.
                return discovered
        return configured_capabilities

    @staticmethod
    def _advertised_reasoning_efforts(model_info: dict[str, Any]) -> list[str] | None:
        capabilities = merge_reasoning_capabilities(
            "openai-compatible",
            str(model_info.get("id") or ""),
            advertised=model_info,
        )
        if capabilities.get("reasoning_capabilities_known") is not True:
            return None
        efforts = capabilities.get("supported_reasoning_efforts")
        return list(efforts) if isinstance(efforts, list) else []

    def _response_reasoning_is_visible(self) -> bool:
        if self.provider_name == "meta":
            return False
        return bool(
            self.provider_name != "custom"
            or self.endpoint_settings.reasoning.expose_response_reasoning
        )

    @staticmethod
    def _extract_reasoning_text(payload: dict[str, Any]) -> str | None:
        candidates = (
            payload.get("reasoning_content"),
            payload.get("reasoning"),
            payload.get("thinking"),
        )
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                return candidate
            if isinstance(candidate, list):
                parts = [
                    item.get("text", "")
                    for item in candidate
                    if isinstance(item, dict) and isinstance(item.get("text"), str)
                ]
                text = "".join(parts).strip()
                if text:
                    return text
        _, content_reasoning = EmbeddingsRerankMixin._split_text_and_reasoning(
            payload.get("content")
        )
        if content_reasoning and content_reasoning.strip():
            return content_reasoning
        return None

    @classmethod
    def _extract_stream_text(cls, *, choice: dict[str, Any], delta: dict[str, Any]) -> str | None:
        direct_candidates = (
            delta.get("content"),
            delta.get("text"),
            choice.get("text"),
        )
        for candidate in direct_candidates:
            normalized = cls._normalize_text_candidate(candidate)
            if normalized:
                return normalized

        message = choice.get("message")
        if isinstance(message, dict):
            normalized = cls._normalize_text_candidate(message.get("content"))
            if normalized:
                return normalized

        return None

    @staticmethod
    def _normalize_text_candidate(candidate: Any) -> str | None:
        text, _ = EmbeddingsRerankMixin._split_text_and_reasoning(candidate)
        return text

    @staticmethod
    def _split_text_and_reasoning(candidate: Any) -> tuple[str | None, str | None]:
        """Separate typed reasoning blocks from user-facing text blocks."""
        if isinstance(candidate, str):
            return candidate or None, None
        if isinstance(candidate, list):
            text_parts: list[str] = []
            reasoning_parts: list[str] = []
            for item in candidate:
                if isinstance(item, str):
                    text_parts.append(item)
                    continue
                if not isinstance(item, dict):
                    continue
                block_type = str(item.get("type") or "").lower()
                reasoning_value = item.get("thinking", item.get("reasoning"))
                if reasoning_value is None and block_type in {"thinking", "reasoning"}:
                    reasoning_value = item.get("text", item.get("content"))
                if isinstance(reasoning_value, str):
                    reasoning_parts.append(reasoning_value)
                elif isinstance(reasoning_value, list):
                    nested_reasoning, _ = EmbeddingsRerankMixin._split_text_and_reasoning(
                        reasoning_value
                    )
                    if nested_reasoning:
                        reasoning_parts.append(nested_reasoning)
                if block_type not in {"thinking", "reasoning"}:
                    text_value = item.get("text")
                    if isinstance(text_value, str):
                        text_parts.append(text_value)
                    nested_text = item.get("content")
                    if isinstance(nested_text, str):
                        text_parts.append(nested_text)
            text = "".join(text_parts)
            reasoning = "".join(reasoning_parts)
            return text or None, reasoning or None
        return None, None

    def _prepare_messages(self, request: ChatGenerateRequest) -> list[dict[str, Any]]:
        messages = [dict(message) for message in request.messages]
        if not messages:
            return messages
        reasoning_enabled = self._reasoning_enabled_for_request(request)
        if (
            self._uses_slash_think_controls(request)
            and request.metadata.get("reasoning_mode") != "auto"
        ):
            command = "/think" if reasoning_enabled else "/no_think"
            for index in range(len(messages) - 1, -1, -1):
                if messages[index].get("role") != "user":
                    continue

                content = str(messages[index].get("content", ""))
                normalized = self._strip_slash_think_commands(content).strip()
                final_text = f"{command}\n{normalized}".strip() if normalized else command

                if request.images:
                    # Convert content to list format for multimodal
                    multimodal_content: list[dict[str, Any]] = [
                        {"type": "text", "text": final_text},
                    ]
                    for img_b64 in request.images:
                        multimodal_content.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": self._image_input_url(img_b64)},
                            }
                        )
                    messages[index]["content"] = cast(Any, multimodal_content)
                else:
                    messages[index]["content"] = final_text
                break
        elif request.images:
            # DeepSpace may attach an image after a tool call even when the
            # selected model does not use slash-think controls. Keep this
            # provider-local and additive: requests without images are
            # unchanged.
            for index in range(len(messages) - 1, -1, -1):
                if messages[index].get("role") != "user":
                    continue
                content = messages[index].get("content", "")
                text = content if isinstance(content, str) else str(content)
                messages[index]["content"] = [
                    {"type": "text", "text": text},
                    *[
                        {
                            "type": "image_url",
                            "image_url": {"url": self._image_input_url(img_b64)},
                        }
                        for img_b64 in request.images
                    ],
                ]
                break
        if reasoning_enabled == request.reasoning_enabled:
            return self._prepare_gemma_thinking(messages, request)
        return self._prepare_gemma_thinking(
            messages, replace(request, reasoning_enabled=reasoning_enabled)
        )

    @staticmethod
    def _image_input_url(image: str) -> str:
        if image.startswith("https://"):
            return image
        try:
            return image_data_url(image)
        except ValueError as exc:
            raise ProviderCapabilityError(str(exc)) from exc

    def _reasoning_enabled_for_request(self, request: ChatGenerateRequest) -> bool:
        """Avoid an unsupported forced-tool/reasoning combination.

        Some upstream OpenAI-compatible gateways reject
        ``tool_choice=required`` when reasoning controls are present. Tool
        execution remains required; only provider-side reasoning controls are
        omitted for that planning round. Any reasoning or thinking events
        emitted naturally are still parsed.
        """
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if request.tool_choice == "required":
            if provider_type == "larprouter" and model_supports_reasoning(
                provider_type, request.model
            ):
                return request.reasoning_enabled
            if provider_type == "ollama":
                return request.reasoning_enabled
            capabilities = request.metadata.get("model_reasoning_capabilities")
            if not (
                provider_type == "lmstudio"
                and isinstance(capabilities, dict)
                and capabilities.get("reasoning_capabilities_known") is True
                and capabilities.get("supports_reasoning") is True
                and capabilities.get("request_controls_on")
            ):
                return False
        return request.reasoning_enabled

    @staticmethod
    def _reasoning_observation_enabled(request: ChatGenerateRequest) -> bool:
        """Observe provider-emitted reasoning without forcing request controls."""
        return bool(request.reasoning_enabled or request.metadata.get("reasoning_mode") == "auto")

    @staticmethod
    def _effective_tool_choice(
        request: ChatGenerateRequest,
    ) -> str | dict[str, Any] | None:
        choice = request.tool_choice
        if is_deepseek_v4_model(
            request.model
        ) and EmbeddingsRerankMixin._reasoning_observation_enabled(request):
            # DeepSeek V4 rejects tool_choice while thinking is on; omitting it
            # leaves the advertised tool list available to the model.
            return None
        if choice == "required" and not supports_required_tool_choice(
            str(request.metadata.get("provider_type") or ""), request.model
        ):
            # DeepSeek V4 rejects forced choice in its always-thinking mode;
            # keep the tools available and let the model select them.
            return "auto"
        return choice

    def _prepare_gemma_thinking(
        self,
        messages: list[dict[str, Any]],
        request: ChatGenerateRequest,
    ) -> list[dict[str, Any]]:
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if (
            not request.reasoning_enabled
            or provider_type in {"custom", "openai-compatible"}
            or not uses_gemma_think_trigger(request.model)
        ):
            return messages
        prepared = [dict(message) for message in messages]
        for message in prepared:
            if message.get("role") != "system":
                continue
            content = str(message.get("content") or "")
            if "<|think|>" in content:
                return prepared
            message["content"] = f"<|think|>\n{content}".strip() if content.strip() else "<|think|>"
            return prepared
        prepared.insert(0, {"role": "system", "content": "<|think|>"})
        return prepared
