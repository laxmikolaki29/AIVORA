"""Pytest fixtures providing an isolated temporary SQLite database per test."""

import pytest

from app.core import config, database


@pytest.fixture(autouse=True)
async def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_aivora.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", upload_dir.as_posix())
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_CHAT_MODEL", "")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "")
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setenv("SUPABASE_DB_URL", "")

    config.get_settings.cache_clear()
    await database.close_db()

    yield

    await database.close_db()
    config.get_settings.cache_clear()
