# AIVORA — Supabase PostgreSQL + pgvector Setup Guide

Supabase PostgreSQL with the `pgvector` extension is AIVORA's **sole vector database** for document chunk embeddings, owner-scoped cosine similarity search, indexing verification, and deletion.

## 1. Create a Supabase Project

1. Sign in at https://supabase.com/ and create a new project.
2. Wait for the database to finish provisioning.

## 2. Run the pgvector Schema

1. Open **SQL Editor** in your Supabase dashboard.
2. Copy and execute [backend/sql/001_init_pgvector.sql](../backend/sql/001_init_pgvector.sql).
3. This idempotently:
   - Enables the `vector` (`pgvector`) extension.
   - Creates `public.document_chunks` with `embedding vector(1536)` (verified against `gemini-embedding-2` with `output_dimensionality=1536`).
   - Adds an **HNSW cosine index** (`vector_cosine_ops`) plus B-tree indexes on `(owner_id, namespace)` and `(document_id, owner_id)`.
   - Enables **Row Level Security (RLS)** so anonymous/browser clients cannot read or mutate vector rows directly.

## 3. Configure Backend Environment Variables

Collect these values from **Project Settings → API** and **Project Settings → Database** and add them to gitignored `backend/.env`:

```dotenv
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_DB_URL=postgresql://postgres.<project-ref>:<db-password>@<host>:5432/postgres?sslmode=require
SUPABASE_VECTOR_TABLE=document_chunks
SUPABASE_NAMESPACE=default
```

> **Security:** Never place `SUPABASE_SERVICE_ROLE_KEY` or `SUPABASE_DB_URL` in frontend code, logs, screenshots, or Git commits.

## 4. Test Connectivity & Schema Validation

```powershell
cd c:\Aivora\backend
.\.venv\Scripts\python.exe -c "import asyncio; from app.core.config import get_settings; from app.services.supabase_vector_service import SupabaseVectorService; print(asyncio.run(SupabaseVectorService(get_settings()).validate_index()))"
```

Expected output:
```text
{'connected': True, 'table': 'document_chunks', 'pgvector_enabled': True, 'dimension': 1536, 'expected_dimension': 1536, 'dimension_matches': True, 'namespace': 'default'}
```

## 5. Stored Vector Dimension Rationale (`1536`)

Live verification against `gemini-embedding-2`:
- Default (`output_dimensionality` omitted): `3072` (`l2_norm=1.0`)
- Explicit `768`: `768` (`l2_norm=1.000001`)
- Explicit **`1536`**: **`1536`** (`l2_norm=1.000001`) — chosen because it matches Google's recommended MRL size, is auto-normalized for cosine similarity, and fits natively inside standard `pgvector` **HNSW** indexes (`vector(<=2000)`).
