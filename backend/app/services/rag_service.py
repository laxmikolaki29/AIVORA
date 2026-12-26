"""Dedicated RAG response generation service combining retrieval and Google Gemini API."""

import re
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.conversation import Message
from app.schemas.conversation import Citation
from app.services.gemini_service import GeminiService
from app.services.retrieval_service import RetrievalResult, RetrievalService

BASE_INSTRUCTIONS = (
    "You are AIVORA — Intelligence That Understands You — a clear, accurate, "
    "thoughtful personal AI assistant. "
    "Use clean Markdown formatting when helpful. Be concise yet thorough."
)

_SOURCE_TAG_RE = re.compile(r"\[Source\s+(\d+)\]", re.IGNORECASE)


def format_source_line(citation: Citation) -> str:
    """Format a citation cleanly matching AIVORA's source reference convention."""
    if citation.page_number is not None:
        return f"- {citation.filename} — Page {citation.page_number}."
    return f"- {citation.filename}"


class RAGService:
    """Assembles strictly grounded instructions, resolves citations, and calls Google Gemini."""

    def __init__(
        self,
        settings: Settings,
        gemini_service: GeminiService,
        retrieval_service: RetrievalService,
    ) -> None:
        self._settings = settings
        self._gemini = gemini_service
        self._retrieval = retrieval_service

    async def retrieve_detailed(
        self,
        db: AsyncSession,
        query: str,
        *,
        owner_id: str,
        use_rag: bool,
        document_ids: list[str] | None = None,
        history: list[Message] | None = None,
    ) -> RetrievalResult:
        if not use_rag:
            return RetrievalResult(query_used=query.strip())
        return await self._retrieval.retrieve_detailed(
            db,
            query,
            owner_id=owner_id,
            document_ids=document_ids,
            history=history,
        )

    async def retrieve_context(
        self,
        db: AsyncSession,
        query: str,
        *,
        owner_id: str,
        use_rag: bool,
        document_ids: list[str] | None = None,
        history: list[Message] | None = None,
    ) -> tuple[list[Citation], str]:
        result = await self.retrieve_detailed(
            db,
            query,
            owner_id=owner_id,
            use_rag=use_rag,
            document_ids=document_ids,
            history=history,
        )
        return result.citations, result.context_text

    def build_instructions(
        self,
        context_text: str,
        *,
        retrieval_attempted: bool = False,
        sufficient_evidence: bool = True,
    ) -> str:
        if not context_text:
            if retrieval_attempted and not sufficient_evidence:
                return (
                    f"{BASE_INSTRUCTIONS}\n\n"
                    "A search of the user's uploaded documents found insufficient relevant evidence "
                    "to answer this question directly. Clearly tell the user that their uploaded "
                    "documents do not contain enough information on this topic. Never invent "
                    "document facts or citations. If you provide helpful general background "
                    "knowledge, label it clearly as general knowledge."
                )
            return BASE_INSTRUCTIONS

        return (
            f"{BASE_INSTRUCTIONS}\n\n"
            "GROUNDING RULES:\n"
            "1. Prioritize facts from the retrieved KNOWLEDGE BASE EXCERPTS below.\n"
            "2. Cite every document-grounded claim inline using exact labels like [Source 1].\n"
            "3. Never make unsupported claims and NEVER fabricate citations or page numbers.\n"
            "4. If the excerpts only partially answer the question or lack key details, "
            "state explicitly what is missing from the uploaded documents.\n"
            "5. If you add outside context beyond the excerpts, clearly label it as "
            "'General knowledge:' so document facts and general knowledge stay distinct.\n"
            "6. End grounded answers with a 'Sources:' bullet list containing ONLY the sources "
            "you actually cited. Copy the exact source name from the excerpt label. ONLY include "
            "'— Page X' if the excerpt label literally includes a page number; otherwise write "
            "just '- filename' (NEVER write 'Page 0' or 'Page None'). Example:\n"
            "Sources:\n"
            "- Employee_Handbook.pdf — Page 5.\n"
            "- notes.md\n\n"
            f"KNOWLEDGE BASE EXCERPTS:\n{context_text}"
        )

    def filter_used_citations(
        self,
        answer_text: str,
        retrieved_citations: list[Citation],
    ) -> list[Citation]:
        """Return ONLY retrieved citations actually referenced in the generated answer.

        Prevents returning unused chunks or fabricating out-of-range source IDs.
        """
        if not retrieved_citations or not answer_text:
            return []

        used_indices: list[int] = []
        for match in _SOURCE_TAG_RE.finditer(answer_text):
            idx = int(match.group(1))
            if 1 <= idx <= len(retrieved_citations) and idx not in used_indices:
                used_indices.append(idx)

        if used_indices:
            return [retrieved_citations[idx - 1] for idx in used_indices]

        # Fallback: match exact filenames explicitly cited in a Sources list or answer body
        lowered = answer_text.lower()
        matched: list[Citation] = []
        seen_keys: set[tuple[str, int | None]] = set()
        for cite in retrieved_citations:
            if cite.filename.lower() in lowered:
                key = (cite.document_id, cite.page_number)
                if key not in seen_keys:
                    seen_keys.add(key)
                    matched.append(cite)
        return matched

    def build_input_messages(self, history: list[Message]) -> list[dict[str, str]]:
        """Format only the supplied conversation's messages (never cross-conversation)."""
        max_items = self._settings.max_history_messages
        trimmed = history[-max_items:]
        return [
            {"role": msg.role, "content": msg.content}
            for msg in trimmed
            if msg.role in {"user", "assistant"}
        ]

    async def generate_answer(
        self,
        *,
        instructions: str,
        history: list[Message],
    ) -> str:
        return await self._gemini.generate_response(
            instructions=instructions,
            messages=self.build_input_messages(history),
        )

    async def stream_answer(
        self,
        *,
        instructions: str,
        history: list[Message],
    ) -> AsyncIterator[str]:
        async for delta in self._gemini.stream_response(
            instructions=instructions,
            messages=self.build_input_messages(history),
        ):
            yield delta
