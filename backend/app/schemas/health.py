"""Health check response schema (never includes secrets)."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    database_connected: bool
    gemini_configured: bool
    gemini_embeddings_configured: bool
    supabase_configured: bool
    gemini_model_configured: bool
    embedding_model_configured: bool
    embedding_dimensions: int
    missing_env_vars: list[str]
