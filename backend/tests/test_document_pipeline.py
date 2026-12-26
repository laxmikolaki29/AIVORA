"""End-to-end document processing pipeline tests with real PDF, DOCX, TXT, and MD files.

NOTE: Uses in-memory stub embedding/Supabase backends strictly to test the full upload,
validation, dedupe, extraction, cleaning, page preservation, chunking, indexing
verification, failure rollback, and deletion pipeline without live credentials.
"""

import io

import pytest
from docx import Document as DocxDocument
from fastapi import UploadFile

from app.core.config import get_settings
from app.core.database import get_session_factory, init_db
from app.core.exceptions import BadRequestError, ConflictError, ExternalServiceError
from app.models.document import DocumentStatus
from app.services.chunking_service import ChunkingService
from app.services.document_service import DocumentService
from app.services.supabase_vector_service import SupabaseVectorService
from app.services.text_extraction_service import ParsedSection, TextExtractionService


def _make_minimal_pdf_bytes(page_texts: list[str]) -> bytes:
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")
    pages_id = add_obj(b"")
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for text in page_texts:
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("latin-1")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("latin-1")
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")
    )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{idx} 0 obj\n".encode("latin-1"))
        out.write(body)
        out.write(b"\nendobj\n")

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return out.getvalue()


def _make_docx_bytes(paragraphs: list[str]) -> bytes:
    doc = DocxDocument()
    for p in paragraphs:
        doc.add_paragraph(p)
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Metric"
    table.rows[0].cells[1].text = "Value"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class _StubEmbeddings:
    def __init__(self, *, dim: int = 1536, fail: bool = False) -> None:
        self._dim = dim
        self._fail = fail

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self._fail:
            raise ExternalServiceError("Simulated embedding outage", code="gemini_api_error")
        return [[0.01] * self._dim for _ in texts]


class _InMemorySupabaseBackend:
    def __init__(self, *, drop_count: bool = False) -> None:
        self.store: dict[str, dict] = {}
        self.drop_count = drop_count

    def validate_schema(self, *, table: str, expected_dimension: int) -> dict:
        return {
            "table": table,
            "pgvector_enabled": True,
            "table_exists": True,
            "dimension": expected_dimension,
        }

    def upsert(self, records: list[dict], *, namespace: str) -> int:
        for rec in records:
            item = dict(rec)
            item["namespace"] = namespace
            self.store[rec["chunk_id"]] = item
        return len(records)

    def count_document_chunks(self, *, document_id: str, owner_id: str, namespace: str) -> int:
        if self.drop_count:
            return 0
        return sum(
            1
            for r in self.store.values()
            if r["document_id"] == document_id
            and r["owner_id"] == owner_id
            and r["namespace"] == namespace
        )

    def delete_by_document_id(self, *, document_id: str, owner_id: str, namespace: str) -> int:
        to_remove = [
            cid
            for cid, r in self.store.items()
            if r["document_id"] == document_id
            and r["owner_id"] == owner_id
            and r["namespace"] == namespace
        ]
        for cid in to_remove:
            del self.store[cid]
        return len(to_remove)


def _configure_env(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-not-used-live")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-placeholder-not-used-live")
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://postgres:pass@localhost:5432/postgres")
    get_settings.cache_clear()


def _make_upload(filename: str, data: bytes, content_type: str) -> UploadFile:
    return UploadFile(
        filename=filename,
        file=io.BytesIO(data),
        headers={"content-type": content_type},
    )


def test_text_cleaning_and_max_chunk_length():
    extractor = TextExtractionService()
    raw = "Intro-\nduction\r\n\r\n\r\nHello   world\x07\t\tline.\n\n\n\nEnd  "
    cleaned = extractor.clean_text(raw)
    assert cleaned == "Introduction\n\nHello world line.\n\nEnd"

    chunker = ChunkingService(chunk_size_tokens=500, chunk_overlap_tokens=40, max_chunk_length_chars=240)
    huge_text = " ".join(f"AivoraToken{i}" for i in range(180))
    chunks = chunker.chunk([ParsedSection(text=huge_text, page_number=1)])
    assert len(chunks) >= 3
    assert all(len(c.text) <= 240 for c in chunks)
    assert all(c.page_number == 1 for c in chunks)


