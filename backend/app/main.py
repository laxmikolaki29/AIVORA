"""FastAPI application factory and entrypoint for AIVORA."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, conversations, documents, health
from app.core.config import get_settings
from app.core.database import close_db, init_db
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    settings = get_settings()
    settings.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
    await init_db()
    yield
    await close_db()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        description=(
            "AIVORA — Intelligence That Understands You. "
            "Personal AI assistant with Google Gemini & Supabase pgvector RAG."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "https://vercel.app",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            *settings.cors_origin_list,
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    @app.get("/", tags=["health"])
    async def root() -> dict[str, str]:
        return {
            "app": settings.app_name,
            "tagline": "Intelligence That Understands You.",
            "status": "ok",
            "health": f"{settings.api_prefix.rstrip('/')}/health",
            "docs": "/docs",
        }

    prefix = settings.api_prefix.rstrip("/")
    app.include_router(health.router, prefix=prefix)
    app.include_router(conversations.router, prefix=prefix)
    app.include_router(chat.router, prefix=prefix)
    app.include_router(documents.router, prefix=prefix)

    return app


app = create_app()
