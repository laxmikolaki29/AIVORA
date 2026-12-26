"""Dedicated token-aware recursive chunking service with overlap and maximum character cap."""

from collections.abc import Callable
from dataclasses import dataclass

from app.services.text_extraction_service import ParsedSection

try:
    import tiktoken
except Exception:  # pragma: no cover - optional runtime safety
    tiktoken = None


@dataclass(slots=True)
class TextChunk:
    chunk_index: int
    text: str
    page_number: int | None
    token_count: int


class ChunkingService:
    """Splits parsed sections into chunks respecting token size, overlap, and max character length."""

    def __init__(
        self,
        chunk_size_tokens: int = 500,
        chunk_overlap_tokens: int = 80,
        max_chunk_length_chars: int = 2400,
    ) -> None:
        self._chunk_size = chunk_size_tokens
        self._chunk_overlap = chunk_overlap_tokens
        self._max_chars = max_chunk_length_chars
        self._count_tokens = self._build_token_counter()

    def _build_token_counter(self) -> Callable[[str], int]:
        if tiktoken is not None:
            try:
                encoding = tiktoken.get_encoding("cl100k_base")
                return lambda text: len(encoding.encode(text))
            except Exception:
                pass
        return lambda text: max(1, (len(text) + 3) // 4) if text else 0

    def _enforce_max_length(self, text: str, max_chars: int) -> list[str]:
        """Guarantee no emitted chunk ever exceeds max_chars, splitting on boundaries when possible."""
        cleaned = text.strip()
        if len(cleaned) <= max_chars:
            return [cleaned] if cleaned else []

        results: list[str] = []
        remaining = cleaned
        while len(remaining) > max_chars:
            window = remaining[:max_chars]
            # Prefer natural split points within the back half of the window
            cut = max(
                window.rfind("\n\n"),
                window.rfind("\n"),
                window.rfind(". "),
                window.rfind(" "),
            )
            if cut < max_chars // 2:
                cut = max_chars
            part = remaining[:cut].strip()
            if part:
                results.append(part)
            remaining = remaining[cut:].strip()

        if remaining:
            results.append(remaining)
        return results

    def _split_recursive(
        self,
        text: str,
        chunk_size: int,
        max_chars: int,
        separators: tuple[str, ...] = ("\n\n", "\n", ". ", " ", ""),
    ) -> list[str]:
        cleaned = text.strip()
        if not cleaned:
            return []
        if self._count_tokens(cleaned) <= chunk_size and len(cleaned) <= max_chars:
            return [cleaned]

        sep = separators[0]
        next_seps = separators[1:]

        if sep == "":
            return self._enforce_max_length(cleaned, min(max_chars, max(50, chunk_size * 4)))

        parts = cleaned.split(sep)
        pieces: list[str] = []
        current = ""

        for part in parts:
            stripped_part = part.strip()
            if not stripped_part:
                continue
            candidate = f"{current}{sep}{stripped_part}".strip() if current else stripped_part
            if self._count_tokens(candidate) <= chunk_size and len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    pieces.append(current)
                    current = ""
                if (
                    (self._count_tokens(stripped_part) > chunk_size or len(stripped_part) > max_chars)
                    and next_seps
                ):
                    pieces.extend(
                        self._split_recursive(stripped_part, chunk_size, max_chars, next_seps)
                    )
                else:
                    current = stripped_part

        if current:
            pieces.append(current)
        return pieces

    def _apply_overlap(self, pieces: list[str], overlap_tokens: int, max_chars: int) -> list[str]:
        if overlap_tokens <= 0 or len(pieces) <= 1:
            return pieces

        overlapped: list[str] = [pieces[0]]
        for prev, curr in zip(pieces[:-1], pieces[1:], strict=True):
            words = prev.split()
            tail_words: list[str] = []
            total = 0
            for word in reversed(words):
                total += self._count_tokens(word)
                tail_words.append(word)
                if total >= overlap_tokens:
                    break
            prefix = " ".join(reversed(tail_words)).strip()
            merged = f"{prefix} {curr}".strip() if prefix else curr
            if len(merged) > max_chars:
                # Preserve the current chunk intact rather than dropping body text
                overlapped.append(curr)
            else:
                overlapped.append(merged)
        return overlapped

    def chunk(
        self,
        sections: list[ParsedSection],
        *,
        chunk_size_tokens: int | None = None,
        chunk_overlap_tokens: int | None = None,
        max_chunk_length_chars: int | None = None,
    ) -> list[TextChunk]:
        size = chunk_size_tokens if chunk_size_tokens is not None else self._chunk_size
        overlap = chunk_overlap_tokens if chunk_overlap_tokens is not None else self._chunk_overlap
        max_chars = max_chunk_length_chars if max_chunk_length_chars is not None else self._max_chars

        chunks: list[TextChunk] = []
        next_index = 0
        for section in sections:
            text = section.text.strip()
            if not text:
                continue
            raw_pieces = self._split_recursive(text, size, max_chars)
            overlapped_pieces = self._apply_overlap(raw_pieces, overlap, max_chars)
            for piece in overlapped_pieces:
                for bounded in self._enforce_max_length(piece, max_chars):
                    chunks.append(
                        TextChunk(
                            chunk_index=next_index,
                            text=bounded,
                            page_number=section.page_number,
                            token_count=self._count_tokens(bounded),
                        )
                    )
                    next_index += 1
        return chunks
