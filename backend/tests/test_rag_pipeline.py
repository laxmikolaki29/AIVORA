"""Comprehensive 6-scenario RAG evaluation suite.

Scenarios verified:
1. Questions answered by a single document (with exact page number).
2. Questions requiring multiple chunks from the same document.
3. Follow-up questions resolving prior RAG conversation context before retrieval.
4. Questions involving multiple documents (Employee_Handbook.pdf + Company_Policy.pdf).
5. Questions with insufficient evidence (below score threshold / no fabricated citations).
6. General conversations unrelated to documents (retrieval skipped completely).

NOTE: Runs offline with an in-memory stub embedding/Supabase client because backend/.env
credentials are not configured yet. Live Gemini + Supabase end-to-end retrieval accuracy
remains pending real API keys.
"""

from app.core.config import get_settings
from app.core.database import get_session_factory, init_db
from app.models.conversation import Message
from app.models.document import Document, DocumentStatus
from app.services.rag_service import RAGService, format_source_line
from app.services.retrieval_service import RetrievalService
from app.services.supabase_vector_service import RetrievedChunk


class _TrackingEmbeddings:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def embed_query(self, query: str) -> list[float]:
        self.queries.append(query)
        return [0.05] * 1536


class _ScenarioVectorStore:
    def __init__(self, responses: list[RetrievedChunk]) -> None:
        self._responses = responses
        self.calls: int = 0
        self.last_owner_id: str | None = None

    async def query_similar(
        self,
        _query_vector: list[float],
        *,
        owner_id: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        document_ids: list[str] | None = None,
        namespace: str | None = None,
    ) -> list[RetrievedChunk]:
        self.calls += 1
        self.last_owner_id = owner_id
        items = [c for c in self._responses if c.owner_id == owner_id]
        if document_ids:
            items = [c for c in items if c.document_id in document_ids]
        return items[: (top_k or 10)]


class _UnusedGemini:
    chat_model_name = "stub"


def _configure_rag_env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-stub")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "offline-stub")
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://postgres:pass@localhost:5432/postgres")
    monkeypatch.setenv("RAG_SCORE_THRESHOLD", "0.35")
    monkeypatch.setenv("RAG_TOP_K", "5")
    get_settings.cache_clear()
    return get_settings()


async def _seed_indexed_doc(owner_id: str = "alice") -> None:
    await init_db()
    async with get_session_factory()() as db:
        db.add(
            Document(
                owner_id=owner_id,
                filename="Employee_Handbook.pdf",
                stored_filename=f"{owner_id}-handbook.pdf",
                file_type="pdf",
                file_size_bytes=1024,
                content_hash=f"hash-{owner_id}",
                status=DocumentStatus.INDEXED.value,
                chunk_count=3,
                page_count=15,
            )
        )
        await db.commit()


async def test_scenario_1_single_document_with_page_citation(monkeypatch):
    settings = _configure_rag_env(monkeypatch)
    await _seed_indexed_doc("alice")

    chunk = RetrievedChunk(
        vector_id="d1::chunk::0",
        chunk_id="d1::chunk::0",
        document_id="d1",
        document_name="Employee_Handbook.pdf",
        owner_id="alice",
        file_type="pdf",
        chunk_index=0,
        page_number=5,
        score=0.92,
        text="Full-time employees receive 20 days of paid annual leave per year.",
    )
    emb = _TrackingEmbeddings()
    pc = _ScenarioVectorStore([chunk])
    retrieval = RetrievalService(settings, emb, pc)  # type: ignore[arg-type]
    rag = RAGService(settings, _UnusedGemini(), retrieval)  # type: ignore[arg-type]

    async with get_session_factory()() as db:
        result = await rag.retrieve_detailed(
            db,
            "How many paid leave days do employees get according to the handbook?",
            owner_id="alice",
            use_rag=True,
        )

    assert result.sufficient_evidence is True
    assert len(result.citations) == 1
    assert format_source_line(result.citations[0]) == "- Employee_Handbook.pdf — Page 5."
    answer = "Employees receive 20 paid leave days annually [Source 1]."
    used = rag.filter_used_citations(answer, result.citations)
    assert len(used) == 1
    assert used[0].filename == "Employee_Handbook.pdf"
    assert used[0].page_number == 5


