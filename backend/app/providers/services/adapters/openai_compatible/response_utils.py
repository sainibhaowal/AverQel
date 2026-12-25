"""OpenAICompatibleProvider usage, reasoning, tool-call, and error helpers (16 methods)."""

from __future__ import annotations

from app.providers.services.adapters.openai_compatible._base import OpenAICompatibleMixinBase
from app.providers.services.adapters.openai_compatible.constants import (
    Any,
    ChatGenerateRequest,
    model_supports_reasoning,
    set_json_path,
    uses_enable_thinking_controls,
    uses_groq_reasoning_api,
    uses_slash_think_controls,
)


class ResponseUtilsMixin(OpenAICompatibleMixinBase):
    @staticmethod
    def _strip_slash_think_commands(content: str) -> str:
        lines = [line for line in content.splitlines() if line.strip()]
        filtered_lines = [line for line in lines if line.strip() not in {"/think", "/no_think"}]
        return "\n".join(filtered_lines)

    def _apply_reasoning_request_settings(
        self, payload: dict[str, Any], request: ChatGenerateRequest
    ) -> None:
        reasoning_enabled = self._reasoning_enabled_for_request(request)
        if request.metadata.get("reasoning_mode") == "auto" and not reasoning_enabled:
            # Auto mode observes provider-emitted reasoning without sending a
            # provider-specific enable/disable switch. This preserves model
            # defaults and avoids forcing unsupported thinking combinations.
            return
        model_capabilities = request.metadata.get("model_reasoning_capabilities")
        if (
            isinstance(model_capabilities, dict)
            and model_capabilities.get("reasoning_capabilities_known") is True
            and model_capabilities.get("supports_reasoning") is not True
        ):
            return
        if self.provider_name == "custom":
            settings = self.endpoint_settings.reasoning
            if settings.effort_parameter or settings.toggle_parameter:
                self._apply_custom_reasoning_settings(payload, request, enabled=reasoning_enabled)
            else:
                self._apply_discovered_reasoning_settings(
                    payload,
                    request,
                    reasoning_enabled=reasoning_enabled,
                )
            return
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if provider_type == "larprouter":
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type == "nvidia-nim":
            lowered_model = request.model.casefold().replace("_", "-")
            # Nemotron's NIM API documents reasoning together with tool calls;
            # retain the user's choice when the generic tool guard suppresses
            # reasoning fields for less capable compatible gateways.
            reasoning_enabled = request.reasoning_enabled
            if "nemotron-3-ultra" in lowered_model:
                payload["reasoning_effort"] = (
                    "none"
                    if not reasoning_enabled
                    else {"medium": "medium", "high": "high"}.get(
                        request.reasoning_effort or "high", "high"
                    )
                )
            elif "nemotron-3-super" in lowered_model:
                payload["reasoning_effort"] = (
                    "none"
                    if not reasoning_enabled
                    else {"low": "low", "high": "high"}.get(
                        request.reasoning_effort or "high", "high"
                    )
                )
            elif "nemotron-3-nano-30b-a3b" in lowered_model:
                set_json_path(
                    payload,
                    "chat_template_kwargs.enable_thinking",
                    bool(reasoning_enabled),
                )
            else:
                self._apply_discovered_reasoning_settings(
                    payload,
                    request,
                    reasoning_enabled=reasoning_enabled,
                )
            return
        if provider_type == "moonshot":
            lowered_model = request.model.casefold()
            if "kimi-k3" in lowered_model:
                if reasoning_enabled:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "high",
                        "high": "high",
                        "very_high": "max",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "extreme_high", "max")
                # K3 always reasons. Omitting this field preserves its default
                # when AverQel's reasoning switch is off.
                return
            if "kimi-k2.7-code" in lowered_model:
                # K2.7-Code cannot disable thinking and rejects a disable value.
                return
            if "kimi-k2.6" in lowered_model:
                payload["thinking"] = {"type": "enabled" if reasoning_enabled else "disabled"}
                return
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type == "zai":
            lowered_model = request.model.casefold()
            if "glm-5.3" in lowered_model:
                if reasoning_enabled:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "high",
                        "high": "high",
                        "very_high": "max",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "extreme_high", "max")
                # GLM-5.3 has no thinking toggle and always reasons.
                return
            if "glm-5.2" in lowered_model:
                if reasoning_enabled:
                    payload["thinking"] = {"type": "enabled"}
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                        "very_high": "xhigh",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "medium", "medium")
                else:
                    payload["thinking"] = {"type": "disabled"}
                    payload["reasoning_effort"] = "none"
                return
            if any(
                token in lowered_model
                for token in ("glm-5.1", "glm-5", "glm-4.7", "glm-4.6", "glm-4.5")
            ):
                payload["thinking"] = {"type": "enabled" if reasoning_enabled else "disabled"}
                return
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type in {"mistral", "meta"} and not self.model_supports_reasoning(
            request.model
        ):
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type == "mistral":
            is_zai = "zai-glm-5-3" in request.model.casefold()
            if reasoning_enabled:
                if is_zai:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "high": "high",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "low", "low")
                else:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                        "very_high": "xhigh",
                        "extreme_high": "xhigh",
                    }.get(request.reasoning_effort or "medium", "medium")
            else:
                if is_zai:
                    payload.pop("reasoning_effort", None)
                else:
                    payload["reasoning_effort"] = "none"
            return
        if provider_type == "meta":
            # Meta's Muse Spark API accepts reasoning_effort but documents no
            # "none" value. Omit the field when the user selects Off.
            if reasoning_enabled:
                effort = {
                    "low": "low",
                    "medium": "medium",
                    "high": "high",
                    "very_high": "xhigh",
                    "extreme_high": (
                        "xhigh"
                        if "contributor" in request.model.casefold()
                        or "muse-spark-1.3" not in request.model.casefold()
                        else "max"
                    ),
                }.get(request.reasoning_effort or "medium", "medium")
                if self.endpoint_settings.api_mode == "responses":
                    set_json_path(payload, "reasoning.effort", effort)
                else:
                    payload["reasoning_effort"] = effort
            return
        if self._uses_groq_reasoning_api(request):
            if reasoning_enabled:
                payload["reasoning_effort"] = request.reasoning_effort or "medium"
                payload["include_reasoning"] = True
            else:
                payload["include_reasoning"] = False
                payload.pop("reasoning_effort", None)
            return
        if str(request.metadata.get("provider_type") or "").lower() == "deepseek":
            if reasoning_enabled:
                deepseek_effort = {
                    "low": "low",
                    "medium": "high",
                    "high": "high",
                    "very_high": "max",
                    "extreme_high": "max",
                }.get(request.reasoning_effort or "medium", "high")
                payload["thinking"] = {"type": "enabled"}
                payload["reasoning_effort"] = deepseek_effort
            else:
                payload["thinking"] = {"type": "disabled"}
                payload["reasoning_effort"] = "none"
            return
        if str(request.metadata.get("provider_type") or "").lower() == "lmstudio":
            model_capabilities = request.metadata.get("model_reasoning_capabilities")
            if (
                isinstance(model_capabilities, dict)
                and model_capabilities.get("reasoning_capabilities_known") is True
                and model_capabilities.get("request_controls_on")
            ):
                self._apply_discovered_reasoning_settings(
                    payload,
                    request,
                    reasoning_enabled=reasoning_enabled,
                )
                return
            payload["reasoning"] = (
                request.reasoning_effort or "medium" if reasoning_enabled else "off"
            )
            if self._uses_enable_thinking_controls(request):
                payload["enable_thinking"] = bool(reasoning_enabled)
                if reasoning_enabled:
                    payload["reasoning_effort"] = request.reasoning_effort or "medium"
                else:
                    payload.pop("reasoning_effort", None)
            return
        if not self.model_supports_reasoning(request.model):
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if self._uses_enable_thinking_controls(request):
            payload["enable_thinking"] = bool(reasoning_enabled)
            if reasoning_enabled:
                payload["reasoning_effort"] = request.reasoning_effort or "medium"
            else:
                payload.pop("reasoning_effort", None)
        if not reasoning_enabled:
            return
        payload["reasoning"] = {"effort": request.reasoning_effort or "medium"}

    def _apply_discovered_reasoning_settings(
        self,
        payload: dict[str, Any],
        request: ChatGenerateRequest,
        *,
        reasoning_enabled: bool,
    ) -> None:
        """Apply provider-advertised controls for models without a name profile."""
        capabilities = request.metadata.get("model_reasoning_capabilities")
        if not isinstance(capabilities, dict):
            return
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if (
            request.tool_choice == "required"
            and provider_type not in {"ollama", "lmstudio"}
            and not (
                provider_type == "larprouter"
                and model_supports_reasoning(provider_type, request.model)
            )
        ):
            return
        if capabilities.get("reasoning_capabilities_known") is not True:
            return
        if capabilities.get("supports_reasoning") is not True:
            return

        raw_efforts = capabilities.get("supported_reasoning_efforts")
        efforts = (
            [item for item in raw_efforts if isinstance(item, str)]
            if isinstance(raw_efforts, list)
            else []
        )
        raw_values = capabilities.get("reasoning_effort_values")
        effort_values = raw_values if isinstance(raw_values, dict) else {}
        controls_key = "request_controls_on" if reasoning_enabled else "request_controls_off"
        raw_controls = capabilities.get(controls_key)
        controls = (
            {item for item in raw_controls if isinstance(item, str)}
            if isinstance(raw_controls, list)
            else set()
        )
        if not controls and reasoning_enabled and efforts:
            # The catalog gives us exact supported levels but some OpenAI-style
            # catalogs omit the field name. Use only the documented dialects
            # whose provider adapter owns this mapping.
            if provider_type in {
                "custom",
                "openai-compatible",
                "openai",
                "nvidia-nim",
                "groq",
                "groq-openai-compatible",
                "lmstudio",
                "mistral",
                "moonshot",
                "zai",
                "vllm",
            }:
                controls = {"reasoning_effort"}
                if provider_type in {"groq", "groq-openai-compatible"}:
                    controls.add("include_reasoning")
            elif provider_type == "openrouter":
                controls = {"reasoning"}
            elif provider_type == "meta":
                controls = (
                    {"reasoning"}
                    if self.endpoint_settings.api_mode == "responses"
                    else {"reasoning_effort"}
                )
        if (
            not reasoning_enabled
            and not controls
            and capabilities.get("supports_thinking_toggle") is True
        ):
            if provider_type in {
                "custom",
                "openai-compatible",
                "openai",
                "nvidia-nim",
                "mistral",
                "moonshot",
                "zai",
                "vllm",
            }:
                controls = {"reasoning_effort_none"}
                if provider_type in {"moonshot", "zai"}:
                    controls.add("thinking_disabled")
            elif provider_type == "lmstudio":
                controls = {"reasoning_effort_none"}
            elif provider_type in {"groq", "groq-openai-compatible"}:
                controls = {"include_reasoning_false"}

        if reasoning_enabled:
            effort = request.reasoning_effort
            if efforts and effort not in efforts:
                return
            if not effort and efforts:
                effort = efforts[0]
            native_effort = effort_values.get(effort, effort) if effort else None
            if native_effort == "thinking":
                has_toggle_control = bool(
                    controls & {"thinking_enabled", "enable_thinking_true", "include_reasoning"}
                )
                native_effort = None if has_toggle_control else "medium"
            elif native_effort == "off":
                native_effort = "none"
            if "reasoning_effort" in controls and native_effort:
                payload["reasoning_effort"] = native_effort
            if "reasoning" in controls and native_effort:
                set_json_path(payload, "reasoning.effort", native_effort)
            if "thinking_enabled" in controls:
                payload["thinking"] = {"type": "enabled"}
            if "enable_thinking_true" in controls:
                payload["enable_thinking"] = True
            if "include_reasoning" in controls:
                payload["include_reasoning"] = True
            return

        if "reasoning_effort_none" in controls:
            payload["reasoning_effort"] = effort_values.get("off", "none")
        if "enable_thinking_false" in controls:
            payload["enable_thinking"] = False
        if "thinking_disabled" in controls:
            payload["thinking"] = {"type": "disabled"}
        if "include_reasoning_false" in controls:
            payload["include_reasoning"] = False
        if "omit_reasoning_effort" in controls:
            payload.pop("reasoning_effort", None)

    def _apply_custom_reasoning_settings(
        self,
        payload: dict[str, Any],
        request: ChatGenerateRequest,
        *,
        enabled: bool,
    ) -> None:
        settings = self.endpoint_settings.reasoning
        if enabled:
            effort = request.reasoning_effort
            if (
                settings.effort_parameter
                and effort in settings.supported_efforts
                and effort in settings.effort_values
            ):
                set_json_path(payload, settings.effort_parameter, settings.effort_values[effort])
            if settings.toggle_parameter:
                set_json_path(payload, settings.toggle_parameter, settings.toggle_enabled_value)
            return
        if settings.toggle_parameter:
            set_json_path(payload, settings.toggle_parameter, settings.toggle_disabled_value)
        if settings.effort_parameter and settings.effort_off_value is not None:
            set_json_path(payload, settings.effort_parameter, settings.effort_off_value)

    @staticmethod
    def _uses_groq_reasoning_api(request: ChatGenerateRequest) -> bool:
        return uses_groq_reasoning_api(
            str(request.metadata.get("provider_type") or ""),
            request.model,
            base_url=request.base_url,
        )

    def _uses_slash_think_controls(self, request: ChatGenerateRequest) -> bool:
        return uses_slash_think_controls(
            str(request.metadata.get("provider_type") or self.provider_name),
            request.model,
        )

    @classmethod
    def _uses_enable_thinking_controls(cls, request: ChatGenerateRequest) -> bool:
        return uses_enable_thinking_controls(
            str(request.metadata.get("provider_type") or cls.provider_name),
            request.model,
        )

    @classmethod
    def _extract_tagged_reasoning_content(
        cls,
        content: str,
        *,
        enabled: bool,
        model: str | None = None,
    ) -> tuple[str | None, str | None]:
        if (
            "<think>" not in content
            and "</think>" not in content
            and not cls._contains_gemma_channel_reasoning(content)
        ):
            return None, None
        state = "answer"
        parsed_events, _ = cls._split_stream_content_for_reasoning(
            content,
            state=state,
            enabled=enabled,
            model=model,
        )
        answer_parts: list[str] = []
        thinking_parts: list[str] = []
        for event_type, text in parsed_events:
            if event_type == "thinking":
                thinking_parts.append(text)
            elif event_type == "delta":
                answer_parts.append(text)
        answer = "".join(answer_parts).strip()
        thinking = "".join(thinking_parts).strip() or None
        return thinking, answer

    @classmethod
    def _contains_gemma_channel_reasoning(cls, content: str) -> bool:
        return cls._GEMMA_CHANNEL_THOUGHT in content or cls._GEMMA_CHANNEL_END in content

    @classmethod
    def _split_stream_content_for_reasoning(
        cls,
        content: str,
        *,
        state: str,
        enabled: bool,
        model: str | None = None,
    ) -> tuple[list[tuple[str, str]], str]:
        if state == "gemma_thought" or cls._contains_gemma_channel_reasoning(content):
            return cls._split_gemma_channel_content(
                content,
                state=state,
                enabled=enabled,
            )
        return cls._split_stream_content_by_reasoning_tags(
            content,
            state=state,
            enabled=enabled,
        )

    @classmethod
    def _split_gemma_channel_content(
        cls,
        content: str,
        *,
        state: str,
        enabled: bool,
    ) -> tuple[list[tuple[str, str]], str]:
        if state == "answer" and not cls._contains_gemma_channel_reasoning(content):
            return ([("delta", content)] if content else []), state

        events: list[tuple[str, str]] = []
        cursor = 0
        mode = state if state in {"answer", "gemma_thought"} else "answer"
        while cursor < len(content):
            if mode == "answer":
                start = content.find(cls._GEMMA_CHANNEL_THOUGHT, cursor)
                if start == -1:
                    remaining = content[cursor:]
                    if remaining:
                        events.append(("delta", remaining))
                    break
                answer_text = content[cursor:start]
                if answer_text:
                    events.append(("delta", answer_text))
                cursor = start + len(cls._GEMMA_CHANNEL_THOUGHT)
                if cursor < len(content) and content[cursor] == "\n":
                    cursor += 1
                mode = "gemma_thought"
                continue

            end = content.find(cls._GEMMA_CHANNEL_END, cursor)
            if end == -1:
                reasoning_text = content[cursor:]
                if reasoning_text:
                    events.append(("thinking", reasoning_text))
                cursor = len(content)
                break
            reasoning_text = content[cursor:end]
            if reasoning_text:
                events.append(("thinking", reasoning_text.rstrip()))
            cursor = end + len(cls._GEMMA_CHANNEL_END)
            if cursor < len(content) and content[cursor] == "\n":
                cursor += 1
            mode = "answer"
        return events, mode

    @classmethod
    def _split_stream_content_by_reasoning_tags(
        cls,
        content: str,
        *,
        state: str,
        enabled: bool,
    ) -> tuple[list[tuple[str, str]], str]:
        if state == "answer" and not cls._should_parse_tagged_reasoning(content):
            return ([("delta", content)] if content else []), state
        events: list[tuple[str, str]] = []

        cursor = 0
        mode = state
        while cursor < len(content):
            if mode == "answer":
                start = content.find("<think>", cursor)
                if start == -1:
                    remaining = content[cursor:]
                    if remaining:
                        events.append(("delta", remaining))
                    break
                answer_text = content[cursor:start]
                if answer_text:
                    events.append(("delta", answer_text))
                cursor = start + len("<think>")
                mode = "thinking"
                continue
            end = content.find("</think>", cursor)
            if end == -1:
                reasoning_text = content[cursor:]
                if reasoning_text:
                    events.append(("thinking", reasoning_text))
                cursor = len(content)
                break
            reasoning_text = content[cursor:end]
            if reasoning_text:
                events.append(("thinking", reasoning_text.rstrip()))
            cursor = end + len("</think>")
            mode = "answer"
        return events, mode

    @classmethod
    def _should_parse_tagged_reasoning(cls, content: str) -> bool:
        return "<think>" in content or "</think>" in content

    @staticmethod
    def _is_embedding_model_name(model_name: str) -> bool:
        lowered = model_name.lower()
        return lowered.startswith("text-embedding") or "embed" in lowered

    @staticmethod
    def _is_meta_non_chat_model(model_name: str) -> bool:
        lowered = model_name.casefold().replace("_", "-")
        return any(
            token in lowered for token in ("muse-image", "muse-voice", "sam-", "segment-anything")
        )

    @classmethod
    def _is_chat_model_name(cls, model_name: str) -> bool:
        lowered = model_name.lower()
        if cls._is_embedding_model_name(lowered):
            return False
        excluded = (
            "moderation",
            "tts",
            "transcribe",
            "transcription",
            "realtime",
            "audio",
            "image",
            "dall",
            "whisper",
            "sora",
            "rerank",
        )
        if any(token in lowered for token in excluded):
            return False
        return True
