-- ============================================================================
-- AIVORA Supabase PostgreSQL + pgvector Schema
-- Verified embedding dimension: 1536 (Google Gemini gemini-embedding-2, MRL)
-- Run once in the Supabase SQL Editor (idempotent / safe to re-run).
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS public.document_chunks (
    chunk_id        TEXT PRIMARY KEY,                -- "{document_id}::chunk::{chunk_index}"
    document_id     TEXT NOT NULL,                   -- Links to local SQLite documents.id
    owner_id        TEXT NOT NULL DEFAULT 'local-default',
    namespace       TEXT NOT NULL DEFAULT 'default',
    document_name   TEXT NOT NULL,
    file_type       TEXT NOT NULL,                   -- pdf | docx | txt | md
    chunk_index     INTEGER NOT NULL,
    page_number     INTEGER NULL,                    -- NULL for DOCX/TXT/MD (never fake 0)
    content         TEXT NOT NULL,
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding       vector(1536) NOT NULL,           -- Verified gemini-embedding-2 output_dimensionality=1536
    uploaded_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_aivora_file_type CHECK (file_type IN ('pdf', 'docx', 'txt', 'md'))
);

-- HNSW cosine index (pgvector supports vector(<=2000) natively with HNSW)
CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_hnsw
    ON public.document_chunks
    USING hnsw (embedding vector_cosine_ops);

-- B-tree indexes for fast owner/namespace & document-scoped filtering and deletes
CREATE INDEX IF NOT EXISTS ix_document_chunks_owner_ns
    ON public.document_chunks (owner_id, namespace);

CREATE INDEX IF NOT EXISTS ix_document_chunks_document_owner
    ON public.document_chunks (document_id, owner_id);

-- Lock down table from anonymous/public browser access via Row Level Security
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