async def test_scenario_2_multiple_chunks_deduped_and_pruned(monkeypatch):
    settings = _configure_rag_env(monkeypatch)
    await _seed_indexed_doc("alice")

    chunks = [
        RetrievedChunk(
            "d1::chunk::1",
            "d1::chunk::1",
            "d1",
            "Employee_Handbook.pdf",
            "alice",
            "pdf",
            1,
            5,
            0.90,
            "Leave accrues monthly.",
        ),
        RetrievedChunk(
            "d1::chunk::1",
            "d1::chunk::1",
            "d1",
            "Employee_Handbook.pdf",
            "alice",
            "pdf",
            1,
            5,
            0.85,
            "Duplicate lower score.",
        ),
        RetrievedChunk(
            "d1::chunk::2",
            "d1::chunk::2",
            "d1",
            "Employee_Handbook.pdf",
            "alice",
            "pdf",
            2,
            6,
            0.82,
            "Unused days roll over up to 5 days.",
        ),
        RetrievedChunk(
            "d1::chunk::9",
            "d1::chunk::9",
            "d1",
            "Employee_Handbook.pdf",
            "alice",
            "pdf",
            9,
            14,
            0.42,
            "Weak unrelated noise chunk.",
        ),
    ]
    retrieval = RetrievalService(settings, _TrackingEmbeddings(), _ScenarioVectorStore(chunks))  # type: ignore[arg-type]

    async with get_session_factory()() as db:
        result = await retrieval.retrieve_detailed(
            db, "Explain annual leave accrual and carryover rules in the handbook", owner_id="alice"
        )

    # Deduplicated chunk 1, retained strong chunk 2, pruned weak noise chunk 9 (0.42 < 0.90 - 0.25)
    assert result.retrieved_count == 4
    assert result.filtered_count == 2
    assert [c.chunk_index for c in result.citations] == [1, 2]


async def test_scenario_3_followup_resolves_prior_rag_context(monkeypatch):
    settings = _configure_rag_env(monkeypatch)
    await _seed_indexed_doc("alice")

    chunk = RetrievedChunk(
        "d1::chunk::2",
        "d1::chunk::2",
        "d1",
        "Employee_Handbook.pdf",
        "alice",
        "pdf",
        2,
        6,
        0.88,
        "Up to 5 unused leave days may carry over to the next calendar year.",
    )
    emb = _TrackingEmbeddings()
    pc = _ScenarioVectorStore([chunk])
    retrieval = RetrievalService(settings, emb, pc)  # type: ignore[arg-type]

    history = [
        Message(
            conversation_id="c1", role="user", content="What is the annual leave policy in the handbook?"
        ),
        Message(
            conversation_id="c1", role="assistant", content="Employees get 20 days [Source 1].", rag_used=True
        ),
        Message(conversation_id="c1", role="user", content="Does it allow carryover?"),
    ]

    async with get_session_factory()() as db:
        result = await retrieval.retrieve_detailed(
            db, "Does it allow carryover?", owner_id="alice", history=history
        )

    assert result.resolved_followup is True
    assert "annual leave policy" in emb.queries[0].lower()
    assert "carryover" in emb.queries[0].lower()
    assert result.sufficient_evidence is True
    assert result.citations[0].page_number == 6


