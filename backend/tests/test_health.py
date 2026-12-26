"""Health endpoint smoke tests (no live Gemini/Supabase calls)."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_returns_non_secret_status():
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["app_name"] == "AIVORA"
    assert data["database_connected"] is True
    assert "gemini_api_key" not in data
    assert "supabase_service_role_key" not in data
    assert "supabase_db_url" not in data
    assert data["gemini_configured"] is False
    assert data["supabase_configured"] is False
    assert data["embedding_dimensions"] == 1536
    assert "GEMINI_API_KEY" in data["missing_env_vars"]
    assert "GEMINI_CHAT_MODEL" in data["missing_env_vars"]
    assert "SUPABASE_DB_URL" in data["missing_env_vars"]