async def test_full_pipeline_pdf_docx_txt_duplicate_and_delete(monkeypatch):
    _configure_env(monkeypatch)
    await init_db()

    settings = get_settings()
    backend = _InMemorySupabaseBackend()
    service = DocumentService(
        settings=settings,
        text_extractor=TextExtractionService(),
        chunker=ChunkingService(chunk_size_tokens=150, chunk_overlap_tokens=20, max_chunk_length_chars=600),
        embeddings=_StubEmbeddings(dim=1536),  # type: ignore[arg-type]
        vector_store=SupabaseVectorService(settings, db_backend=backend),
    )

    pdf_bytes = _make_minimal_pdf_bytes(["First page of AIVORA PDF guide.", "Second page covers pgvector."])
    docx_bytes = _make_docx_bytes(["AIVORA DOCX summary paragraph.", "Second DOCX line with details."])
    txt_bytes = b"Line one of AIVORA notes.\r\n\r\nLine two covers semantic retrieval."

    async with get_session_factory()() as db:
        pdf_doc = await service.upload_and_index(
            db, _make_upload("guide.pdf", pdf_bytes, "application/pdf"), owner_id="alice"
        )
        assert pdf_doc.status == DocumentStatus.INDEXED.value
        assert pdf_doc.page_count == 2
        assert pdf_doc.chunk_count == 2
        pdf_rows = [r for r in backend.store.values() if r["document_id"] == pdf_doc.id]
        assert sorted(r["page_number"] for r in pdf_rows) == [1, 2]
        assert all(r["document_name"] == "guide.pdf" for r in pdf_rows)

        docx_doc = await service.upload_and_index(
            db,
            _make_upload(
                "summary.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            owner_id="alice",
        )
        assert docx_doc.status == DocumentStatus.INDEXED.value
        docx_rows = [r for r in backend.store.values() if r["document_id"] == docx_doc.id]
        assert all(r["page_number"] is None for r in docx_rows)
        assert any("Metric | Value" in r["content"] for r in docx_rows)

        txt_doc = await service.upload_and_index(
            db, _make_upload("notes.txt", txt_bytes, "text/plain"), owner_id="alice"
        )
        assert txt_doc.status == DocumentStatus.INDEXED.value
        txt_rows = [r for r in backend.store.values() if r["document_id"] == txt_doc.id]
        assert all(r["page_number"] is None for r in txt_rows)

        with pytest.raises(ConflictError) as dup_exc:
            await service.upload_and_index(
                db, _make_upload("notes_copy.txt", txt_bytes, "text/plain"), owner_id="alice"
            )
        assert dup_exc.value.code == "duplicate_document"

        deleted_ok = await service.delete_document(db, pdf_doc.id, owner_id="alice")
        assert deleted_ok is True
        assert not any(r["document_id"] == pdf_doc.id for r in backend.store.values())
        remaining = await service.list_documents(db, owner_id="alice")
        assert {d.id for d in remaining} == {docx_doc.id, txt_doc.id}


async def test_failure_paths_never_mark_document_indexed(monkeypatch):
    _configure_env(monkeypatch)
    await init_db()
    settings = get_settings()

    svc_a = DocumentService(
        settings=settings,
        text_extractor=TextExtractionService(),
        chunker=ChunkingService(),
        embeddings=_StubEmbeddings(),  # type: ignore[arg-type]
        vector_store=SupabaseVectorService(settings, db_backend=_InMemorySupabaseBackend()),
    )
    async with get_session_factory()() as db:
        with pytest.raises(BadRequestError):
            await svc_a.upload_and_index(
                db,
                _make_upload("broken.pdf", b"%PDF-1.4\nnot-valid-xref-corrupt", "application/pdf"),
                owner_id="alice",
            )
        failed_docs = await svc_a.list_documents(db, owner_id="alice", status_filter="failed")
        assert len(failed_docs) == 1
        assert failed_docs[0].status == DocumentStatus.FAILED.value

    backend_b = _InMemorySupabaseBackend()
    svc_b = DocumentService(
        settings=settings,
        text_extractor=TextExtractionService(),
        chunker=ChunkingService(),
        embeddings=_StubEmbeddings(fail=True),  # type: ignore[arg-type]
        vector_store=SupabaseVectorService(settings, db_backend=backend_b),
    )
    async with get_session_factory()() as db:
        with pytest.raises(ExternalServiceError):
            await svc_b.upload_and_index(
                db, _make_upload("embed_fail.txt", b"Valid text content.", "text/plain"), owner_id="alice"
            )
        assert len(backend_b.store) == 0

    backend_c = _InMemorySupabaseBackend(drop_count=True)
    svc_c = DocumentService(
        settings=settings,
        text_extractor=TextExtractionService(),
        chunker=ChunkingService(),
        embeddings=_StubEmbeddings(),  # type: ignore[arg-type]
        vector_store=SupabaseVectorService(settings, db_backend=backend_c),
    )
    async with get_session_factory()() as db:
        with pytest.raises(ExternalServiceError) as verify_exc:
            await svc_c.upload_and_index(
                db, _make_upload("verify_fail.txt", b"Verify rollback text.", "text/plain"), owner_id="alice"
            )
        assert verify_exc.value.code == "supabase_verification_failed"
        assert len(backend_c.store) == 0
        failed_list = await svc_c.list_documents(db, owner_id="alice", status_filter="failed")
        assert any(doc.filename == "verify_fail.txt" for doc in failed_list)
