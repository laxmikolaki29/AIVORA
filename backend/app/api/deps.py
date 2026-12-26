"""Shared FastAPI dependencies for owner resolution, DB sessions, and all 9 services."""

import re
from functools import lru_cache

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestError
from app.services.chunking_service import ChunkingService
from app.services.conversation_service import ConversationService
from app.services.document_service import DocumentService
from app.services.embedding_service import EmbeddingService
from app.services.gemini_service import GeminiService
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.supabase_vector_service import SupabaseVectorService
from app.services.text_extraction_service import TextExtractionService

DEFAULT_OWNER_ID = "local-default"
_OWNER_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{1,120}$")


def get_current_owner_id(
    x_owner_id: str | None = Header(default=None, alias="X-Owner-Id"),
) -> str:
    """Resolve and validate the caller's owner ID for document and conversation isolation."""
    if x_owner_id is None or not x_owner_id.strip():
        return DEFAULT_OWNER_ID
    cleaned = x_owner_id.strip()
    if not _OWNER_ID_PATTERN.match(cleaned):
        raise BadRequestError(
            "Invalid X-Owner-Id header format.",
            code="invalid_owner_id",
        )
    return cleaned


@lru_cache
def _cached_gemini_service() -> GeminiService:
    return GeminiService(get_settings())


@lru_cache
def _cached_embedding_service() -> EmbeddingService:
    return EmbeddingService(get_settings())


@lru_cache
def _cached_supabase_vector_service() -> SupabaseVectorService:
    return SupabaseVectorService(get_settings())


@lru_cache
def _cached_text_extractor() -> TextExtractionService:
    return TextExtractionService()


@lru_cache
def _cached_conversation_service() -> ConversationService:
    return ConversationService()


def get_gemini_service() -> GeminiService:
    return _cached_gemini_service()


def get_embedding_service() -> EmbeddingService:
    return _cached_embedding_service()


def get_vector_service() -> SupabaseVectorService:
    return _cached_supabase_vector_service()


def get_text_extraction_service() -> TextExtractionService:
    return _cached_text_extractor()


def get_chunking_service(settings: Settings = Depends(get_settings)) -> ChunkingService:
    return ChunkingService(
        chunk_size_tokens=settings.chunk_size_tokens,
        chunk_overlap_tokens=settings.chunk_overlap_tokens,
        max_chunk_length_chars=settings.max_chunk_length_chars,
    )


def get_conversation_service() -> ConversationService:
    return _cached_conversation_service()


def get_document_service(
    settings: Settings = Depends(get_settings),
    text_extractor: TextExtractionService = Depends(get_text_extraction_service),
    chunker: ChunkingService = Depends(get_chunking_service),
    embeddings: EmbeddingService = Depends(get_embedding_service),
    vector_store: SupabaseVectorService = Depends(get_vector_service),
) -> DocumentService:
    return DocumentService(settings, text_extractor, chunker, embeddings, vector_store)


def get_retrieval_service(
    settings: Settings = Depends(get_settings),
    embeddings: EmbeddingService = Depends(get_embedding_service),
    vector_store: SupabaseVectorService = Depends(get_vector_service),
) -> RetrievalService:
    return RetrievalService(settings, embeddings, vector_store)


def get_rag_service(
    settings: Settings = Depends(get_settings),
    gemini_service: GeminiService = Depends(get_gemini_service),
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
) -> RAGService:
    return RAGService(settings, gemini_service, retrieval_service)


__all__ = [
    "AsyncSession",
    "DEFAULT_OWNER_ID",
    "get_chunking_service",
    "get_conversation_service",
    "get_current_owner_id",
    "get_db_session",
    "get_document_service",
    "get_embedding_service",
    "get_gemini_service",
    "get_rag_service",
    "get_retrieval_service",
    "get_settings",
    "get_text_extraction_service",
    "get_vector_service",
]