async def test_scenario_4_multiple_documents_and_citation_integrity(monkeypatch):
    settings = _configure_rag_env(monkeypatch)
    await _seed_indexed_doc("alice")

    chunks = [
        RetrievedChunk(
            "d1::chunk::0",
            "d1::chunk::0",
            "d1",
            "Employee_Handbook.pdf",
            "alice",
            "pdf",
            0,
            5,
            0.91,
            "Remote work requires manager approval.",
        ),
        RetrievedChunk(
            "d2::chunk::4",
            "d2::chunk::4",
            "d2",
            "Company_Policy.pdf",
            "alice",
            "pdf",
            4,
            12,
            0.87,
            "VPN is mandatory for remote connections.",
        ),
        RetrievedChunk(
            "d3::chunk::0",
            "d3::chunk::0",
            "d3",
            "Unused_Notes.md",
            "alice",
            "md",
            0,
            None,
            0.78,
            "Not actually cited in the answer.",
        ),
        RetrievedChunk(
            "d4::chunk::0",
            "d4::chunk::0",
            "d4",
            "Bob_Private.pdf",
            "bob",
            "pdf",
            0,
            1,
            0.99,
            "Foreign owner data must never leak.",
        ),
    ]
    retrieval = RetrievalService(settings, _TrackingEmbeddings(), _ScenarioVectorStore(chunks))  # type: ignore[arg-type]
    rag = RAGService(settings, _UnusedGemini(), retrieval)  # type: ignore[arg-type]

    async with get_session_factory()() as db:
        result = await rag.retrieve_detailed(
            db,
            "What do our handbook and company policy require for remote work?",
            owner_id="alice",
            use_rag=True,
        )

    # Foreign owner chunk excluded
    assert all(c.filename != "Bob_Private.pdf" for c in result.citations)
    assert len(result.citations) == 3

    # Model cites only Source 1 & Source 2 (plus attempts a fabricated [Source 99])
    answer = (
        "Manager approval is required [Source 1], and VPN use is mandatory [Source 2]. "
        "[Source 99] should be ignored."
    )
    used = rag.filter_used_citations(answer, result.citations)
    formatted = [format_source_line(c) for c in used]
    assert formatted == [
        "- Employee_Handbook.pdf — Page 5.",
        "- Company_Policy.pdf — Page 12.",
    ]


async def test_scenario_5_insufficient_evidence_avoids_fabrication(monkeypatch):
    settings = _configure_rag_env(monkeypatch)
    await _seed_indexed_doc("alice")

    # All retrieved scores below minimum drop window? Simulate empty match set
    retrieval = RetrievalService(settings, _TrackingEmbeddings(), _ScenarioVectorStore([]))  # type: ignore[arg-type]
    rag = RAGService(settings, _UnusedGemini(), retrieval)  # type: ignore[arg-type]

    async with get_session_factory()() as db:
        result = await rag.retrieve_detailed(
            db,
            "According to my policy documents, what is the company stock option vesting cliff?",
            owner_id="alice",
            use_rag=True,
        )

    assert result.sufficient_evidence is False
    assert result.citations == []
    instructions = rag.build_instructions(
        result.context_text,
        retrieval_attempted=True,
        sufficient_evidence=result.sufficient_evidence,
    )
    assert "insufficient relevant evidence" in instructions.lower()
    assert "never invent" in instructions.lower()


async def test_scenario_6_general_chat_skips_retrieval_entirely(monkeypatch):
    settings = _configure_rag_env(monkeypatch)
    await _seed_indexed_doc("alice")

    emb = _TrackingEmbeddings()
    pc = _ScenarioVectorStore([])
    retrieval = RetrievalService(settings, emb, pc)  # type: ignore[arg-type]

    async with get_session_factory()() as db:
        greeting = await retrieval.retrieve_detailed(db, "Hello!", owner_id="alice")
        thanks = await retrieval.retrieve_detailed(db, "Thanks a lot!", owner_id="alice")
        short_general = await retrieval.retrieve_detailed(db, "Explain FastAPI", owner_id="alice")

    assert greeting.citations == []
    assert thanks.citations == []
    assert short_general.citations == []
    assert emb.queries == []
    assert pc.calls == 0
