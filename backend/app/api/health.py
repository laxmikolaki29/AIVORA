"""Health and non-secret readiness endpoint."""

from fastapi import APIRouter, Depends

from app.api.deps import get_settings
from app.core.config import Settings
from app.core.database import check_db_health
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    db_ok = await check_db_health()
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        database_connected=db_ok,
        gemini_configured=settings.gemini_configured,
        gemini_embeddings_configured=settings.gemini_embeddings_configured,
        supabase_configured=settings.supabase_configured,
        gemini_model_configured=bool(settings.gemini_chat_model.strip()),
        embedding_model_configured=bool(settings.gemini_embedding_model.strip()),
        embedding_dimensions=settings.gemini_embedding_dimensions,
        missing_env_vars=settings.missing_env_vars,
    )
