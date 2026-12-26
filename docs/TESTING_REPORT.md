# AIVORA — Testing Report (Google Gemini + Supabase pgvector)

**Date:** 2026-12-26  
**Stack:** React + TypeScript · FastAPI · SQLite · Google Gemini (`gemini-3.1-flash-lite` + `gemini-embedding-2`, `1536d`) · Supabase PostgreSQL + `pgvector` (`document_chunks`, HNSW cosine index, RLS enabled)

## Summary

| Suite | Result |
|---|---|
| **Backend Lint (`ruff check app tests`)** | **PASS** — All checks passed |
| **Backend Automated Tests (`pytest -v`)** | **PASS** — `47 passed, 1 warning` |
| **Live End-to-End QA (`comprehensive_qa.py` via Vite proxy)** | **PASS** — **`23 / 23 passed` (`0` failures)** |
| **Supabase Schema Validation** | **PASS** — `connected=True`, `pgvector_enabled=True`, `dimension=1536` |
| **Supabase Post-QA Cleanup** | **PASS** — `0` leftover `qa-alice` chunks (`local-default` user doc `Advanced Java.pdf`, `76` chunks, untouched) |
| **Frontend TypeScript & Build (`tsc --noEmit`, `vite build`)** | **PASS** — `0` errors (`dist/` built cleanly) |
| **Secret Scan** | **PASS** — `0` real keys outside gitignored `backend/.env` |
| **Automated Chrome Visual Inspection** | **NOT EXECUTED** — `chrome_devtools` MCP unavailable |

## Live End-to-End Results (23 / 23 PASS)

### General Chat
- New conversation (`201 Created`) — **PASS**
- Streaming first turn (`200` SSE, `4` tokens, `0` citations) — **PASS**
- Multi-turn recall (`"Rust"`) — **PASS**
- Stop generation (client disconnect mid-stream; `/api/health` stayed `200`) — **PASS**
- Conversation history (`5` messages) & rename persistence (`200`) — **PASS**

### Document Processing
- 2-page PDF upload (`201 indexed`, `pages=2`, `chunks=2`) — **PASS**
- DOCX upload (`201 indexed`, `pages=None`, `chunks=1`) — **PASS**
- TXT upload (`201 indexed`, `pages=None`, `chunks=1`) — **PASS**
- Unsupported file `.exe` (`400 unsupported_file_type`) — **PASS**
- Empty document `0` bytes (`400 empty_file`) — **PASS**
- Duplicate document (`409 duplicate_document`) — **PASS**
- Corrupt PDF extraction failure (`400`, recorded `status='failed'`) — **PASS**
- Embedding & indexing verification rollback — **PASS** *(automated fault-injection in `pytest`)*

### RAG (Live Gemini + Live Supabase pgvector)
- Direct doc question (`24`, `Employee_Handbook.pdf` Page 2, cosine score `0.8154`, no `Page 0`) — **PASS**
- Multi-section question (pages `[1, 2]`, hours + `10` sick days) — **PASS**
- Follow-up context resolution (`24`, Page 2) — **PASS**
- Multi-document retrieval (`Employee_Handbook.pdf` + `Company_Policy.docx`, no `Page 0`) — **PASS**
- Missing information honesty (maternity leave not found) — **PASS**

### Supabase & Security
- Connection, `pgvector` extension, `vector(1536)` column match — **PASS**
- Document & vector deletion (PDF, DOCX, TXT: all `200`, `vectors_deleted=True`, remaining `0`) — **PASS**
- `/api/health` exposes zero secrets (`missing_env_vars=[]`) — **PASS**
- Unauthorized doc access (`GET=403`, `DELETE=403`, `CHAT=403`) — **PASS**
- Request validation (blank chat `422`, bad `X-Owner-Id` `400`) — **PASS**
- Conversation isolation (`NOVA-99` never leaked across threads) — **PASS**

## Issues Resolved During Migration
1. Restored the host `@` separator before `aws-1-eu-west-1.pooler.supabase.com` in `SUPABASE_DB_URL` (Find-and-Replace had encoded it to `%40`) and appended `?sslmode=require`.
2. Fixed `gemini-embedding-2` multimodal batch collapse by wrapping items in `types.Content`.
3. Removed obsolete `pinecone` packages from `backend/.venv` and `backend/requirements.txt` after live Supabase verification passed. *(Remote Pinecone index data was untouched.)*
4. Scanned-PDF OCR, login/JWT auth, conversation export, and Docker remain postponed as requested.
