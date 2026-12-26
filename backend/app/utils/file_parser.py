"""Backwards-compatible re-exports pointing to dedicated TextExtractionService."""

from pathlib import Path

from app.services.text_extraction_service import (
    ALLOWED_EXTENSIONS,
    ALLOWED_MIME_TYPES,
    ParsedDocument,
    ParsedSection,
    TextExtractionService,
)

_extractor = TextExtractionService()


def validate_file_extension(filename: str) -> str:
    return _extractor.validate_extension(filename)


def parse_document(file_path: Path, file_type: str) -> ParsedDocument:
    return _extractor.extract(file_path, file_type)


__all__ = [
    "ALLOWED_EXTENSIONS",
    "ALLOWED_MIME_TYPES",
    "ParsedDocument",
    "ParsedSection",
    "parse_document",
    "validate_file_extension",
]
