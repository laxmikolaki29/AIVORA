"""Dedicated Supabase PostgreSQL + pgvector service (sole vector DB for AIVORA).

Security & storage rules:
- Connects exclusively from the backend via SUPABASE_DB_URL (parameterized SQL).
- Validates pgvector extension, table existence, and exact vector(1536) column dimension.
- Enforces owner_id and namespace filtering on every query, verify, and deletion.
- NEVER exposes SUPABASE_SERVICE_ROLE_KEY or SUPABASE_DB_URL to frontend code or logs.
- NEVER stores fake page_number values for formats without pages (TXT, MD, DOCX).
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import psycopg

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, ExternalServiceError

logger = logging.getLogger(__name__)

UPSERT_BATCH_SIZE = 100
_SAFE_TABLE_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


@dataclass(slots=True)
class RetrievedChunk:
    vector_id: str
    chunk_id: str
    document_id: str
    document_name: str
    owner_id: str
    file_type: str
    chunk_index: int
    page_number: int | None
    score: float
    text: str

    @property
    def filename(self) -> str:
        """Backward-compatible alias for document_name."""
        return self.document_name


def make_chunk_id(document_id: str, chunk_index: int) -> str:
    """Build deterministic chunk identifier used as primary key chunk_id."""
    return f"{document_id}::chunk::{chunk_index}"


def format_pgvector(values: list[float]) -> str:
    """Serialize float vector into pgvector literal '[v1,v2,...]'."""
    return "[" + ",".join(f"{float(v):.8f}" for v in values) + "]"


def build_chunk_record(
    *,
    document_id: str,
    document_name: str,
    owner_id: str,
    file_type: str,
    chunk_index: int,
    text: str,
    embedding: list[float],
    expected_dimension: int,
    uploaded_at: str,
    namespace: str = "default",
    page_number: int | None = None,
) -> dict[str, Any]:
    """Build a canonical Supabase pgvector chunk record with strict dimension validation."""
    if len(embedding) != expected_dimension:
        raise ConfigurationError(
            f"Embedding dimension mismatch: expected {expected_dimension}, "
            f"received {len(embedding)}. "
            "Check GEMINI_EMBEDDING_DIMENSIONS and Supabase vector column dimension.",
            code="supabase_dimension_mismatch",
        )

    chunk_id = make_chunk_id(document_id, chunk_index)
    metadata: dict[str, Any] = {
        "document_id": document_id,
        "document_name": document_name,
        "chunk_id": chunk_id,
        "owner_id": owner_id,
        "file_type": file_type,
        "chunk_index": chunk_index,
        "uploaded_at": uploaded_at,
    }
    if page_number is not None:
        metadata["page_number"] = int(page_number)

    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "owner_id": owner_id,
        "namespace": namespace,
        "document_name": document_name,
        "file_type": file_type,
        "chunk_index": chunk_index,
        "page_number": int(page_number) if page_number is not None else None,
        "content": text,
        "metadata": metadata,
        "embedding": embedding,
        "uploaded_at": uploaded_at,
    }


class SupabaseVectorService:
    """Encapsulates Supabase PostgreSQL + pgvector validation, upsert, search, and deletion."""

    def __init__(self, settings: Settings, db_backend: Any | None = None) -> None:
        self._settings = settings
        # Optional injectable backend strictly for offline unit tests (never used in prod)
        self._db_backend = db_backend
        self._verified = False

    def _require_table_name(self) -> str:
        table = self._settings.supabase_vector_table.strip() or "document_chunks"
        if not _SAFE_TABLE_RE.match(table):
            raise ConfigurationError(
                f"Invalid SUPABASE_VECTOR_TABLE identifier: '{table}'.",
                code="supabase_invalid_table",
            )
        return table

    def _require_db_url(self) -> str:
        if not self._settings.supabase_db_url_value:
            raise ConfigurationError(
                "SUPABASE_DB_URL is not configured in backend/.env.",
                code="supabase_not_configured",
            )
        return self._settings.supabase_db_url_value

    def _validate_vector_dimension(self, vector: list[float]) -> None:
        expected_dim = self._settings.gemini_embedding_dimensions
        if len(vector) != expected_dim:
            raise ConfigurationError(
                f"Vector dimension mismatch: expected {expected_dim}, received {len(vector)}. "
                "Ensure GEMINI_EMBEDDING_DIMENSIONS matches the Supabase pgvector column dimension.",
                code="supabase_dimension_mismatch",
            )

    def _open_conn_sync(self) -> psycopg.Connection:
        db_url = self._require_db_url()
        try:
            return psycopg.connect(db_url, connect_timeout=10)
        except Exception as exc:
            logger.error("Supabase PostgreSQL connection error: %s", type(exc).__name__)
            raise ExternalServiceError(
                "Failed to connect to Supabase PostgreSQL. Verify SUPABASE_DB_URL and network access.",
                code="supabase_connection_error",
            ) from exc

    def _validate_schema_sync(self) -> dict[str, Any]:
        table = self._require_table_name()
        expected_dim = self._settings.gemini_embedding_dimensions

        if self._db_backend is not None:
            info = self._db_backend.validate_schema(table=table, expected_dimension=expected_dim)
            if not info.get("pgvector_enabled", False):
                raise ConfigurationError(
                    "pgvector extension is not enabled in Supabase. Run backend/sql/001_init_pgvector.sql.",
                    code="pgvector_missing",
                )
            if not info.get("table_exists", False):
                raise ConfigurationError(
                    f"Table 'public.{table}' does not exist. Run backend/sql/001_init_pgvector.sql.",
                    code="supabase_table_missing",
                )
            actual_dim = info.get("dimension")
            if actual_dim is not None and int(actual_dim) != expected_dim:
                raise ConfigurationError(
                    f"Supabase table '{table}' embedding column has dimension {actual_dim}, "
                    f"which does not match GEMINI_EMBEDDING_DIMENSIONS ({expected_dim}).",
                    code="supabase_dimension_mismatch",
                )
            self._verified = True
            return {
                "connected": True,
                "table": table,
                "pgvector_enabled": True,
                "dimension": int(actual_dim) if actual_dim is not None else expected_dim,
                "expected_dimension": expected_dim,
                "dimension_matches": True,
                "namespace": self._settings.supabase_namespace,
            }

        with self._open_conn_sync() as conn, conn.cursor() as cur:
            cur.execute("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            pgvector_enabled = bool(cur.fetchone()[0])
            if not pgvector_enabled:
                raise ConfigurationError(
                    "pgvector extension is not enabled in Supabase. "
                    "Run backend/sql/001_init_pgvector.sql in the Supabase SQL Editor.",
                    code="pgvector_missing",
                )

            cur.execute(
                """
                SELECT a.atttypmod
                FROM pg_attribute a
                JOIN pg_class c ON a.attrelid = c.oid
                JOIN pg_namespace n ON c.relnamespace = n.oid
                WHERE n.nspname = 'public'
                  AND c.relname = %s
                  AND a.attname = 'embedding'
                  AND NOT a.attisdropped
                """,
                (table,),
            )
            row = cur.fetchone()
            if row is None:
                raise ConfigurationError(
                    f"Table 'public.{table}' (with 'embedding' column) does not exist in Supabase. "
                    "Run backend/sql/001_init_pgvector.sql in the Supabase SQL Editor.",
                    code="supabase_table_missing",
                )

            actual_dim = int(row[0]) if row[0] and row[0] > 0 else None
            if actual_dim is not None and actual_dim != expected_dim:
                raise ConfigurationError(
                    f"Supabase column 'public.{table}.embedding' has dimension {actual_dim}, "
                    f"which does not match GEMINI_EMBEDDING_DIMENSIONS ({expected_dim}).",
                    code="supabase_dimension_mismatch",
                )

        self._verified = True
        return {
            "connected": True,
            "table": table,
            "pgvector_enabled": True,
            "dimension": actual_dim,
            "expected_dimension": expected_dim,
            "dimension_matches": actual_dim == expected_dim if actual_dim is not None else False,
            "namespace": self._settings.supabase_namespace,
        }

    async def validate_index(self) -> dict[str, Any]:
        """Verify Supabase connection, pgvector extension, table, and embedding dimension."""
        try:
            return await asyncio.to_thread(self._validate_schema_sync)
        except (ConfigurationError, ExternalServiceError):
            raise
        except Exception as exc:
            logger.error("Supabase validation error: %s", type(exc).__name__)
            raise ExternalServiceError(
                f"Supabase validation failed: {exc}",
                code="supabase_validation_error",
            ) from exc

    def build_vector(
        self,
        *,
        document_id: str,
        document_name: str,
        owner_id: str,
        file_type: str,
        chunk_index: int,
        text: str,
        embedding: list[float],
        uploaded_at: str,
        namespace: str | None = None,
        page_number: int | None = None,
    ) -> dict[str, Any]:
        """Build a canonical pgvector chunk record using configured embedding dimensions."""
        return build_chunk_record(
            document_id=document_id,
            document_name=document_name,
            owner_id=owner_id,
            file_type=file_type,
            chunk_index=chunk_index,
            text=text,
            embedding=embedding,
            expected_dimension=self._settings.gemini_embedding_dimensions,
            uploaded_at=uploaded_at,
            namespace=namespace or self._settings.supabase_namespace,
            page_number=page_number,
        )

    async def upsert_vectors(
        self,
        records: list[dict[str, Any]],
        namespace: str | None = None,
    ) -> int:
        """Validate dimensions and upsert chunk records transactionally into Supabase pgvector."""
        if not records:
            return 0
        for rec in records:
            self._validate_vector_dimension(rec.get("embedding", []))

        table = self._require_table_name()
        target_ns = namespace or self._settings.supabase_namespace

        def _upsert() -> int:
            if not self._verified:
                self._validate_schema_sync()

            if self._db_backend is not None:
                return int(self._db_backend.upsert(records, namespace=target_ns))

            sql = f"""
                INSERT INTO public.{table} (
                    chunk_id, document_id, owner_id, namespace, document_name,
                    file_type, chunk_index, page_number, content, metadata,
                    embedding, uploaded_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector, %s)
                ON CONFLICT (chunk_id) DO UPDATE SET
                    document_id = EXCLUDED.document_id,
                    owner_id = EXCLUDED.owner_id,
                    namespace = EXCLUDED.namespace,
                    document_name = EXCLUDED.document_name,
                    file_type = EXCLUDED.file_type,
                    chunk_index = EXCLUDED.chunk_index,
                    page_number = EXCLUDED.page_number,
                    content = EXCLUDED.content,
                    metadata = EXCLUDED.metadata,
                    embedding = EXCLUDED.embedding,
                    uploaded_at = EXCLUDED.uploaded_at
            """
            total = 0
            with self._open_conn_sync() as conn:
                with conn.cursor() as cur:
                    for start in range(0, len(records), UPSERT_BATCH_SIZE):
                        batch = records[start : start + UPSERT_BATCH_SIZE]
                        params = [
                            (
                                r["chunk_id"],
                                r["document_id"],
                                r["owner_id"],
                                target_ns,
                                r["document_name"],
                                r["file_type"],
                                r["chunk_index"],
                                r.get("page_number"),
                                r["content"],
                                json.dumps(r.get("metadata", {})),
                                format_pgvector(r["embedding"]),
                                r["uploaded_at"],
                            )
                            for r in batch
                        ]
                        cur.executemany(sql, params)
                        total += len(batch)
                conn.commit()
            return total

        try:
            return await asyncio.to_thread(_upsert)
        except (ConfigurationError, ExternalServiceError):
            raise
        except Exception as exc:
            logger.error("Supabase upsert error: %s", type(exc).__name__)
            raise ExternalServiceError(
                f"Supabase vector upsert failed: {exc}",
                code="supabase_upsert_error",
            ) from exc

    async def verify_indexed(
        self,
        document_id: str,
        *,
        owner_id: str,
        expected_count: int,
        namespace: str | None = None,
    ) -> bool:
        """Confirm exact stored chunk count in Supabase before marking a document INDEXED."""
        if expected_count <= 0:
            return False
        table = self._require_table_name()
        target_ns = namespace or self._settings.supabase_namespace

        def _count() -> int:
            if not self._verified:
                self._validate_schema_sync()
            if self._db_backend is not None:
                return int(
                    self._db_backend.count_document_chunks(
                        document_id=document_id,
                        owner_id=owner_id,
                        namespace=target_ns,
                    )
                )
            with self._open_conn_sync() as conn, conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM public.{table}
                    WHERE document_id = %s AND owner_id = %s AND namespace = %s
                    """,
                    (document_id, owner_id, target_ns),
                )
                return int(cur.fetchone()[0])

        try:
            return (await asyncio.to_thread(_count)) == expected_count
        except (ConfigurationError, ExternalServiceError):
            raise
        except Exception as exc:
            logger.error("Supabase verify error: %s", type(exc).__name__)
            raise ExternalServiceError(
                f"Supabase indexing verification failed: {exc}",
                code="supabase_verify_error",
            ) from exc

    async def query_similar(
        self,
        query_vector: list[float],
        *,
        owner_id: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        document_ids: list[str] | None = None,
        namespace: str | None = None,
    ) -> list[RetrievedChunk]:
        """Execute cosine similarity search strictly scoped to owner_id and namespace."""
        self._validate_vector_dimension(query_vector)
        table = self._require_table_name()
        target_ns = namespace or self._settings.supabase_namespace
        limit = top_k if top_k is not None else self._settings.rag_top_k
        min_score = (
            score_threshold if score_threshold is not None else self._settings.rag_score_threshold
        )

        def _query() -> list[RetrievedChunk]:
            if not self._verified:
                self._validate_schema_sync()

            if self._db_backend is not None:
                raw_matches = self._db_backend.query_similar(
                    query_vector=query_vector,
                    owner_id=owner_id,
                    namespace=target_ns,
                    document_ids=document_ids,
                    top_k=limit,
                    score_threshold=min_score,
                )
                return [
                    m
                    for m in raw_matches
                    if m.owner_id == owner_id and m.score >= min_score
                ]

            vec_literal = format_pgvector(query_vector)
            where_clauses = ["owner_id = %s", "namespace = %s"]
            filter_params: list[Any] = [owner_id, target_ns]
            if document_ids:
                where_clauses.append("document_id = ANY(%s)")
                filter_params.append(document_ids)
            where_sql = " AND ".join(where_clauses)

            sql = f"""
                SELECT
                    chunk_id,
                    document_id,
                    document_name,
                    owner_id,
                    file_type,
                    chunk_index,
                    page_number,
                    content,
                    1 - (embedding <=> %s::vector) AS score
                FROM public.{table}
                WHERE {where_sql}
                  AND (1 - (embedding <=> %s::vector)) >= %s
                ORDER BY embedding <=> %s::vector ASC
                LIMIT %s
            """
            params = [vec_literal, *filter_params, vec_literal, min_score, vec_literal, limit]

            results: list[RetrievedChunk] = []
            with self._open_conn_sync() as conn, conn.cursor() as cur:
                cur.execute(sql, params)
                for row in cur.fetchall():
                    chunk_id, doc_id, doc_name, row_owner, ftype, cidx, pnum, content, score = row
                    if str(row_owner) != owner_id:
                        continue
                    score_f = round(float(score or 0.0), 4)
                    if score_f < min_score:
                        continue
                    results.append(
                        RetrievedChunk(
                            vector_id=str(chunk_id),
                            chunk_id=str(chunk_id),
                            document_id=str(doc_id),
                            document_name=str(doc_name),
                            owner_id=str(row_owner),
                            file_type=str(ftype),
                            chunk_index=int(cidx),
                            page_number=int(pnum) if pnum is not None else None,
                            score=score_f,
                            text=str(content),
                        )
                    )
            return results

        try:
            return await asyncio.to_thread(_query)
        except (ConfigurationError, ExternalServiceError):
            raise
        except Exception as exc:
            logger.error("Supabase query error: %s", type(exc).__name__)
            raise ExternalServiceError(
                f"Supabase similarity search failed: {exc}",
                code="supabase_query_error",
            ) from exc

    async def delete_by_document_id(
        self,
        document_id: str,
        *,
        owner_id: str,
        namespace: str | None = None,
    ) -> int:
        """Delete all chunks/vectors belonging to document_id owned by owner_id."""
        table = self._require_table_name()
        target_ns = namespace or self._settings.supabase_namespace

        def _delete() -> int:
            if not self._verified:
                self._validate_schema_sync()
            if self._db_backend is not None:
                return int(
                    self._db_backend.delete_by_document_id(
                        document_id=document_id,
                        owner_id=owner_id,
                        namespace=target_ns,
                    )
                )
            with self._open_conn_sync() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        DELETE FROM public.{table}
                        WHERE document_id = %s AND owner_id = %s AND namespace = %s
                        """,
                        (document_id, owner_id, target_ns),
                    )
                    deleted_count = int(cur.rowcount or 0)
                conn.commit()
            return deleted_count

        try:
            return await asyncio.to_thread(_delete)
        except (ConfigurationError, ExternalServiceError):
            raise
        except Exception as exc:
            logger.error("Supabase delete error: %s", type(exc).__name__)
            raise ExternalServiceError(
                f"Supabase vector deletion failed: {exc}",
                code="supabase_delete_error",
            ) from exc
