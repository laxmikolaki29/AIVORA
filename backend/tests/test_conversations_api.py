"""Tests for GET /api/conversations, POST, GET/{id}, PATCH/{id}, DELETE/{id}, ownership & isolation."""

from fastapi.testclient import TestClient

from app.core.database import get_session_factory
from app.main import app
from app.services.conversation_service import ConversationService


def test_conversation_crud_lifecycle():
    with TestClient(app) as client:
        # POST /api/conversations
        created = client.post("/api/conversations", json={"title": "Architecture Review"})
        assert created.status_code == 201
        conv_id = created.json()["id"]
        assert created.json()["title"] == "Architecture Review"
        assert created.json()["message_count"] == 0

        # GET /api/conversations
        listed = client.get("/api/conversations")
        assert listed.status_code == 200
        assert any(item["id"] == conv_id for item in listed.json())

        # GET /api/conversations/{id}
        detail = client.get(f"/api/conversations/{conv_id}")
        assert detail.status_code == 200
        assert detail.json()["messages"] == []

        # PATCH /api/conversations/{id}
        renamed = client.patch(f"/api/conversations/{conv_id}", json={"title": "Updated Title"})
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Updated Title"

        # Validation: blank title rejected
        bad_rename = client.patch(f"/api/conversations/{conv_id}", json={"title": "   "})
        assert bad_rename.status_code == 422

        # DELETE /api/conversations/{id}
        deleted = client.delete(f"/api/conversations/{conv_id}")
        assert deleted.status_code == 204

        # GET deleted -> 404
        missing = client.get(f"/api/conversations/{conv_id}")
        assert missing.status_code == 404

        # DELETE missing -> 404
        missing_del = client.delete(f"/api/conversations/{conv_id}")
        assert missing_del.status_code == 404


def test_conversation_ownership_isolation():
    alice = {"X-Owner-Id": "alice"}
    bob = {"X-Owner-Id": "bob"}

    with TestClient(app) as client:
        created = client.post("/api/conversations", json={"title": "Alice Secret"}, headers=alice)
        assert created.status_code == 201
        conv_id = created.json()["id"]

        # Bob cannot see Alice's conversation in list
        bob_list = client.get("/api/conversations", headers=bob)
        assert bob_list.status_code == 200
        assert all(item["id"] != conv_id for item in bob_list.json())

        # Bob receives 403 on GET, PATCH, DELETE
        assert client.get(f"/api/conversations/{conv_id}", headers=bob).status_code == 403
        assert (
            client.patch(f"/api/conversations/{conv_id}", json={"title": "Hijack"}, headers=bob).status_code
            == 403
        )
        assert client.delete(f"/api/conversations/{conv_id}", headers=bob).status_code == 403

        # Invalid owner header rejected
        assert client.get("/api/conversations", headers={"X-Owner-Id": "bad header!"}).status_code == 400


async def test_unrelated_conversations_do_not_share_context():
    with TestClient(app):
        service = ConversationService()
        async with get_session_factory()() as db:
            conv_a = await service.create_conversation(db, owner_id="alice", title="Thread A")
            conv_b = await service.create_conversation(db, owner_id="alice", title="Thread B")

            await service.add_message(
                db,
                conversation_id=conv_a.id,
                owner_id="alice",
                role="user",
                content="Secret project code is ALPHA-9.",
            )
            await service.add_message(
                db,
                conversation_id=conv_b.id,
                owner_id="alice",
                role="user",
                content="What is the weather like?",
            )

            hist_a = await service.get_conversation_history(db, conv_a.id, owner_id="alice")
            hist_b = await service.get_conversation_history(db, conv_b.id, owner_id="alice")

            assert len(hist_a) == 1
            assert "ALPHA-9" in hist_a[0].content
            assert len(hist_b) == 1
            assert "ALPHA-9" not in hist_b[0].content


def test_chat_endpoints_validate_and_return_503_when_unconfigured():
    with TestClient(app) as client:
        # Validation: empty message -> 422
        empty_resp = client.post("/api/chat", json={"message": "   ", "use_rag": False})
        assert empty_resp.status_code == 422

        # POST /api/chat -> clean 503 with zero orphaned conversations
        before = len(client.get("/api/conversations").json())
        resp = client.post("/api/chat", json={"message": "Hello AIVORA", "use_rag": False})
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "gemini_not_configured"
        assert "GEMINI_API_KEY" in resp.json()["error"]["message"]
        assert "GEMINI_CHAT_MODEL" in resp.json()["error"]["message"]

        # POST /api/chat with stream=true -> clean 503
        stream_flag_resp = client.post(
            "/api/chat", json={"message": "Hello stream", "use_rag": False, "stream": True}
        )
        assert stream_flag_resp.status_code == 503
        assert stream_flag_resp.json()["error"]["code"] == "gemini_not_configured"

        # POST /api/chat/stream -> clean 503
        stream_resp = client.post("/api/chat/stream", json={"message": "Hello SSE", "use_rag": False})
        assert stream_resp.status_code == 503
        assert stream_resp.json()["error"]["code"] == "gemini_not_configured"

        assert len(client.get("/api/conversations").json()) == before
