"""Dedicated embedding generation service using the official Google Gemini SDK."""

import logging

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, ExternalServiceError
from app.services.gemini_service import GEMINI_TIMEOUT_MS, map_gemini_error

logger = logging.getLogger(__name__)

EMBEDDING_BATCH_SIZE = 64


class EmbeddingService:
    """Generates and dimension-checks text embeddings strictly from backend env settings."""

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

    def _require_embedding_model(self) -> str:
        model = self._settings.gemini_embedding_model.strip()
        if not model:
            raise ConfigurationError(
                "GEMINI_EMBEDDING_MODEL is not configured in backend/.env.",
                code="gemini_embedding_model_not_configured",
            )
        return model

    @property
    def embedding_model_name(self) -> str:
        return self._settings.gemini_embedding_model.strip()

    @property
    def dimensions(self) -> int:
        return self._settings.gemini_embedding_dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate one embedding vector per text item using explicit Content objects.

        Note: passing a bare list[str] to multimodal gemini-embedding-2 merges items
        into a single embedding; wrapping each item as types.Content preserves 1:1 mapping.
        """
        if not texts:
            return []

        client = self._get_client()
        model = self._require_embedding_model()
        expected_dim = self._settings.gemini_embedding_dimensions
        config = types.EmbedContentConfig(output_dimensionality=expected_dim)

        vectors: list[list[float]] = []
        try:
            for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
                batch = texts[start : start + EMBEDDING_BATCH_SIZE]
                content_items = [
                    types.Content(parts=[types.Part.from_text(text=text)])
                    for text in batch
                ]
                response = await client.aio.models.embed_content(
                    model=model,
                    contents=content_items,
                    config=config,
                )
                embeddings = getattr(response, "embeddings", None) or []
                if len(embeddings) != len(batch):
                    raise ExternalServiceError(
                        f"Embedding count mismatch: expected {len(batch)}, received {len(embeddings)}.",
                        code="embedding_count_mismatch",
                    )
                for item in embeddings:
                    values = list(getattr(item, "values", []) or [])
                    if len(values) != expected_dim:
                        raise ConfigurationError(
                            f"Embedding dimension mismatch: expected {expected_dim}, "
                            f"received {len(values)}. "
                            "Check GEMINI_EMBEDDING_DIMENSIONS and GEMINI_EMBEDDING_MODEL.",
                            code="embedding_dimension_mismatch",
                        )
                    vectors.append(values)
        except (ConfigurationError, ExternalServiceError):
            raise
        except (genai_errors.APIError, TimeoutError, OSError, httpx.HTTPError) as exc:
            logger.error("Gemini Embeddings API error: %s", type(exc).__name__)
            raise map_gemini_error(exc, context="embedding request") from exc

        return vectors

    async def embed_query(self, query: str) -> list[float]:
        """Generate a single embedding vector for semantic search."""
        results = await self.embed_texts([query])
        return results[0] if results else []
