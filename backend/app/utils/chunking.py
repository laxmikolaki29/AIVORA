"""Backwards-compatible re-export pointing to dedicated ChunkingService."""

from app.services.chunking_service import ChunkingService, TextChunk
from app.services.text_extraction_service import ParsedSection


def chunk_sections(
    sections: list[ParsedSection],
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> list[TextChunk]:
    service = ChunkingService(
        chunk_size_tokens=chunk_size_tokens,
        chunk_overlap_tokens=chunk_overlap_tokens,
    )
    return service.chunk(sections)


__all__ = ["TextChunk", "chunk_sections"]
