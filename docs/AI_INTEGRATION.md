# AIVORA — Google Gemini Integration Guide

**Active Sole AI & Embedding Provider:** Google Gemini API via the official **`google-genai`** Python SDK (`2.34.0`).

## 1. Setup

1. Sign in to Google AI Studio (https://aistudio.google.com/).
2. Generate an API key (configure billing/tier limits as required).
3. Add credentials and model names to gitignored `backend/.env`:

```dotenv
GEMINI_API_KEY=<your-gemini-api-key>
GEMINI_CHAT_MODEL=gemini-3.1-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-2
GEMINI_EMBEDDING_DIMENSIONS=1536
```

## 2. Verified Live Models & Embedding Dimensions

- **Chat (`GEMINI_CHAT_MODEL`):** `gemini-3.1-flash-lite` — handles general conversation, streaming, multi-turn context, summaries, writing assistance, and grounded RAG answers.
- **Embeddings (`GEMINI_EMBEDDING_MODEL`):** `gemini-embedding-2` — live verified outputs:
  - Default (omitted): `3072` (`float`, `l2_norm=1.0`)
  - Explicit `768`: `768` (`float`, `l2_norm=1.000001`)
  - Explicit **`1536`**: **`1536`** (`float`, `l2_norm=1.000001`) — matches Supabase `vector(1536)` + HNSW index.
  - Multi-chunk batching uses explicit `types.Content(parts=[types.Part.from_text(text=...)])` objects so `gemini-embedding-2` always returns exactly 1 embedding per chunk.

## 3. Resilience & Security

- `25s` timeout, `1` retry for transient `429`/`5xx`/`httpx.TimeoutException` errors (including pre-first-token streaming retry).
- Safe error mapping (`401`/`403`, `429`, `404`, `400`, `504`, `502`) never logs or exposes `GEMINI_API_KEY`.
- Frontend has zero Gemini SDK dependencies or API keys.

## 4. Quick Health Check

```powershell
cd c:\Aivora\backend
.\.venv\Scripts\python.exe -c "import httpx; print(httpx.get('http://127.0.0.1:8000/api/health').json())"
```
