"""AnswerService prompt assembly and response parsing helpers (15 methods)."""

from __future__ import annotations

from app.query.services.generation.answer_service._base import AnswerServiceMixinBase
from app.query.services.generation.answer_service.constants import (
    LLM_PROVIDER_LATENCY_SECONDS,
    MAX_PROMPT_CONTEXT_SNIPPET_CHARS,
    STREAM_PREFILL_READ_TIMEOUT_SECONDS,
    Any,
    AsyncIterator,
    ChatGenerateRequest,
    Iterator,
    NonRetryableLlmError,
    ProviderRegistry,
    ProviderRequestError,
    ProviderSelectionCandidate,
    QueryType,
    RetrievedChunk,
    RetryableLlmError,
    Settings,
    importlib,
    logger,
    re,
    time,
)


class PromptsAndParseMixin(AnswerServiceMixinBase):
    def _call_llm_with_retry(
        self,
        *,
        query_text: str,
        context: str,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_override: ProviderSelectionCandidate | None = None,
        thinking_enabled: bool = False,
    ) -> tuple[str, dict[str, int]]:
        max_retries = 3
        base_delay_seconds = 1.0

        last_exc: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                return self._call_llm_provider(
                    query_text=query_text,
                    context=context,
                    previous_messages=previous_messages,
                    query_type=query_type,
                    provider_override=provider_override,
                    thinking_enabled=thinking_enabled,
                )
            except RetryableLlmError as exc:
                last_exc = exc
                if attempt == max_retries:
                    raise
                logger.warning(
                    "LLM retryable failure.",
                    extra={"attempt": attempt, "max_retries": max_retries},
                )
                time.sleep(base_delay_seconds * (2 ** (attempt - 1)))

        raise NonRetryableLlmError("Max retries exceeded.") from last_exc

    def _call_llm_provider(
        self,
        *,
        query_text: str,
        context: str,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_override: ProviderSelectionCandidate | None = None,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> tuple[str, dict[str, int]]:
        settings = self._require_settings()
        start = time.monotonic()
        registry = ProviderRegistry(settings)
        provider = (
            registry.get_chat_provider_from_selection(provider_override)
            if provider_override is not None
            else registry.get_chat_provider()
        )
        request = ChatGenerateRequest(
            model=(
                provider_override.model_name
                if provider_override is not None
                else settings.llm_model
            ),
            temperature=(
                temperature_override
                if temperature_override is not None
                else settings.llm_temperature
            ),
            max_tokens=settings.llm_max_tokens_per_request,
            messages=self._build_llm_messages(
                query_text,
                context,
                previous_messages,
                query_type,
                response_directive=response_directive,
            ),
            base_url=(
                provider_override.base_url
                if provider_override is not None and provider_override.base_url is not None
                else settings.llm_api_base_url
            ),
            api_key=(
                provider_override.api_key if provider_override is not None else settings.llm_api_key
            ),
            reasoning_enabled=thinking_enabled,
            reasoning_effort="medium" if thinking_enabled else None,
            reasoning_visibility="provider_exposed" if thinking_enabled else None,
            metadata={
                "timeout_seconds": float(settings.provider_timeout_seconds),
                "httpx_module": importlib.import_module("httpx"),
                "provider_type": (
                    provider_override.provider_type
                    if provider_override is not None
                    else settings.llm_provider
                ),
            },
        )
        try:
            result = provider.generate(request)
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, ProviderRequestError):
                if exc.status_code in (429, 500, 502, 503, 504):
                    raise RetryableLlmError(
                        f"LLM provider retryable status {exc.status_code}"
                    ) from exc
                if 400 <= exc.status_code < 500:
                    raise NonRetryableLlmError(
                        f"LLM provider non-retryable status {exc.status_code}"
                    ) from exc
            message = str(exc)
            if "status 429" in message or any(
                f"status {code}" in message for code in (500, 502, 503, 504)
            ):
                raise RetryableLlmError(f"LLM provider retryable {message}") from exc
            if "status 4" in message:
                raise NonRetryableLlmError(f"LLM provider non-retryable {message}") from exc
            raise RetryableLlmError("LLM provider request failed.") from exc
        finally:
            self._observe_provider_latency(start, provider_override=provider_override)
        return result.content, result.usage if isinstance(result.usage, dict) else {}

    async def _astream_provider_events(
        self,
        *,
        query_text: str,
        context: str,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_override: ProviderSelectionCandidate | None = None,
        structured_output: bool = True,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[dict[str, str]]:
        settings = self._require_settings()
        start = time.monotonic()
        registry = ProviderRegistry(settings)
        provider = (
            registry.get_chat_provider_from_selection(provider_override)
            if provider_override is not None
            else registry.get_chat_provider()
        )
        request = ChatGenerateRequest(
            model=(
                provider_override.model_name
                if provider_override is not None
                else settings.llm_model
            ),
            temperature=(
                temperature_override
                if temperature_override is not None
                else settings.llm_temperature
            ),
            max_tokens=settings.llm_max_tokens_per_request,
            messages=self._build_llm_messages(
                query_text,
                context,
                previous_messages,
                query_type,
                structured_output=structured_output,
                response_directive=response_directive,
            ),
            base_url=(
                provider_override.base_url
                if provider_override is not None and provider_override.base_url is not None
                else settings.llm_api_base_url
            ),
            api_key=(
                provider_override.api_key if provider_override is not None else settings.llm_api_key
            ),
            stream=True,
            reasoning_enabled=thinking_enabled,
            reasoning_effort="medium" if thinking_enabled else None,
            reasoning_visibility="provider_exposed" if thinking_enabled else None,
            metadata={
                "timeout_seconds": float(settings.provider_timeout_seconds),
                "read_timeout_seconds": STREAM_PREFILL_READ_TIMEOUT_SECONDS,
                "httpx_module": importlib.import_module("httpx"),
                "provider_type": (
                    provider_override.provider_type
                    if provider_override is not None
                    else settings.llm_provider
                ),
            },
        )
        try:
            stream_events = getattr(provider, "stream_generate_events", None)
            if callable(stream_events):
                async for event in stream_events(request):
                    event_type = str(event.get("type", "delta"))
                    text = str(event.get("text", ""))
                    if text:
                        yield {"type": event_type, "text": text}
                return
            async for content in provider.stream_generate(request):
                if content:
                    yield {"type": "delta", "text": content}
        except RetryableLlmError:
            raise
        except NonRetryableLlmError:
            raise
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            if "status 429" in message or any(
                f"status {code}" in message for code in (500, 502, 503, 504)
            ):
                raise RetryableLlmError(f"LLM provider retryable {message}") from exc
            if "status 4" in message:
                raise NonRetryableLlmError(f"LLM provider non-retryable {message}") from exc
            if isinstance(exc, RetryableLlmError | NonRetryableLlmError):
                raise
            raise RetryableLlmError(f"Streaming request failed: {message}") from exc
        finally:
            self._observe_provider_latency(start, provider_override=provider_override)

    async def _astream_open_chat_provider_events(
        self,
        *,
        query_text: str,
        previous_messages: list[dict[str, str]] | None = None,
        provider_override: ProviderSelectionCandidate | None = None,
        structured_output: bool = False,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[dict[str, str]]:
        settings = self._require_settings()
        start = time.monotonic()
        registry = ProviderRegistry(settings)
        provider = (
            registry.get_chat_provider_from_selection(provider_override)
            if provider_override is not None
            else registry.get_chat_provider()
        )
        request = ChatGenerateRequest(
            model=(
                provider_override.model_name
                if provider_override is not None
                else settings.llm_model
            ),
            temperature=(
                temperature_override
                if temperature_override is not None
                else settings.llm_temperature
            ),
            max_tokens=settings.llm_max_tokens_per_request,
            messages=self._build_open_chat_messages(
                query_text,
                previous_messages,
                structured_output=structured_output,
                response_directive=response_directive,
            ),
            base_url=(
                provider_override.base_url
                if provider_override is not None and provider_override.base_url is not None
                else settings.llm_api_base_url
            ),
            api_key=(
                provider_override.api_key if provider_override is not None else settings.llm_api_key
            ),
            stream=True,
            reasoning_enabled=thinking_enabled,
            reasoning_effort="medium" if thinking_enabled else None,
            reasoning_visibility="provider_exposed" if thinking_enabled else None,
            metadata={
                "timeout_seconds": float(settings.provider_timeout_seconds),
                "read_timeout_seconds": STREAM_PREFILL_READ_TIMEOUT_SECONDS,
                "httpx_module": importlib.import_module("httpx"),
                "provider_type": (
                    provider_override.provider_type
                    if provider_override is not None
                    else settings.llm_provider
                ),
            },
        )
        try:
            stream_events = getattr(provider, "stream_generate_events", None)
            if callable(stream_events):
                async for event in stream_events(request):
                    event_type = str(event.get("type", "delta"))
                    text = str(event.get("text", ""))
                    if text:
                        yield {"type": event_type, "text": text}
                return
            async for content in provider.stream_generate(request):
                if content:
                    yield {"type": "delta", "text": content}
        except RetryableLlmError:
            raise
        except NonRetryableLlmError:
            raise
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            if "status 429" in message or any(
                f"status {code}" in message for code in (500, 502, 503, 504)
            ):
                raise RetryableLlmError(f"LLM provider retryable {message}") from exc
            if "status 4" in message:
                raise NonRetryableLlmError(f"LLM provider non-retryable {message}") from exc
            raise RetryableLlmError("LLM provider request failed.") from exc
        finally:
            self._observe_provider_latency(start, provider_override=provider_override)

    async def _astream_provider_text(
        self,
        *,
        query_text: str,
        context: str,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_override: ProviderSelectionCandidate | None = None,
        structured_output: bool = True,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        async for event in self._astream_provider_events(
            query_text=query_text,
            context=context,
            previous_messages=previous_messages,
            query_type=query_type,
            provider_override=provider_override,
            structured_output=structured_output,
            response_directive=response_directive,
            temperature_override=temperature_override,
            thinking_enabled=thinking_enabled,
        ):
            if event["type"] == "delta":
                yield event["text"]

    def _stream_provider_text(
        self,
        *,
        query_text: str,
        context: str,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_override: ProviderSelectionCandidate | None = None,
        structured_output: bool = True,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> Iterator[str]:
        settings = self._require_settings()
        start = time.monotonic()
        registry = ProviderRegistry(settings)
        provider = (
            registry.get_chat_provider_from_selection(provider_override)
            if provider_override is not None
            else registry.get_chat_provider()
        )
        request = ChatGenerateRequest(
            model=(
                provider_override.model_name
                if provider_override is not None
                else settings.llm_model
            ),
            temperature=(
                temperature_override
                if temperature_override is not None
                else settings.llm_temperature
            ),
            max_tokens=settings.llm_max_tokens_per_request,
            messages=self._build_llm_messages(
                query_text,
                context,
                previous_messages,
                query_type,
                structured_output=structured_output,
                response_directive=response_directive,
            ),
            base_url=(
                provider_override.base_url
                if provider_override is not None and provider_override.base_url is not None
                else settings.llm_api_base_url
            ),
            api_key=(
                provider_override.api_key if provider_override is not None else settings.llm_api_key
            ),
            stream=True,
            reasoning_enabled=thinking_enabled,
            reasoning_effort="medium" if thinking_enabled else None,
            reasoning_visibility="provider_exposed" if thinking_enabled else None,
            metadata={
                "timeout_seconds": float(settings.provider_timeout_seconds),
                "read_timeout_seconds": STREAM_PREFILL_READ_TIMEOUT_SECONDS,
                "httpx_module": importlib.import_module("httpx"),
                "provider_type": (
                    provider_override.provider_type
                    if provider_override is not None
                    else settings.llm_provider
                ),
            },
        )
        try:
            yield from provider.stream_generate_sync(request)
        except RetryableLlmError:
            raise
        except NonRetryableLlmError:
            raise
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            if "status 429" in message or any(
                f"status {code}" in message for code in (500, 502, 503, 504)
            ):
                raise RetryableLlmError(f"LLM provider retryable {message}") from exc
            if "status 4" in message:
                raise NonRetryableLlmError(f"LLM provider non-retryable {message}") from exc

            if isinstance(exc, RetryableLlmError | NonRetryableLlmError):
                raise
            raise RetryableLlmError(f"Streaming request failed: {message}") from exc
        finally:
            self._observe_provider_latency(start, provider_override=provider_override)

    @staticmethod
    def _extract_markdown_suggestions(text: str) -> list[str]:
        # Handle ---suggestions--- or *suggestions--- or ### Suggestions
        patterns = [
            r"(?i)(?:---|\*|###)\s*suggestions\s*(?:---|:)?\s*\n(.*?)(?:\n\s*(?:---|\*|###)|$)",
            r"(?i)follow[ -]up questions:?\s*\n(.*?)(?:\n\n|$)",
        ]
        suggestions: list[str] = []
        for pattern in patterns:
            for match in re.finditer(pattern, text, re.DOTALL):
                raw = match.group(1).strip()
                lines = [
                    line.strip().strip("*- ").strip()
                    for line in raw.splitlines()
                    if line.strip() and len(line.strip().strip("-*# ")) > 0
                ]
                suggestions.extend(lines)
        return suggestions

    @staticmethod
    def _strip_markdown_metadata(text: str) -> str:
        # Strip suggestions and other metadata blocks
        patterns = [
            r"(?i)(?:---|\*|###)\s*suggestions\s*(?:---|:)?\s*\n.*?(?:\n\s*(?:---|\*|###)|$)",
            r"(?i)follow[ -]up questions:?\s*\n.*?(?:\n\n|$)",
            r"(?i)---chart data---.*?(?:\n---|$)",
        ]
        cleaned = text
        for pattern in patterns:
            cleaned = re.sub(pattern, "", cleaned, flags=re.DOTALL)
        # Also clean up trailing separators if any
        cleaned = re.sub(r"\n\s*(?:---|\*|###)\s*$", "", cleaned)
        return cleaned.strip()

    def _require_settings(self) -> Settings:
        if self.settings is None:
            raise NonRetryableLlmError("LLM settings are not configured.")
        return self.settings

    def _observe_provider_latency(
        self,
        start: float,
        *,
        provider_override: ProviderSelectionCandidate | None = None,
    ) -> None:
        settings = self.settings
        if settings is None:
            return
        try:
            LLM_PROVIDER_LATENCY_SECONDS.labels(
                provider=(
                    provider_override.provider_type
                    if provider_override is not None
                    else settings.llm_provider
                ),
                model=(
                    provider_override.model_name
                    if provider_override is not None
                    else settings.llm_model
                ),
            ).observe(time.monotonic() - start)
        except Exception:  # noqa: BLE001
            logger.debug("Failed to record LLM latency metric.", exc_info=True)

    @staticmethod
    def _redact_provider_failure_reason(reason: str) -> str:
        lowered = reason.lower()
        if "429" in lowered:
            return "rate_limited"
        if any(code in lowered for code in ("500", "502", "503", "504", "timeout")):
            return "provider_unavailable"
        if "401" in lowered or "403" in lowered:
            return "provider_auth_failed"
        if "400" in lowered or "422" in lowered:
            return "provider_request_invalid"
        return "provider_failure"

    def _build_provider_failure_event_data(
        self,
        *,
        code: str,
        message: str,
        provider_candidate: ProviderSelectionCandidate | None,
        fallback_used: bool,
        reason: str,
    ) -> dict[str, Any]:
        return {
            "code": code,
            "message": message,
            "provider": (
                {
                    "type": provider_candidate.provider_type,
                    "model": provider_candidate.model_name,
                    "source": provider_candidate.source,
                }
                if provider_candidate is not None
                else None
            ),
            "fallback_used": fallback_used,
            "reason": self._redact_provider_failure_reason(reason),
        }

    def _env_provider_candidate(self) -> ProviderSelectionCandidate:
        settings = self._require_settings()
        return ProviderSelectionCandidate(
            provider_type=settings.llm_provider,
            model_name=settings.llm_model,
            feature_scope="chat",
            source="env_fallback",
            base_url=settings.llm_api_base_url,
            api_key=settings.llm_api_key,
            metadata={"compatibility_fallback": True},
        )

    @staticmethod
    def _build_prompt_context(chunks: list[RetrievedChunk]) -> str:
        lines: list[str] = []
        for index, item in enumerate(chunks, start=1):
            snippet = " ".join(item.content.strip().split())
            if len(snippet) > MAX_PROMPT_CONTEXT_SNIPPET_CHARS:
                snippet = snippet[: MAX_PROMPT_CONTEXT_SNIPPET_CHARS - 3] + "..."
            lines.append(f"[{index}] (File: {item.filename}) Content: {snippet}")
        return "\n".join(lines)

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        normalized = text.strip()
        if not normalized:
            return 0
        return len(normalized.split())
