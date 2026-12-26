"""Supabase PostgreSQL + pgvector service contract, schema validation, and filtering tests.

NOTE: Uses an in-memory stub backend strictly to test SupabaseVectorService logic offline
(record schema, pgvector formatting, dimension checks, owner filtering, verify count, delete).
Does NOT substitute for live Supabase verification once credentials are added to backend/.env.
"""

import pytest

from app.core.config import get_settings
from app.core.exceptions import ConfigurationError
from app.services.supabase_vector_service import (
    RetrievedChunk,
    SupabaseVectorService,
    build_chunk_record,
    format_pgvector,
    make_chunk_id,
)


class _StubSupabaseBackend:
    def __init__(
        self,
        *,
        pgvector_enabled: bool = True,
        table_exists: bool = True,
        dimension: int = 1536,
    ) -> None:
        self.pgvector_enabled = pgvector_enabled
        self.table_exists = table_exists
        self.dimension = dimension
        self.rows: dict[str, dict] = {}
        self.query_matches: list[RetrievedChunk] = []

    def validate_schema(self, *, table: str, expected_dimension: int) -> dict:
        return {
            "table": table,
            "pgvector_enabled": self.pgvector_enabled,
            "table_exists": self.table_exists,
            "dimension": self.dimension,
            "expected_dimension": expected_dimension,
        }

    def upsert(self, records: list[dict], *, namespace: str) -> int:
        for rec in records:
            stored = dict(rec)
            stored["namespace"] = namespace
            self.rows[rec["chunk_id"]] = stored
        return len(records)

    def count_document_chunks(self, *, document_id: str, owner_id: str, namespace: str) -> int:
        return sum(
            1
            for r in self.rows.values()
            if r["document_id"] == document_id and r["owner_id"] == owner_id and r["namespace"] == namespace
        )

    def query_similar(
        self,
        *,
        query_vector: list[float],
        owner_id: str,
        namespace: str,
        document_ids: list[str] | None,
        top_k: int,
        score_threshold: float,
    ) -> list[RetrievedChunk]:
        return self.query_matches[:top_k]

    def delete_by_document_id(self, *, document_id: str, owner_id: str, namespace: str) -> int:
        to_del = [
            cid
            for cid, r in self.rows.items()
            if r["document_id"] == document_id and r["owner_id"] == owner_id and r["namespace"] == namespace
        ]
        for cid in to_del:
            del self.rows[cid]
        return len(to_del)


def test_chunk_record_pdf_and_pageless_metadata():
    pdf_rec = build_chunk_record(
        document_id="doc-pdf",
        document_name="handbook.pdf",
        owner_id="alice",
        file_type="pdf",
        chunk_index=1,
        text="Paid leave policy.",
        embedding=[0.01] * 1536,
        expected_dimension=1536,
        uploaded_at="2026-12-26T00:00:00+00:00",
        page_number=5,
    )
    assert pdf_rec["chunk_id"] == make_chunk_id("doc-pdf", 1)
    assert pdf_rec["page_number"] == 5
    assert pdf_rec["metadata"]["page_number"] == 5

    md_rec = build_chunk_record(
        document_id="doc-md",
        document_name="notes.md",
        owner_id="alice",
        file_type="md",
        chunk_index=0,
        text="Markdown notes.",
        embedding=[0.02] * 1536,
        expected_dimension=1536,
        uploaded_at="2026-12-26T00:00:00+00:00",
        page_number=None,
    )
    assert md_rec["page_number"] is None
    assert "page_number" not in md_rec["metadata"]
    assert format_pgvector([0.1, 0.2]).startswith("[0.10000000,0.20000000]")


def test_dimension_mismatch_rejected():
    with pytest.raises(ConfigurationError) as exc:
        build_chunk_record(
            document_id="doc-bad",
            document_name="bad.txt",
            owner_id="alice",
            file_type="txt",
            chunk_index=0,
            text="Mismatch.",
            embedding=[0.1] * 768,
            expected_dimension=1536,
            uploaded_at="2026-12-26T00:00:00+00:00",
        )
    assert exc.value.code == "supabase_dimension_mismatch"


async def test_supabase_service_validate_upsert_verify_query_and_delete():
    settings = get_settings()
    backend = _StubSupabaseBackend(dimension=1536)
    service = SupabaseVectorService(settings, db_backend=backend)

    info = await service.validate_index()
    assert info["connected"] is True
    assert info["pgvector_enabled"] is True
    assert info["dimension_matches"] is True

    rec = service.build_vector(
        document_id="d1",
        document_name="report.pdf",
        owner_id="alice",
        file_type="pdf",
        chunk_index=0,
        text="Quarterly results.",
        embedding=[0.05] * 1536,
        uploaded_at="2026-12-26T00:00:00+00:00",
        page_number=2,
    )
    assert await service.upsert_vectors([rec]) == 1
    assert await service.verify_indexed("d1", owner_id="alice", expected_count=1) is True
    assert await service.verify_indexed("d1", owner_id="bob", expected_count=1) is False

    backend.query_matches = [
        RetrievedChunk(
            "d1::chunk::0",
            "d1::chunk::0",
            "d1",
            "report.pdf",
            "alice",
            "pdf",
            0,
            2,
            0.9,
            "Quarterly results.",
        ),
        RetrievedChunk(
            "d2::chunk::0", "d2::chunk::0", "d2", "secret.pdf", "bob", "pdf", 0, 1, 0.99, "Foreign owner."
        ),
    ]
    hits = await service.query_similar([0.05] * 1536, owner_id="alice")
    assert len(hits) == 1
    assert hits[0].document_name == "report.pdf"
    assert hits[0].page_number == 2

    assert await service.delete_by_document_id("d1", owner_id="bob") == 0
    assert await service.delete_by_document_id("d1", owner_id="alice") == 1
    assert len(backend.rows) == 0


async def test_supabase_service_rejects_missing_extension_table_and_wrong_dim():
    settings = get_settings()

    with pytest.raises(ConfigurationError) as exc_ext:
        await SupabaseVectorService(
            settings, db_backend=_StubSupabaseBackend(pgvector_enabled=False)
        ).validate_index()
    assert exc_ext.value.code == "pgvector_missing"

    with pytest.raises(ConfigurationError) as exc_tbl:
        await SupabaseVectorService(
            settings, db_backend=_StubSupabaseBackend(table_exists=False)
        ).validate_index()
    assert exc_tbl.value.code == "supabase_table_missing"

    with pytest.raises(ConfigurationError) as exc_dim:
        await SupabaseVectorService(settings, db_backend=_StubSupabaseBackend(dimension=768)).validate_index()
    assert exc_dim.value.code == "supabase_dimension_mismatch"
