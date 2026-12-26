# AIVORA — API Reference

**Base URL:** `http://127.0.0.1:8000/api` (proxied via Vite at `http://127.0.0.1:5173/api`)  
**Swagger UI:** http://127.0.0.1:8000/docs

## Common Headers

- `Content-Type: application/json` (except multipart uploads)
- `X-Owner-Id` *(optional)*: Scopes conversations and documents to a specific owner (`^[a-zA-Z0-9._-]{1,120}$`). Defaults to `local-default` when omitted; returns `400` if malformed.

## Error Response Shape

```json
{
  "error": {
    "code": "duplicate_document",
    "message": "Duplicate document detected: 'notes.txt' is already indexed."
  }
}
```

---

## Health

### `GET /api/health`
Returns non-secret service readiness flags and missing environment variable names.

```json
{
  "status": "ok",
  "app_name": "AIVORA",
  "environment": "development",
  "database_connected": true,
  "gemini_configured": true,
  "gemini_embeddings_configured": true,
  "supabase_configured": false,
  "gemini_model_configured": true,
  "embedding_model_configured": true,
  "embedding_dimensions": 1536,
  "missing_env_vars": []
}
```

---

## Conversations

| Method | Path | Purpose | Status Codes |
|---|---|---|---|
| `GET` | `/api/conversations` | List owner's conversations (`limit`, `offset`) | `200`, `400` |
| `POST` | `/api/conversations` | Create conversation (`{"title": "..."}`) | `201`, `422` |
| `GET` | `/api/conversations/{id}` | Get conversation + ordered messages & citations | `200`, `403`, `404` |
| `PATCH` | `/api/conversations/{id}` | Rename conversation (`{"title": "..."}`) | `200`, `403`, `404`, `422` |
| `DELETE` | `/api/conversations/{id}` | Delete conversation & cascaded messages | `204`, `403`, `404` |

---

## Chat

### `POST /api/chat`
Request body:
```json
{
  "conversation_id": null,
  "message": "According to the Employee Handbook, how many leave days do staff receive?",
  "use_rag": true,
  "document_ids": null,
  "stream": false
}
```
- When `stream: false`: returns `200` JSON (`conversation_id`, `conversation_title`, `user_message`, `assistant_message`, `rag_used`, `citations`).
- When `stream: true`: returns `text/event-stream` (identical to `/api/chat/stream`).
- Validates ownership of both `conversation_id` and any requested `document_ids` (`403` on foreign owner).

### `POST /api/chat/stream`
Dedicated SSE endpoint emitting:
1. `event: meta` — `{conversation_id, conversation_title, user_message}`
2. `event: token` — `{delta}` (incremental response text)
3. `event: citations` — `{citations: [...]}` *(only verified cited chunks; emitted after filtering)*
4. `event: done` — `{conversation_id, conversation_title, assistant_message, rag_used}`
5. `event: error` — `{code, message}`

Cleanly handles client disconnect mid-stream (`request.is_disconnected()` + `asyncio.CancelledError`) and persists partial non-empty responses safely.

---

## Documents

| Method | Path | Purpose | Status Codes |
|---|---|---|---|
| `POST` | `/api/documents/upload` | Multipart upload (`file`): validate → dedupe → extract → clean → chunk → embed → upsert → verify | `201`, `400`, `409`, `502`, `503` |
| `GET` | `/api/documents` | List owner's documents (optional `?status=indexed\|failed\|processing\|pending`) | `200`, `400` |
| `GET` | `/api/documents/{id}` | Fetch document metadata & status | `200`, `403`, `404` |
| `DELETE` | `/api/documents/{id}` | Delete Supabase pgvector chunks (`owner_id` + `document_id`), local file, and SQLite row | `200`, `403`, `404`, `502` |
