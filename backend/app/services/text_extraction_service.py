"""Dedicated text extraction, validation, and content cleaning service (PDF, DOCX, TXT, MD)."""

import re
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

from app.core.exceptions import BadRequestError

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "md",
}

ALLOWED_MIME_TYPES: set[str] = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
    "text/markdown",
    "text/x-markdown",
    "application/octet-stream",
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYPHEN_WRAP_RE = re.compile(r"([A-Za-z])-\n([a-z])")
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


@dataclass(slots=True)
class ParsedSection:
    text: str
    page_number: int | None = None


@dataclass(slots=True)
class ParsedDocument:
    sections: list[ParsedSection]
    page_count: int | None = None


class TextExtractionService:
    """Validates uploaded files, extracts readable text, preserves pages, and cleans content."""

    def validate_extension(self, filename: str) -> str:
        suffix = Path(filename).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            supported = ", ".join(sorted(ALLOWED_EXTENSIONS.keys()))
            raise BadRequestError(
                f"Unsupported file format '{suffix or 'unknown'}'. Supported formats: {supported}.",
                code="unsupported_file_type",
            )
        return ALLOWED_EXTENSIONS[suffix]

    def validate_content_signature(self, content: bytes, file_type: str) -> None:
        """Verify basic magic bytes / encoding validity to reject empty or spoofed uploads."""
        if not content:
            raise BadRequestError("Uploaded file is empty.", code="empty_file")

        if file_type == "pdf" and not content.startswith(b"%PDF-"):
            raise BadRequestError("Invalid or corrupted PDF file signature.", code="invalid_file_content")

        if file_type == "docx" and not content.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            raise BadRequestError("Invalid or corrupted DOCX file signature.", code="invalid_file_content")

        if file_type in {"txt", "md"} and b"\x00" in content[:4096]:
            raise BadRequestError(
                "Binary content is not allowed in TXT/MD files.",
                code="invalid_file_content",
            )

    def clean_text(self, raw_text: str) -> str:
        """Normalize line endings, strip control chars, repair wrapped hyphens, and collapse whitespace."""
        if not raw_text:
            return ""
        text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        text = _CONTROL_CHARS_RE.sub("", text)
        text = _HYPHEN_WRAP_RE.sub(r"\1\2", text)
        lines = [_HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
        cleaned = "\n".join(lines)
        cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned).strip()
        return cleaned

    def extract(self, file_path: Path, file_type: str) -> ParsedDocument:
        """Extract and clean text sections from a validated document file."""
        if file_type == "pdf":
            return self._extract_pdf(file_path)
        if file_type == "docx":
            return self._extract_docx(file_path)
        if file_type in {"txt", "md"}:
            return self._extract_text(file_path)
        raise BadRequestError(f"Unsupported file type: {file_type}", code="unsupported_file_type")

    def _extract_pdf(self, file_path: Path) -> ParsedDocument:
        try:
            reader = PdfReader(str(file_path))
            if getattr(reader, "is_encrypted", False):
                raise BadRequestError(
                    "Encrypted PDF files are not supported. Upload an unlocked PDF.",
                    code="corrupted_document",
                )
            page_count = len(reader.pages)
        except BadRequestError:
            raise
        except Exception as exc:
            raise BadRequestError(
                f"Failed to read corrupted PDF file: {exc}",
                code="file_parse_error",
            ) from exc

        sections: list[ParsedSection] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                raw = page.extract_text() or ""
            except Exception as exc:
                raise BadRequestError(
                    f"Failed to extract text from PDF page {index}: {exc}",
                    code="extraction_failed",
                ) from exc
            cleaned = self.clean_text(raw)
            if cleaned:
                sections.append(ParsedSection(text=cleaned, page_number=index))
        return ParsedDocument(sections=sections, page_count=page_count)

    def _extract_docx(self, file_path: Path) -> ParsedDocument:
        try:
            doc = DocxDocument(str(file_path))
        except Exception as exc:
            raise BadRequestError(
                f"Failed to read corrupted DOCX file: {exc}",
                code="file_parse_error",
            ) from exc

        blocks: list[str] = []
        for paragraph in doc.paragraphs:
            cleaned = self.clean_text(paragraph.text)
            if cleaned:
                blocks.append(cleaned)

        for table in doc.tables:
            for row in table.rows:
                cells = [self.clean_text(cell.text) for cell in row.cells]
                non_empty = [cell for cell in cells if cell]
                if non_empty:
                    blocks.append(" | ".join(non_empty))

        joined = self.clean_text("\n\n".join(blocks))
        sections = [ParsedSection(text=joined, page_number=None)] if joined else []
        return ParsedDocument(sections=sections, page_count=None)

    def _extract_text(self, file_path: Path) -> ParsedDocument:
        try:
            raw = file_path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            raise BadRequestError(
                f"Failed to read text file: {exc}",
                code="file_parse_error",
            ) from exc

        cleaned = self.clean_text(raw)
        sections = [ParsedSection(text=cleaned, page_number=None)] if cleaned else []
        return ParsedDocument(sections=sections, page_count=None)
