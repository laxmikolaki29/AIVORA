"""Dedicated semantic retrieval service with follow-up resolution, relevance scoring, and ownership checks.

Features:
- Skips unnecessary embedding/Supabase calls for ordinary greetings/general chat.
- Resolves context-dependent follow-up questions using prior document-grounded turns.
- Enforces owner_id (and optional document_ids) filtering in Supabase pgvector.
- Deduplicates chunks, evaluates relevance score drop-off, and reports evidence sufficiency.
- Degrades gracefully to general chat if Supabase is unavailable during optional auto-RAG.
"""

import logging
import re
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AivoraError
from app.models.conversation import Message
from app.models.document import Document, DocumentStatus
from app.schemas.conversation import Citation
from app.services.embedding_service import EmbeddingService
from app.services.supabase_vector_service import RetrievedChunk, SupabaseVectorService

logger = logging.getLogger(__name__)

_TRIVIAL_CHAT_PATTERN = re.compile(
    r"^(hi|hello|hey|good\s+(morning|afternoon|evening|night)|"
    r"how\s+are\s+you(\s+doing)?|what'?s\s+up|who\s+are\s+you|"
    r"thanks?(\s+you|\s+a\s+lot|\s+so\s+much)?|thank\s+you|"
    r"ok(ay)?|sure|got\s+it|sounds\s+good|great|cool|nice|awesome|"
    r"yes|no|bye|goodbye|see\s+you)[\s!.?]*$",
    re.IGNORECASE,
)

_DOC_INTENT_PATTERN = re.compile(
    r"\b(document|documents|doc|docs|pdf|docx|file|files|uploaded|upload|"
    r"knowledge\s+base|notes?|report|paper|manual|handbook|policy|policies|"
    r"resume|cv|contract|guide|according\s+to|in\s+my|from\s+my|"
    r"summarize|cite|source|sources|page)\b",
    re.IGNORECASE,
)

_FOLLOWUP_PATTERN = re.compile(
    r"\b(it|its|that|this|they|them|their|those|these|more|else|also|"
    r"same|above|previous|earlier|again|expand|elaborate|details?|"
    r"what\s+about|how\s+about|and\s+what|why|when\s+is\s+it|who\s+approves\s+it|"
    r"does\s+it|can\s+it|is\s+it|page\s+\d+)\b",
    re.IGNORECASE,
)

_RELEVANCE_DROP_WINDOW = 0.25


@dataclass(slots=True)
class RetrievalResult:
    query_used: str
    resolved_followup: bool = False
    citations: list[Citation] = field(default_factory=list)
    context_text: str = ""
    retrieved_count: int = 0
    filtered_count: int = 0
    top_score: float = 0.0
    sufficient_evidence: bool = False


