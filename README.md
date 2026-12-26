# AIVORA

**Intelligence That Understands You.**

A modern, ChatGPT-inspired personal AI assistant combining general multi-turn conversations with document-based knowledge retrieval (RAG), built with **React + TypeScript**, **Python FastAPI**, **Google Gemini API** (`gemini-3.1-flash-lite` + `gemini-embedding-2`, `1536` dims), **Supabase PostgreSQL + `pgvector`**, and **local SQLite**.

---

## Documentation

- [Backend Setup Guide](./docs/BACKEND_SETUP.md)
- [Frontend Setup Guide](./docs/FRONTEND_SETUP.md)
- [Google Gemini Integration Guide](./docs/AI_INTEGRATION.md)
- [Supabase pgvector Setup Guide](./docs/SUPABASE_SETUP.md)
- [API Reference](./docs/API_REFERENCE.md)
- [RAG Architecture](./docs/RAG_ARCHITECTURE.md)
- [Testing Report](./docs/TESTING_REPORT.md)

## Quick Start

### 1. Environment Variables
```powershell
Copy-Item c:\Aivora\backend\.env.example c:\Aivora\backend\.env
# Fill in GEMINI_API_KEY, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_DB_URL
```

Run [backend/sql/001_init_pgvector.sql](./backend/sql/001_init_pgvector.sql) once in your Supabase SQL Editor to enable `pgvector` and create `public.document_chunks` (`vector(1536)` + HNSW cosine index + RLS).

### 2. Backend
```powershell
cd c:\Aivora\backend
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend
```powershell
cd c:\Aivora\frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173 (API docs: http://127.0.0.1:8000/docs).

## Verification Commands
```powershell
# Backend lint + tests
cd c:\Aivora\backend
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -v

# Frontend typecheck + build
cd c:\Aivora\frontend
npm run typecheck
npm run build
```

## Storage Separation
- **Local SQLite (`backend/data/aivora.db`):** Conversations, message history, citations, document metadata, and processing status (single-user local mode).
- **Supabase PostgreSQL + `pgvector` (`public.document_chunks`):** Sole vector database storing chunk embeddings (`vector(1536)`), text, and metadata with strict `owner_id` & `namespace` filtering and RLS enabled.
