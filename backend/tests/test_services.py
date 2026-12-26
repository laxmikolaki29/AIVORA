"""Unit tests verifying each modular service boundary works cleanly without live API calls."""

from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.exceptions import BadRequestError, ConfigurationError
from app.services.chunking_service import ChunkingService
from app.services.embedding_service import EmbeddingService
from app.services.gemini_service import GeminiService
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.supabase_vector_service import SupabaseVectorService
from app.services.text_extraction_service import ParsedSection, TextExtractionService


def test_text_extraction_service_validates_and_extracts(tmp_path: Path):
    svc = TextExtractionService()
    assert svc.validate_extension("guide.md") == "md"
    with pytest.raises(BadRequestError):
        svc.validate_extension("bad.zip")

    md = tmp_path / "guide.md"
    md.write_text("# AIVORA\n\nIntelligence That Understands You.", encoding="utf-8")
    parsed = svc.extract(md, "md")
    assert len(parsed.sections) == 1
    assert "AIVORA" in parsed.sections[0].text


def test_chunking_service_splits_with_metadata():
    svc = ChunkingService(chunk_size_tokens=150, chunk_overlap_tokens=20)
    text = " ".join(f"Sentence {i} describes modular chunking." for i in range(100))
    chunks = svc.chunk([ParsedSection(text=text, page_number=2)])
    assert len(chunks) >= 2
    assert all(chunk.page_number == 2 for chunk in chunks)


async def test_unconfigured_ai_and_vector_services_raise_configuration_error():
    settings = get_settings()

    gemini_svc = GeminiService(settings)
    with pytest.raises(ConfigurationError):
        await gemini_svc.generate_response(instructions="hi", messages=[{"role": "user", "content": "hi"}])

    embedding_svc = EmbeddingService(settings)
    with pytest.raises(ConfigurationError):
        await embedding_svc.embed_query("test")

    vector_svc = SupabaseVectorService(settings)
    with pytest.raises(ConfigurationError):
        await vector_svc.query_similar([0.1] * 1536, owner_id="alice")


def test_rag_service_builds_isolated_instructions_and_history():
    settings = get_settings()
    gemini_svc = GeminiService(settings)
    retrieval_svc = RetrievalService(settings, EmbeddingService(settings), SupabaseVectorService(settings))
    rag_svc = RAGService(settings, gemini_svc, retrieval_svc)

    base = rag_svc.build_instructions("")
    assert "AIVORA" in base
    assert "KNOWLEDGE BASE EXCERPTS" not in base

    grounded = rag_svc.build_instructions("[Source 1: notes.md] Important fact.")
    assert "KNOWLEDGE BASE EXCERPTS" in grounded
    assert "[Source 1]" in grounded
