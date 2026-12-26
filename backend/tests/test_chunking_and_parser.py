"""Unit tests for file validation, parsing, and chunking."""

from pathlib import Path

import pytest

from app.core.exceptions import BadRequestError
from app.utils.chunking import chunk_sections
from app.utils.file_parser import ParsedSection, parse_document, validate_file_extension


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("notes.pdf", "pdf"),
        ("report.DOCX", "docx"),
        ("summary.txt", "txt"),
        ("readme.md", "md"),
    ],
)
def test_validate_supported_extensions(filename: str, expected: str):
    assert validate_file_extension(filename) == expected


def test_reject_unsupported_extension():
    with pytest.raises(BadRequestError):
        validate_file_extension("script.exe")


def test_parse_markdown_file(tmp_path: Path):
    sample = tmp_path / "guide.md"
    sample.write_text("# Aivora\n\nIntelligence That Understands You.", encoding="utf-8")
    parsed = parse_document(sample, "md")
    assert len(parsed.sections) == 1
    assert "Intelligence That Understands You." in parsed.sections[0].text


def test_chunk_sections_splits_long_text_with_metadata():
    long_text = " ".join(f"Sentence number {i} explains AIVORA RAG retrieval clearly." for i in range(120))
    sections = [ParsedSection(text=long_text, page_number=3)]
    chunks = chunk_sections(sections, chunk_size_tokens=150, chunk_overlap_tokens=20)
    assert len(chunks) >= 2
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
