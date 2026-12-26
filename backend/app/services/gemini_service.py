"""Dedicated Google Gemini API communication service (language generation & streaming)."""

import asyncio
import logging
from collections.abc import AsyncIterator

import httpx
from fastapi import status
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, ExternalServiceError

logger = logging.getLogger(__name__)

GEMINI_TIMEOUT_MS = 25_000
GEMINI_RETRYABLE_CODES = {429, 500, 502, 503, 504}
GEMINI_MAX_RETRIES = 1


def map_gemini_error(exc: Exception, *, context: str = "request") -> ExternalServiceError:
    """Translate Google GenAI SDK errors into safe HTTP responses without leaking secrets."""
    code_value = getattr(exc, "code", None)

    if code_value in {401, 403}:
        return ExternalServiceError(
            "Gemini API key is invalid or unauthorized. Verify GEMINI_API_KEY in backend/.env.",
            code="gemini_auth_error",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if code_value == 429:
        return ExternalServiceError(
            "Gemini rate limit or quota reached. Please wait a moment and try again.",
            code="gemini_rate_limit",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if code_value == 404:
        return ExternalServiceError(
            "Configured Gemini model was not found or is unavailable for this account. "
            "Check GEMINI_CHAT_MODEL / GEMINI_EMBEDDING_MODEL in backend/.env.",
            code="gemini_model_not_found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if code_value == 400:
        return ExternalServiceError(
            f"Gemini rejected the {context} parameters. Check your model configuration and prompt.",
            code="gemini_bad_request",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if code_value in {408, 504}:
        return ExternalServiceError(
            f"Gemini {context} timed out. Please try again.",
            code="gemini_timeout",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, httpx.TimeoutException)):
        return ExternalServiceError(
            f"Gemini {context} timed out. Please try again.",
            code="gemini_timeout",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    if code_value is not None:
        return ExternalServiceError(
            f"Gemini service returned an error (HTTP {code_value}). Please retry.",
            code="gemini_api_error",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )
    return ExternalServiceError(
        f"Gemini {context} failed. Please check connectivity and retry.",
        code="gemini_api_error",
        status_code=status.HTTP_502_BAD_GATEWAY,
    )


def _to_gemini_contents(messages: list[dict[str, str]]) -> list[types.Content]:
    """Convert internal chat history dicts into Gemini Content objects (assistant -> model)."""
    contents: list[types.Content] = []
    for msg in messages:
        role = msg.get("role", "user")
        text = msg.get("content", "")
        if not text:
            continue
        gemini_role = "model" if role == "assistant" else "user"
        contents.append(
            types.Content(
                role=gemini_role,
                parts=[types.Part.from_text(text=text)],
            )
        )
    return contents


class GeminiService:
    """Handles Google Gemini API generation and streaming via the official google-genai SDK.

    Sole AI provider for AIVORA. Model names are read strictly from backend env vars.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if not self._settings.gemini_api_key_value:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured in backend/.env.",
                code="gemini_not_configured",
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=self._settings.gemini_api_key_value,
                http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
            )
        return self._client

    def _require_chat_model(self) -> str:
        model = self._settings.gemini_chat_model.strip()
        if not model:
            raise ConfigurationError(
                "GEMINI_CHAT_MODEL is not configured in backend/.env.",
                code="gemini_model_not_configured",
            )
        return model

    @property
    def chat_model_name(self) -> str:
        return self._settings.gemini_chat_model.strip()

    async def generate_response(
        self,
        *,
        instructions: str,
        messages: list[dict[str, str]],
    ) -> str:
        """Generate a complete response using the Gemini API with transient retry."""
        client = self._get_client()
        model = self._require_chat_model()
        contents = _to_gemini_contents(messages)
        config = types.GenerateContentConfig(system_instruction=instructions)

        last_exc: Exception | None = None
        for attempt in range(GEMINI_MAX_RETRIES + 1):
            try:
                response = await client.aio.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
                return (response.text or "").strip()
            except (genai_errors.APIError, TimeoutError, OSError, httpx.HTTPError) as exc:
                last_exc = exc
                code = getattr(exc, "code", None)
                is_timeout = isinstance(exc, (TimeoutError, httpx.TimeoutException))
                if (code in GEMINI_RETRYABLE_CODES or is_timeout) and attempt < GEMINI_MAX_RETRIES:
                    delay = 1.0 * (2**attempt)
                    logger.warning(
                        "Transient Gemini HTTP %s; retrying in %.1fs (%d/%d).",
                        code,
                        delay,
                        attempt + 1,
                        GEMINI_MAX_RETRIES,
                    )
                    await asyncio.sleep(delay)
                    continue
                logger.error("Gemini generation error: %s", type(exc).__name__)
                raise map_gemini_error(exc, context="chat request") from exc
        raise map_gemini_error(last_exc or RuntimeError("Unknown error"), context="chat request")

    async def stream_response(
        self,
        *,
        instructions: str,
        messages: list[dict[str, str]],
    ) -> AsyncIterator[str]:
        """Yield incremental text chunks using Gemini streaming mode with pre-token retry."""
        client = self._get_client()
        model = self._require_chat_model()
        contents = _to_gemini_contents(messages)
        config = types.GenerateContentConfig(system_instruction=instructions)

        last_exc: Exception | None = None
        for attempt in range(GEMINI_MAX_RETRIES + 1):
            emitted_any = False
            try:
                stream = await client.aio.models.generate_content_stream(
                    model=model,
                    contents=contents,
                    config=config,
                )
                async for chunk in stream:
                    text = getattr(chunk, "text", None)
                    if text:
                        emitted_any = True
                        yield text
                return
            except asyncio.CancelledError:
                logger.info("Gemini stream cancelled by client disconnect.")
                raise
            except (genai_errors.APIError, TimeoutError, OSError, httpx.HTTPError) as exc:
                last_exc = exc
                code = getattr(exc, "code", None)
                is_timeout = isinstance(exc, (TimeoutError, httpx.TimeoutException))
                if (
                    not emitted_any
                    and (code in GEMINI_RETRYABLE_CODES or is_timeout)
                    and attempt < GEMINI_MAX_RETRIES
                ):
                    delay = 1.0 * (2**attempt)
                    logger.warning(
                        "Transient Gemini stream HTTP %s; retrying in %.1fs (%d/%d).",
                        code,
                        delay,
                        attempt + 1,
                        GEMINI_MAX_RETRIES,
                    )
                    await asyncio.sleep(delay)
                    continue
                logger.error("Gemini streaming error: %s", type(exc).__name__)
                raise map_gemini_error(exc, context="streaming request") from exc
        raise map_gemini_error(
            last_exc or RuntimeError("Unknown error"),
            context="streaming request",
        )
