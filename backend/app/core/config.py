"""Typed application configuration loaded strictly from backend environment variables."""

import os
import tempfile
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = BACKEND_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings. API keys and DB credentials use SecretStr so they are never logged."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Google Gemini (sole AI & embedding provider — models strictly configured via env)
    gemini_api_key: SecretStr = SecretStr("")
    gemini_chat_model: str = ""
    gemini_embedding_model: str = ""
    gemini_embedding_dimensions: int = Field(default=1536, ge=64, le=3072)

    # Supabase PostgreSQL + pgvector (sole vector database)
    supabase_url: str = ""
    supabase_service_role_key: SecretStr = SecretStr("")
    supabase_db_url: SecretStr = SecretStr("")
    supabase_vector_table: str = "document_chunks"
    supabase_namespace: str = "default"

    # Application & local SQLite storage
    app_env: str = "development"
    app_name: str = "AIVORA"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    database_url: str = "sqlite+aiosqlite:///./data/aivora.db"
    upload_dir: str = "./uploads"
    max_upload_mb: int = Field(default=20, ge=1, le=100)

    # RAG & chunking
    chunk_size_tokens: int = Field(default=500, ge=100, le=4000)
    chunk_overlap_tokens: int = Field(default=80, ge=0, le=1000)
    max_chunk_length_chars: int = Field(default=2400, ge=200, le=16000)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    max_history_messages: int = Field(default=20, ge=2, le=100)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_serverless(self) -> bool:
        return bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))

    @property
    def resolved_upload_dir(self) -> Path:
        path = Path(self.upload_dir)
        if not path.is_absolute():
            if self.is_serverless:
                return Path(tempfile.gettempdir()) / "aivora" / path.name
            path = (BACKEND_ROOT / path).resolve()
        return path

    @property
    def resolved_database_url(self) -> str:
        prefix = "sqlite+aiosqlite:///"
        if self.database_url.startswith(prefix):
            raw_path = self.database_url.removeprefix(prefix)
            if raw_path != ":memory:":
                db_path = Path(raw_path)
                if not db_path.is_absolute():
                    if self.is_serverless:
                        db_path = Path(tempfile.gettempdir()) / "aivora" / db_path.name
                    else:
                        db_path = (BACKEND_ROOT / db_path).resolve()
                    db_path.parent.mkdir(parents=True, exist_ok=True)
                    return f"{prefix}{db_path.as_posix()}"
        return self.database_url

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def gemini_api_key_value(self) -> str:
        return self.gemini_api_key.get_secret_value().strip()

    @property
    def supabase_service_role_key_value(self) -> str:
        return self.supabase_service_role_key.get_secret_value().strip()

    @property
    def supabase_db_url_value(self) -> str:
        return self.supabase_db_url.get_secret_value().strip()

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key_value and self.gemini_chat_model.strip())

    @property
    def gemini_embeddings_configured(self) -> bool:
        return bool(self.gemini_api_key_value and self.gemini_embedding_model.strip())

    @property
    def supabase_configured(self) -> bool:
        return bool(
            self.supabase_url.strip()
            and self.supabase_service_role_key_value
            and self.supabase_db_url_value
        )

    @property
    def missing_chat_env_vars(self) -> list[str]:
        missing: list[str] = []
        if not self.gemini_api_key_value:
            missing.append("GEMINI_API_KEY")
        if not self.gemini_chat_model.strip():
            missing.append("GEMINI_CHAT_MODEL")
        return missing

    @property
    def missing_rag_env_vars(self) -> list[str]:
        missing: list[str] = []
        if not self.gemini_api_key_value:
            missing.append("GEMINI_API_KEY")
        if not self.gemini_embedding_model.strip():
            missing.append("GEMINI_EMBEDDING_MODEL")
        if not self.supabase_url.strip():
            missing.append("SUPABASE_URL")
        if not self.supabase_service_role_key_value:
            missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if not self.supabase_db_url_value:
            missing.append("SUPABASE_DB_URL")
        return missing

    @property
    def missing_env_vars(self) -> list[str]:
        seen: list[str] = []
        for var in (*self.missing_chat_env_vars, *self.missing_rag_env_vars):
            if var not in seen:
                seen.append(var)
        return seen


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
