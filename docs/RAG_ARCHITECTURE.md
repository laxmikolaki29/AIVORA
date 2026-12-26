# AIVORA — RAG Architecture

## System Overview

```mermaid
flowchart LR
    U["User (React + TypeScript)"] -- "REST + SSE (/api/*)" --> API["FastAPI Backend"]
    API --> CS["ConversationService"]
    API --> DS["DocumentService"]
    API --> RS["RAGService"]

    DS --> TE["TextExtractionService\n(PDF, DOCX, TXT, MD)"]
    DS --> CH["ChunkingService\n(Size, Overlap, Max Chars)"]
    DS --> ES["EmbeddingService\n(gemini-embedding-2, 1536d)"]
    DS --> SV["SupabaseVectorService\n(PostgreSQL + pgvector)"]

    RS --> RET["RetrievalService\n(Gate, Follow-up, Prune)"]
    RET --> ES
    RET --> SV
    RS --> GM["GeminiService\n(gemini-3.1-flash-lite)"]

    CS & DS --> DB[("Local SQLite\n(Conversations, Messages, Doc Status)")]
    DS --> FS[("backend/uploads/")]
```

## Document Ingestion Pipeline

1. **Validate:** Allowlisted extensions (`.pdf`, `.docx`, `.txt`, `.md`), size cap (`20 MB`), non-empty check, magic-byte signatures, encrypted PDF rejection.
2. **Duplicate Check:** SHA-256 `content_hash` checked per `owner_id` (`409 Conflict` if already `indexed` or `processing`; failed uploads remain retryable).
3. **Extract & Clean:** Preserves real `page_number` for PDFs (`NULL` for DOCX/TXT/MD — never fake `0`). Normalizes line endings, strips control chars, repairs wrapped hyphens, collapses whitespace.
4. **Chunk:** Recursive token-aware splitter honoring `CHUNK_SIZE_TOKENS=500`, `CHUNK_OVERLAP_TOKENS=80`, and `MAX_CHUNK_LENGTH_CHARS=2400`.
5. **Embed:** `gemini-embedding-2` with explicit `types.Content` wrappers and `output_dimensionality=1536` (verified `1:1` count and `1536` dims).
6. **Store & Verify in Supabase:** Transactional upsert into `public.document_chunks` (`vector(1536)`, HNSW cosine index, RLS enabled), followed by `SELECT COUNT(*)` verification before marking SQLite `status='indexed'`. Partial writes roll back cleanly on failure.

## Retrieval & Grounding Pipeline

1. **Intent Gate:** `should_retrieve()` skips trivial greetings, acknowledgments, and short generic questions so general chat never queries Supabase.
2. **Follow-up Resolution:** Prepends the previous RAG user question when the new message depends on prior document context.
3. **Owner-Scoped Cosine Search:** Queries Supabase using `1 - (embedding <=> $1::vector)` filtered strictly by `owner_id`, `namespace`, and optional `document_id = ANY(...)`.
4. **Relevance Pruning & Grounding:** Deduplicates `(document_id, chunk_index)`, prunes weak matches below `max(RAG_SCORE_THRESHOLD, top_score - 0.25)`, instructs Gemini to cite `[Source N]` and never invent facts or `Page 0`, and filters returned `citations` to only chunks actually cited.
5. **Conversation Isolation:** Every conversation history query filters strictly by both `conversation_id` and `owner_id`.
