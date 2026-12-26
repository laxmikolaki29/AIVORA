# AIVORA — Backend Setup Guide

**Stack:** Python 3.12 · FastAPI · SQLAlchemy (Async SQLite) · Google Gemini (`google-genai`) · Supabase PostgreSQL (`pgvector`)

## Prerequisites

- **`uv`** (installed on this machine: `0.10.8`) or Python `3.12+` with `pip`.
- Valid credentials in `backend/.env` (see [AI Integration Guide](./AI_INTEGRATION.md) and [Supabase Setup Guide](./SUPABASE_SETUP.md)).

## Installation (Windows PowerShell)

```powershell
cd c:\Aivora\backend

# 1. Create Python 3.12 virtual environment
uv venv --python 3.12 .venv

# 2. Install pinned dependencies
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# 3. Create environment file (if not already present)
Copy-Item .env.example .env
```

Edit `backend/.env` with your real `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_DB_URL`.

## Running the Backend Server

```powershell
cd c:\Aivora\backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Health Check:** http://127.0.0.1:8000/api/health
- **Interactive Swagger Docs:** http://127.0.0.1:8000/docs

## Running Tests & Linting

```powershell
cd c:\Aivora\backend
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -v
```

Tests use an isolated temporary SQLite database via `tests/conftest.py` so your real `backend/data/aivora.db` is never modified by automated tests.

## Backend Directory Map

| Path | Responsibility |
|---|---|
| `app/main.py` | FastAPI app factory, CORS, lifespan (DB init + migration), routers |
| `app/core/` | Typed settings (`config.py`), async SQLite (`database.py`), exceptions, logging |
| `app/models/` | SQLite ORM models (`Conversation`, `Message`, `Document`) with `owner_id` |
| `app/schemas/` | Pydantic v2 request/response DTOs |
| `app/services/` | 9 dedicated single-responsibility services (Gemini, Embeddings, Supabase Vector, Text Extraction, Chunking, Document, Retrieval, RAG, Conversation) |
| `app/api/` | Thin HTTP/SSE route handlers & dependency providers |
| `data/` | Runtime SQLite database (`aivora.db`, gitignored) |
| `uploads/` | Uploaded source documents (UUID filenames, gitignored) |

## Troubleshooting

- **`missing_env_vars` not empty on `/api/health`:** Confirm keys are in `backend/.env` (NOT `backend/.env.example`) and restart `uvicorn`.
- **`503 gemini_not_configured` / `rag_not_configured`:** Fill in the exact variable names returned in the error response message.
- **Slow/timeout on `gemini-3.8-flash`:** Keep `GEMINI_MODEL=gemini-3.1-flash-lite` (verified `~1.3s` response time).
