"""Tests for /api/documents endpoints: upload validation, listing, ownership checks, delete."""

from fastapi.testclient import TestClient

from app.core.database import get_session_factory
from app.main import app
from app.models.document import Document, DocumentStatus


def test_list_documents_empty_initially():
    with TestClient(app) as client:
        resp = client.get("/api/documents")
    assert resp.status_code == 200
    assert resp.json() == {"documents": [], "total": 0}


def test_get_and_delete_missing_document_return_404():
    with TestClient(app) as client:
        get_resp = client.get("/api/documents/non-existent-id")
        assert get_resp.status_code == 404
        assert get_resp.json()["error"]["code"] == "document_not_found"

        del_resp = client.delete("/api/documents/non-existent-id")
        assert del_resp.status_code == 404
        assert del_resp.json()["error"]["code"] == "document_not_found"


def test_upload_validation_rejects_bad_files():
    with TestClient(app) as client:
        # Unsupported extension
        ext_resp = client.post(
            "/api/documents/upload",
            files={"file": ("script.exe", b"binary", "application/octet-stream")},
        )
        assert ext_resp.status_code == 400
        assert ext_resp.json()["error"]["code"] == "unsupported_file_type"

        # Empty file
        empty_resp = client.post(
            "/api/documents/upload",
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        assert empty_resp.status_code == 400
        assert empty_resp.json()["error"]["code"] == "empty_file"

        # Spoofed PDF signature
        pdf_resp = client.post(
            "/api/documents/upload",
            files={"file": ("fake.pdf", b"NOT_A_REAL_PDF", "application/pdf")},
        )
        assert pdf_resp.status_code == 400
        assert pdf_resp.json()["error"]["code"] == "invalid_file_content"

        # Spoofed DOCX signature
        docx_resp = client.post(
            "/api/documents/upload",
            files={
                "file": (
                    "fake.docx",
                    b"NOT_A_ZIP_DOCX",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert docx_resp.status_code == 400
        assert docx_resp.json()["error"]["code"] == "invalid_file_content"

        # Binary content inside .txt
        bin_txt_resp = client.post(
            "/api/documents/upload",
            files={"file": ("fake.txt", b"hello\x00world", "text/plain")},
        )
        assert bin_txt_resp.status_code == 400
        assert bin_txt_resp.json()["error"]["code"] == "invalid_file_content"


def test_upload_valid_file_returns_503_when_unconfigured():
    with TestClient(app) as client:
        resp = client.post(
            "/api/documents/upload",
            files={"file": ("notes.md", b"# Hello Aivora", "text/markdown")},
        )
        assert resp.status_code == 503
        body = resp.json()
        assert body["error"]["code"] == "rag_not_configured"
        assert "GEMINI_API_KEY" in body["error"]["message"]
        assert "GEMINI_EMBEDDING_MODEL" in body["error"]["message"]
        assert "SUPABASE_URL" in body["error"]["message"]
        assert "SUPABASE_SERVICE_ROLE_KEY" in body["error"]["message"]
        assert "SUPABASE_DB_URL" in body["error"]["message"]

        assert client.get("/api/documents").json()["total"] == 0


async def test_document_ownership_enforcement():
    alice = {"X-Owner-Id": "alice"}
    bob = {"X-Owner-Id": "bob"}

    with TestClient(app) as client:
        # Insert a real SQLite document record owned by Alice to verify ownership endpoints offline
        async with get_session_factory()() as db:
            doc = Document(
                owner_id="alice",
                filename="alice_notes.md",
                stored_filename="alice-test-doc.md",
                file_type="md",
                file_size_bytes=20,
                content_hash="abc123",
                status=DocumentStatus.FAILED.value,
                chunk_count=0,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)
            doc_id = doc.id

        # Alice can list and fetch her document
        alice_list = client.get("/api/documents", headers=alice)
        assert alice_list.status_code == 200
        assert alice_list.json()["total"] == 1
        assert alice_list.json()["documents"][0]["id"] == doc_id

        alice_get = client.get(f"/api/documents/{doc_id}", headers=alice)
        assert alice_get.status_code == 200
        assert alice_get.json()["owner_id"] == "alice"

        # Bob cannot list, fetch, or delete Alice's document
        assert client.get("/api/documents", headers=bob).json()["total"] == 0
        assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 403
        assert client.delete(f"/api/documents/{doc_id}", headers=bob).status_code == 403

        # Alice can delete her own document
        del_resp = client.delete(f"/api/documents/{doc_id}", headers=alice)
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True
        assert client.get(f"/api/documents/{doc_id}", headers=alice).status_code == 404
