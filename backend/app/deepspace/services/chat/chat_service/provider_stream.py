"""DeepSpaceChatService provider_stream mixin (11 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service._base import ChatServiceMixinBase
from app.deepspace.services.chat.chat_service.constants import (
    _FAKE_TOOL_MARKER_RE,
    MAX_PROVIDER_STREAM_RETRIES,
    Any,
    AsyncIterator,
    DeepSpaceMCPTool,
    ProviderRequestError,
    _NoRetryProviderRequestError,
    aioredis,
    asyncio,
    inspect,
    json,
    logger,
    re,
    time,
    uuid,
)
from app.deepspace.services.chat.chat_service.helpers import (
    _TimedProviderItem,
)


class ChatProviderStreamMixin(ChatServiceMixinBase):
    @staticmethod
    def _is_native_media_model(model_name: str) -> bool:
        """Whether a model is selected primarily for native media generation.

        Gemini image models reject function declarations.  Keeping the choice
        local to this capability avoids affecting normal chat or every other
        provider adapter.
        """

        normalized = model_name.lower()
        return any(marker in normalized for marker in ("-image", "imagegen", "nano-banana"))

    async def _cancellable_provider_stream(
        self,
        iterable: Any,
        *,
        run_id: uuid.UUID | None,
        cancel_key: str | None = None,
        deadline: float | None = None,
    ) -> AsyncIterator[Any]:
        """Poll a provider stream without leaving generation alive after Stop.

        Provider reads can wait indefinitely for their next SSE chunk. Shield
        that read in a task and poll the Redis cancellation marker plus the
        durable cancellation flag. The Redis marker is written before the API
        updates database state, so it still stops a run if that update returns
        a retryable database error.
        """
        iterator = aiter(iterable)
        pending = asyncio.create_task(anext(iterator))
        redis_client: Any | None = None
        redis_url = getattr(getattr(self, "settings", None), "redis_url", None)
        if cancel_key and redis_url:
            try:
                redis_client = aioredis.from_url(  # type: ignore[no-untyped-call]
                    redis_url,
                    decode_responses=True,
                    socket_connect_timeout=0.5,
                    socket_timeout=0.5,
                )
            except Exception:  # noqa: BLE001 - database cancellation remains the fallback
                logger.debug(
                    "Unable to initialize DeepSpace cancellation Redis client",
                    exc_info=True,
                )

        last_durable_cancel_check = 0.0
        try:
            while True:
                remaining = (deadline - time.monotonic()) if deadline is not None else None
                if remaining is not None and remaining <= 0:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                    raise TimeoutError("DeepSpace provider stream exceeded its request timeout")
                done, _ = await asyncio.wait(
                    {pending},
                    timeout=min(0.5, remaining) if remaining is not None else 0.5,
                )
                if not done:
                    cancelled = False
                    if redis_client is not None and cancel_key:
                        try:
                            cancelled = bool(await redis_client.exists(cancel_key))
                        except Exception:  # noqa: BLE001 - fall back to durable run state
                            logger.debug(
                                "DeepSpace cancellation Redis poll failed",
                                exc_info=True,
                            )
                            try:
                                await redis_client.aclose()
                            except Exception:  # noqa: BLE001 - best-effort client cleanup
                                pass
                            redis_client = None
                    now = time.monotonic()
                    check_durable_flag = (
                        redis_client is None or now - last_durable_cancel_check >= 2.0
                    )
                    if not cancelled and run_id is not None and check_durable_flag:
                        cancelled = self.runtime.is_cancel_requested(run_id=run_id)
                        last_durable_cancel_check = now
                    if cancelled:
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)
                        yield {"type": "runtime_cancelled"}
                        return
                    continue
                try:
                    item = pending.result()
                except StopAsyncIteration:
                    return
                yield _TimedProviderItem(item, time.monotonic())
                pending = asyncio.create_task(anext(iterator))
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            if redis_client is not None:
                try:
                    await redis_client.aclose()
                except Exception:  # noqa: BLE001 - best-effort client cleanup
                    logger.debug(
                        "Unable to close DeepSpace cancellation Redis client",
                        exc_info=True,
                    )
            close_iterator = getattr(iterator, "aclose", None)
            if callable(close_iterator):
                try:
                    await close_iterator()
                except Exception:  # noqa: BLE001 - preserve the stream's original outcome
                    logger.debug("Unable to close DeepSpace provider iterator", exc_info=True)

    async def _provider_stream_with_retry(
        self,
        stream_factory: Any,
        *,
        run_id: uuid.UUID | None,
        deadline: float,
        cancel_key: str | None = None,
        provider_type: str | None = None,
        image_fallback_stream_factory: Any | None = None,
        image_fallback_no_text_message: str | None = None,
    ) -> AsyncIterator[Any]:
        """Retry only provider failures that happen before any stream event.

        Retrying after partial output would duplicate tokens or tool-call
        fragments. A retry is therefore safe only when the provider failed
        before emitting usable data. Each provider attempt has its own timeout.
        """
        for attempt in range(MAX_PROVIDER_STREAM_RETRIES + 1):
            emitted = False
            try:
                configured_read_timeout = float(
                    getattr(
                        getattr(self, "settings", None),
                        "deepspace_provider_read_timeout_seconds",
                        300,
                    )
                )
                # Manus caps its asynchronous task wait at 30 minutes. The
                # generic interactive stream timeout is shorter and would
                # otherwise abandon its task while it is still running.
                if (provider_type or "").strip().lower() == "manus":
                    configured_read_timeout = max(configured_read_timeout, 1800.0)
                stream_deadline = min(
                    deadline,
                    time.monotonic() + configured_read_timeout,
                )
                async for item in self._cancellable_provider_stream(
                    stream_factory(),
                    run_id=run_id,
                    cancel_key=cancel_key,
                    deadline=stream_deadline,
                ):
                    value = item.value if isinstance(item, _TimedProviderItem) else item
                    if isinstance(value, dict) and value.get("type") == "runtime_cancelled":
                        yield value
                        return
                    emitted = True
                    yield item
                return
            except (ProviderRequestError, TimeoutError, OSError) as exc:
                if isinstance(exc, TimeoutError):
                    # Retrying an idle stream multiplies the user-visible
                    # wait. The caller's normal error/recovery path remains
                    # responsible for reporting the timeout.
                    raise
                if (
                    not emitted
                    and isinstance(exc, ProviderRequestError)
                    and self._is_image_modality_rejection(exc)
                ):
                    if image_fallback_stream_factory is not None:
                        fallback_stream = image_fallback_stream_factory()
                        if inspect.isawaitable(fallback_stream):
                            fallback_stream = await fallback_stream
                        if fallback_stream is None:
                            safe_error = _NoRetryProviderRequestError(
                                provider_name=exc.provider_name,
                                status_code=exc.status_code,
                                message=(
                                    image_fallback_no_text_message
                                    or "DeepSpace could not extract readable text from the image."
                                ),
                            )
                            raise safe_error from exc
                        fallback_timeout = float(
                            getattr(
                                getattr(self, "settings", None),
                                "deepspace_provider_read_timeout_seconds",
                                300,
                            )
                        )
                        if (provider_type or "").strip().lower() == "manus":
                            fallback_timeout = max(fallback_timeout, 1800.0)
                        fallback_deadline = min(
                            deadline,
                            time.monotonic() + fallback_timeout,
                        )
                        logger.info("Retrying rejected image request once with OCR text")
                        async for item in self._cancellable_provider_stream(
                            fallback_stream,
                            run_id=run_id,
                            cancel_key=cancel_key,
                            deadline=fallback_deadline,
                        ):
                            value = item.value if isinstance(item, _TimedProviderItem) else item
                            if isinstance(value, dict) and value.get("type") == "runtime_cancelled":
                                yield value
                                return
                            yield item
                        return
                    if image_fallback_no_text_message:
                        safe_error = _NoRetryProviderRequestError(
                            provider_name=exc.provider_name,
                            status_code=exc.status_code,
                            message=image_fallback_no_text_message,
                        )
                        raise safe_error from exc
                retryable_provider_error = not isinstance(exc, ProviderRequestError) or (
                    exc.status_code in {408, 429} or exc.status_code >= 500
                )
                if getattr(exc, "no_retry", False):
                    retryable_provider_error = False
                if (
                    emitted
                    or attempt >= MAX_PROVIDER_STREAM_RETRIES
                    or not retryable_provider_error
                ):
                    raise
                normalized_provider = (provider_type or "").strip().lower()
                base_delay = 0.25 if normalized_provider in {"lmstudio", "ollama", "vllm"} else 0.75
                delay = min(6.0, base_delay * (2**attempt))
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                await asyncio.sleep(min(delay, remaining))
                logger.warning(
                    "Retrying provider stream after pre-output failure",
                    extra={"attempt": attempt + 1, "delay_seconds": delay},
                )

    @staticmethod
    def _safe_provider_error_message(exc: ProviderRequestError) -> str:
        """Return a bounded user-facing provider error without raw HTML."""

        message = str(exc).strip()
        if not message or re.search(r"<!doctype\s+html|<html\b", message, re.IGNORECASE):
            if exc.status_code in {400, 422}:
                description = "rejected the request"
            elif exc.status_code == 429:
                description = "rate-limited the request"
            elif exc.status_code in {401, 403}:
                description = "rejected the configured credentials or access"
            elif exc.status_code == 404:
                description = "could not find the selected model or endpoint"
            elif exc.status_code in {502, 503, 504}:
                description = "is temporarily unavailable"
            else:
                description = "returned an error"
            return (
                f"The selected {exc.provider_name} provider {description} (HTTP {exc.status_code})."
            )
        message = re.sub(r"<[^>]+>", " ", message)
        message = " ".join(message.split())
        return message[:1000]

    @staticmethod
    def _provider_error_code(exc: ProviderRequestError) -> str:
        message = str(exc).casefold()
        if (
            exc.provider_name.casefold() == "openai"
            and "subscription_sharing_usage_limit_exceeded" in message
        ):
            return "CHATGPT_PLAN_USAGE_LIMIT_EXCEEDED"
        if (
            exc.provider_name.casefold() == "opencode-zen"
            and exc.status_code == 403
            and ("free tier" in message or "within opencode" in message)
        ):
            return "OPENCODE_FREE_TIER_CLIENT_ONLY"
        if exc.status_code in {400, 422}:
            return "LLM_REQUEST_REJECTED"
        if exc.status_code == 401:
            return "LLM_PROVIDER_AUTH_REJECTED"
        if exc.status_code == 403:
            return "LLM_PROVIDER_ACCESS_DENIED"
        if exc.status_code == 404:
            return "LLM_MODEL_OR_ENDPOINT_NOT_FOUND"
        if exc.status_code == 408:
            return "LLM_REQUEST_TIMEOUT"
        if exc.status_code == 429:
            return "LLM_RATE_LIMITED"
        if exc.status_code in {502, 503, 504}:
            return "LLM_PROVIDER_UNAVAILABLE"
        return "LLM_PROVIDER_ERROR"

    @staticmethod
    def _provider_error_category(exc: ProviderRequestError) -> str:
        return "request" if exc.status_code in {400, 422} else "provider"

    @staticmethod
    def _provider_error_affects_availability(exc: ProviderRequestError) -> bool:
        """Count timeouts/server errors as outages, not rejected client requests."""
        return exc.status_code == 408 or exc.status_code >= 500

    async def _request_disconnected(self, request: Any | None) -> bool:
        if request is None:
            return False
        checker = getattr(request, "is_disconnected", None)
        if not callable(checker):
            return False
        try:
            return bool(await checker())
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _connected_service_failure_message(
        mcp_bindings: dict[str, DeepSpaceMCPTool],
    ) -> str:
        service_names = sorted(
            {
                binding.server.name
                for binding in mcp_bindings.values()
                if getattr(binding, "server", None) is not None
            }
        )
        service_label = ", ".join(service_names) or "the connected service"
        return (
            f"DeepSpace could not obtain a real structured call for {service_label}. "
            f"No {service_label} action was performed."
        )

    @staticmethod
    def _looks_like_fake_tool_output(text: str) -> bool:
        """Detect tool syntax printed as prose, without ever executing it."""

        lowered = text.casefold()
        if _FAKE_TOOL_MARKER_RE.search(text) or any(
            marker in lowered
            for marker in (
                "function_calls",
                "function_call>",
                "｜dsml｜invoke",
                "｜dsml｜parameter",
            )
        ):
            return True
        normalized = text.replace("```json", "").replace("```", "").strip()
        decoder = json.JSONDecoder()
        candidates: list[object] = []
        for index, character in enumerate(normalized):
            if character not in "[{":
                continue
            try:
                payload, _end = decoder.raw_decode(normalized[index:])
            except json.JSONDecodeError:
                continue
            candidates.append(payload)

        def is_tool_payload(payload: object) -> bool:
            if isinstance(payload, list):
                return any(is_tool_payload(item) for item in payload)
            if not isinstance(payload, dict):
                return False
            keys = {str(key).casefold() for key in payload}
            if "function-call" in keys:
                return True
            if "tool_name" in keys and keys.intersection(
                {"arguments", "parameters", "tool_input", "input"}
            ):
                return True
            return any(is_tool_payload(value) for value in payload.values())

        if any(is_tool_payload(payload) for payload in candidates):
            return True
        return False

    @staticmethod
    def _is_non_work_greeting(prompt: str) -> bool:
        """Keep social greetings from accidentally resuming an old task plan."""

        normalized = re.sub(r"[^a-z]+", " ", prompt.casefold()).strip()
        return normalized in {
            "hi",
            "hi there",
            "hello",
            "hello there",
            "hey",
            "hey there",
            "good morning",
            "good afternoon",
            "good evening",
            "thanks",
            "thank you",
        }