class RetrievalService:
    """Embeds queries and retrieves relevance-filtered, owner-scoped chunks from Supabase pgvector."""

    def __init__(
        self,
        settings: Settings,
        embeddings: EmbeddingService,
        vector_store: SupabaseVectorService,
    ) -> None:
        self._settings = settings
        self._embeddings = embeddings
        self._vector_store = vector_store

    def _previous_rag_user_question(self, history: list[Message] | None) -> str | None:
        """Find the most recent user question that preceded a document-grounded assistant turn."""
        if not history:
            return None
        # History ends with the current user message; inspect earlier turns backwards.
        for idx in range(len(history) - 1, -1, -1):
            msg = history[idx]
            if msg.role == "assistant" and msg.rag_used:
                for back in range(idx - 1, -1, -1):
                    if history[back].role == "user" and history[back].content.strip():
                        return history[back].content.strip()
        return None

    def is_followup_question(self, query: str, history: list[Message] | None = None) -> bool:
        """Detect whether query likely depends on a prior document-grounded turn."""
        if not self._previous_rag_user_question(history):
            return False
        cleaned = query.strip()
        if not cleaned or _TRIVIAL_CHAT_PATTERN.match(cleaned):
            return False
        if _FOLLOWUP_PATTERN.search(cleaned):
            return True
        return len(cleaned.split()) <= 5

    def resolve_retrieval_query(
        self,
        query: str,
        history: list[Message] | None = None,
    ) -> tuple[str, bool]:
        """Resolve context-dependent follow-up queries using the last RAG user question."""
        cleaned = query.strip()
        prev_question = self._previous_rag_user_question(history)
        if prev_question and self.is_followup_question(cleaned, history):
            return f"{prev_question}\nFollow-up question: {cleaned}", True
        return cleaned, False

    def should_retrieve(
        self,
        query: str,
        *,
        document_ids: list[str] | None = None,
        history: list[Message] | None = None,
    ) -> bool:
        """Avoid unnecessary embeddings/Supabase calls for ordinary conversational prompts."""
        if document_ids:
            return True
        cleaned = query.strip()
        if not cleaned:
            return False
        if _TRIVIAL_CHAT_PATTERN.match(cleaned):
            return False
        if _DOC_INTENT_PATTERN.search(cleaned):
            return True
        if self.is_followup_question(cleaned, history):
            return True
        return len(cleaned.split()) >= 4

    def evaluate_relevance(self, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Deduplicate, rank by score, and prune weak trailing matches relative to top score."""
        if not chunks:
            return []

        deduped: dict[tuple[str, int], RetrievedChunk] = {}
        for chunk in chunks:
            key = (chunk.document_id, chunk.chunk_index)
            existing = deduped.get(key)
            if existing is None or chunk.score > existing.score:
                deduped[key] = chunk

        ranked = sorted(deduped.values(), key=lambda item: item.score, reverse=True)
        top_score = ranked[0].score
        min_allowed = max(self._settings.rag_score_threshold, top_score - _RELEVANCE_DROP_WINDOW)
        filtered = [chunk for chunk in ranked if chunk.score >= min_allowed]
        return filtered[: self._settings.rag_top_k]

    async def _owner_has_indexed_documents(self, db: AsyncSession, owner_id: str) -> bool:
        result = await db.execute(
            select(func.count(Document.id)).where(
                Document.owner_id == owner_id,
                Document.status == DocumentStatus.INDEXED.value,
            )
        )
        return (result.scalar_one() or 0) > 0

    def _format_chunks(self, chunks: list[RetrievedChunk]) -> tuple[list[Citation], str]:
        citations: list[Citation] = []
        context_blocks: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            excerpt = chunk.text[:320] + ("..." if len(chunk.text) > 320 else "")
            citations.append(
                Citation(
                    document_id=chunk.document_id,
                    filename=chunk.document_name,
                    file_type=chunk.file_type,
                    chunk_index=chunk.chunk_index,
                    page_number=chunk.page_number,
                    score=chunk.score,
                    excerpt=excerpt,
                )
            )
            page_label = f" — Page {chunk.page_number}" if chunk.page_number is not None else ""
            context_blocks.append(
                f"[Source {idx}: {chunk.document_name}{page_label} "
                f"(chunk {chunk.chunk_index}, relevance {chunk.score:.2f})]\n"
                f"{chunk.text}"
            )
        return citations, "\n\n---\n\n".join(context_blocks)

    async def retrieve_detailed(
        self,
        db: AsyncSession,
        query: str,
        *,
        owner_id: str,
        document_ids: list[str] | None = None,
        history: list[Message] | None = None,
    ) -> RetrievalResult:
        """Execute full retrieval flow with follow-up resolution and relevance evaluation."""
        if not self.should_retrieve(query, document_ids=document_ids, history=history):
            return RetrievalResult(query_used=query.strip())
        if not (self._settings.gemini_embeddings_configured and self._settings.supabase_configured):
            return RetrievalResult(query_used=query.strip())
        if not await self._owner_has_indexed_documents(db, owner_id):
            return RetrievalResult(query_used=query.strip())

        effective_query, resolved_followup = self.resolve_retrieval_query(query, history)

        try:
            query_vector = await self._embeddings.embed_query(effective_query)
            if not query_vector:
                return RetrievalResult(query_used=effective_query, resolved_followup=resolved_followup)

            raw_chunks = await self._vector_store.query_similar(
                query_vector,
                owner_id=owner_id,
                top_k=max(self._settings.rag_top_k * 2, 10),
                document_ids=document_ids,
            )
        except AivoraError as exc:
            if document_ids:
                raise
            logger.warning(
                "Optional RAG retrieval unavailable (%s); continuing with general chat.",
                exc.code,
            )
            return RetrievalResult(query_used=effective_query, resolved_followup=resolved_followup)

        relevant_chunks = self.evaluate_relevance(raw_chunks)
        if not relevant_chunks:
            return RetrievalResult(
                query_used=effective_query,
                resolved_followup=resolved_followup,
                retrieved_count=len(raw_chunks),
                filtered_count=0,
                top_score=max((c.score for c in raw_chunks), default=0.0),
                sufficient_evidence=False,
            )

        citations, context_text = self._format_chunks(relevant_chunks)
        return RetrievalResult(
            query_used=effective_query,
            resolved_followup=resolved_followup,
            citations=citations,
            context_text=context_text,
            retrieved_count=len(raw_chunks),
            filtered_count=len(relevant_chunks),
            top_score=relevant_chunks[0].score,
            sufficient_evidence=True,
        )

    async def retrieve(
        self,
        db: AsyncSession,
        query: str,
        *,
        owner_id: str,
        document_ids: list[str] | None = None,
        history: list[Message] | None = None,
    ) -> tuple[list[Citation], str]:
        """Backward-compatible wrapper returning (citations, context_text)."""
        result = await self.retrieve_detailed(
            db,
            query,
            owner_id=owner_id,
            document_ids=document_ids,
            history=history,
        )
        return result.citations, result.context_text
