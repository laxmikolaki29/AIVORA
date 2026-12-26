"""Offline unit tests for Google Gemini error mapping, role conversion, and retrieval gating.

NOTE: These tests verify SDK resilience and routing logic offline. They do NOT
substitute for live Gemini API verification once GEMINI_API_KEY is configured in backend/.env.
"""

from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.models.conversation import Message
from app.services.embedding_service import EmbeddingService
from app.services.gemini_service import GeminiService, _to_gemini_contents, map_gemini_error
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.supabase_vector_service import SupabaseVectorService


def test_map_gemini_errors_never_leak_secrets():
    secret = "AIzaSy-secret-do-not-leak"

    auth_err = map_gemini_error(SimpleNamespace(code=403, message=secret))
    assert auth_err.status_code == 401
    assert auth_err.code == "gemini_auth_error"
    assert secret not in auth_err.message

    rate_err = map_gemini_error(SimpleNamespace(code=429, message=secret))
    assert rate_err.status_code == 429
    assert rate_err.code == "gemini_rate_limit"
    assert secret not in rate_err.message

    not_found_err = map_gemini_error(SimpleNamespace(code=404, message=secret))
    assert not_found_err.status_code == 404
    assert not_found_err.code == "gemini_model_not_found"

    bad_req_err = map_gemini_error(SimpleNamespace(code=400, message=secret))
    assert bad_req_err.status_code == 400
    assert bad_req_err.code == "gemini_bad_request"

    timeout_err = map_gemini_error(TimeoutError(secret))
    assert timeout_err.status_code == 504
    assert timeout_err.code == "gemini_timeout"

    server_err = map_gemini_error(SimpleNamespace(code=503, message=secret))
    assert server_err.status_code == 502
    assert server_err.code == "gemini_api_error"


def test_gemini_role_mapping_converts_assistant_to_model():
    contents = _to_gemini_contents(
        [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there!"},
            {"role": "user", "content": "How are you?"},
        ]
    )
    assert [c.role for c in contents] == ["user", "model", "user"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("hi", False),
        ("Hello!", False),
        ("Thanks a lot!", False),
        ("ok", False),
        ("bye", False),
        ("Explain FastAPI", False),
        ("Summarize my uploaded PDF document", True),
        ("What does the report say about Q4 revenue?", True),
        ("According to my notes, what is the deadline?", True),
    ],
)
def test_retrieval_gating_skips_ordinary_questions(query: str, expected: bool):
    settings = get_settings()
    service = RetrievalService(settings, EmbeddingService(settings), SupabaseVectorService(settings))
    assert service.should_retrieve(query) is expected


def test_retrieval_always_runs_when_explicit_document_ids_provided():
    settings = get_settings()
    service = RetrievalService(settings, EmbeddingService(settings), SupabaseVectorService(settings))
    assert service.should_retrieve("hi", document_ids=["doc-1"]) is True


def test_rag_service_preserves_multiturn_order():
    settings = get_settings()
    rag = RAGService(
        settings,
        GeminiService(settings),
        RetrievalService(settings, EmbeddingService(settings), SupabaseVectorService(settings)),
    )
    messages = [
        Message(conversation_id="c1", role="user", content="Turn 1 user"),
        Message(conversation_id="c1", role="assistant", content="Turn 1 assistant"),
        Message(conversation_id="c1", role="user", content="Turn 2 follow-up"),
    ]
    assert rag.build_input_messages(messages) == [
        {"role": "user", "content": "Turn 1 user"},
        {"role": "assistant", "content": "Turn 1 assistant"},
        {"role": "user", "content": "Turn 2 follow-up"},
    ]
