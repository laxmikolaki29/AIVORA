"""Dedicated document processing service coordinating validation, dedupe, indexing, and ownership."""

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    AivoraError,
    BadRequestError,
    ConfigurationError,
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
)
from app.models.document import Document, DocumentStatus
from app.services.chunking_service import ChunkingService
from app.services.embedding_service import EmbeddingService
from app.services.supabase_vector_service import SupabaseVectorService
from app.services.text_extraction_service import ALLOWED_MIME_TYPES, TextExtractionService

logger = logging.getLogger(__name__)


class DocumentService:
    """Orchestrates upload -> validate -> dedupe -> extract -> chunk -> embed -> Supabase -> verify."""

    def __init__(
        self,
        settings: Settings,
        text_extractor: TextExtractionService,
        chunker: ChunkingService,
        embeddings: EmbeddingService,
        vector_store: SupabaseVectorService,
    ) -> None:
        self._settings = settings
        self._extractor = text_extractor
        self._chunker = chunker
        self._embeddings = embeddings
        self._vector_store = vector_store

    def _safe_storage_path(self, stored_filename: str) -> Path:
        upload_dir = self._settings.resolved_upload_dir
        upload_dir.mkdir(parents=True, exist_ok=True)
        resolved = (upload_dir / stored_filename).resolve()
        if upload_dir not in resolved.parents:
            raise BadRequestError("Invalid file path.", code="invalid_file_path")
        return resolved

    async def list_documents(
        self,
        db: AsyncSession,
        *,
        owner_id: str,
        status_filter: str | None = None,
    ) -> list[Document]:
        stmt = select(Document).where(Document.owner_id == owner_id)
        if status_filter:
            valid = {item.value for item in DocumentStatus}
            if status_filter not in valid:
                raise BadRequestError(
                    f"Invalid status filter '{status_filter}'. Allowed: {', '.join(sorted(valid))}.",
                    code="invalid_status_filter",
                )
            stmt = stmt.where(Document.status == status_filter)
        stmt = stmt.order_by(Document.created_at.desc())
        return list((await db.execute(stmt)).scalars().all())

    async def get_document(
        self,
        db: AsyncSession,
        document_id: str,
        *,
        owner_id: str,
    ) -> Document:
        document = (
            await db.execute(select(Document).where(Document.id == document_id))
        ).scalar_one_or_none()
        if document is None:
            raise NotFoundError(
                f"Document '{document_id}' not found.",
                code="document_not_found",
            )
        if document.owner_id != owner_id:
            raise ForbiddenError(
                "You do not have permission to access this document.",
                code="document_forbidden",
            )
        return document

    async def _check_duplicate(
        self,
        db: AsyncSession,
        *,
        owner_id: str,
        content_hash: str,
    ) -> None:
        existing = (
            await db.execute(
                select(Document).where(
                    Document.owner_id == owner_id,
                    Document.content_hash == content_hash,
                    Document.status.in_(
                        [DocumentStatus.INDEXED.value, DocumentStatus.PROCESSING.value]
                    ),
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(
                f"Duplicate document detected: '{existing.filename}' is already {existing.status}.",
                code="duplicate_document",
            )

    async def verify_document_ownership(
        self,
        db: AsyncSession,
        document_ids: list[str],
        *,
        owner_id: str,
    ) -> list[str]:
        """Verify every requested document_id exists and belongs to owner_id."""
        if not document_ids:
            return []
        unique_ids = list(dict.fromkeys(document_ids))
        result = await db.execute(select(Document).where(Document.id.in_(unique_ids)))
        found = {doc.id: doc for doc in result.scalars().all()}
        for doc_id in unique_ids:
            doc = found.get(doc_id)
            if doc is None:
                raise NotFoundError(f"Document '{doc_id}' not found.", code="document_not_found")
            if doc.owner_id != owner_id:
                raise ForbiddenError(
                    "You do not have permission to query one or more requested documents.",
                    code="document_forbidden",
                )
        return unique_ids

    async def upload_and_index(
        self,
        db: AsyncSession,
        upload: UploadFile,
        *,
        owner_id: str,
    ) -> Document:
        original_name = Path(upload.filename or "").name.strip()
        if not original_name:
            raise BadRequestError("A valid filename is required.", code="missing_filename")

        # 1. Validate file extension, MIME hint, signature, and size
        file_type = self._extractor.validate_extension(original_name)
        if upload.content_type and upload.content_type not in ALLOWED_MIME_TYPES:
            logger.warning("Unexpected MIME type '%s' for file '%s'", upload.content_type, original_name)

        content = await upload.read()
        self._extractor.validate_content_signature(content, file_type)
        if len(content) > self._settings.max_upload_bytes:
            raise BadRequestError(
                f"File exceeds the maximum upload size of {self._settings.max_upload_mb} MB.",
                code="file_too_large",
            )

        # 2. Check duplicate before creating records or calling external APIs
        content_hash = hashlib.sha256(content).hexdigest()
        await self._check_duplicate(db, owner_id=owner_id, content_hash=content_hash)

        # 3. Verify AI/vector env configuration before creating records
        missing_rag = self._settings.missing_rag_env_vars
        if missing_rag:
            vars_str = ", ".join(missing_rag)
            raise ConfigurationError(
                f"Document indexing is not configured yet. Add to backend/.env: {vars_str}.",
                code="rag_not_configured",
            )

        doc_id = str(uuid.uuid4())
        stored_filename = f"{doc_id}.{file_type}"
        file_path = self._safe_storage_path(stored_filename)
        file_path.write_bytes(content)

        document = Document(
            id=doc_id,
            owner_id=owner_id,
            filename=original_name,
            stored_filename=stored_filename,
            file_type=file_type,
            file_size_bytes=len(content),
            content_hash=content_hash,
            status=DocumentStatus.PROCESSING.value,
            vector_namespace=self._settings.supabase_namespace,
        )
        db.add(document)
        await db.commit()
        await db.refresh(document)

        vectors_upserted = False
        try:
            # 4. Extract & clean text while preserving page numbers where supported
            parsed = self._extractor.extract(file_path, file_type)
            document.page_count = parsed.page_count

            # 5. Split into chunks (size, overlap, max char cap)
            chunks = self._chunker.chunk(
                parsed.sections,
                chunk_size_tokens=self._settings.chunk_size_tokens,
                chunk_overlap_tokens=self._settings.chunk_overlap_tokens,
                max_chunk_length_chars=self._settings.max_chunk_length_chars,
            )
            if not chunks:
                raise BadRequestError(
                    "No readable text could be extracted from this document.",
                    code="no_text_extracted",
                )

            # 6. Generate embeddings (Gemini)
            vectors_raw = await self._embeddings.embed_texts([c.text for c in chunks])
            if len(vectors_raw) != len(chunks):
                raise ExternalServiceError(
                    f"Embedding count mismatch: expected {len(chunks)}, received {len(vectors_raw)}.",
                    code="embedding_count_mismatch",
                )

            # 7. Store vectors & canonical metadata in Supabase pgvector
            uploaded_at = datetime.now(UTC).isoformat()
            records = [
                self._vector_store.build_vector(
                    document_id=doc_id,
                    document_name=original_name,
                    owner_id=owner_id,
                    file_type=file_type,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    embedding=embedding,
                    uploaded_at=uploaded_at,
                    namespace=document.vector_namespace,
                    page_number=chunk.page_number,
                )
                for chunk, embedding in zip(chunks, vectors_raw, strict=True)
            ]
            upserted_count = await self._vector_store.upsert_vectors(
                records, namespace=document.vector_namespace
            )
            vectors_upserted = upserted_count > 0
            if upserted_count != len(records):
                raise ExternalServiceError(
                    f"Supabase upsert count mismatch: expected {len(records)}, upserted {upserted_count}.",
                    code="supabase_upsert_incomplete",
                )

            # 8. Verify indexing before marking document as INDEXED
            verified = await self._vector_store.verify_indexed(
                doc_id,
                owner_id=owner_id,
                expected_count=len(records),
                namespace=document.vector_namespace,
            )
            if not verified:
                raise ExternalServiceError(
                    "Document vectors could not be verified in Supabase after upsert.",
                    code="supabase_verification_failed",
                )

            # 9. Save final metadata & mark INDEXED only after verification
            document.chunk_count = len(chunks)
            document.status = DocumentStatus.INDEXED.value
            document.error_message = None
            await db.commit()
            await db.refresh(document)
            return document
        except Exception as exc:
            if vectors_upserted:
                try:
                    await self._vector_store.delete_by_document_id(
                        doc_id,
                        owner_id=owner_id,
                        namespace=document.vector_namespace,
                    )
                except Exception:
                    logger.warning("Failed to clean up partial Supabase vectors for %s", doc_id)

            document.status = DocumentStatus.FAILED.value
            document.error_message = exc.message if isinstance(exc, AivoraError) else str(exc)
            await db.commit()
            await db.refresh(document)
            raise

    async def delete_document(
        self,
        db: AsyncSession,
        document_id: str,
        *,
        owner_id: str,
    ) -> bool:
        document = await self.get_document(db, document_id, owner_id=owner_id)
        vectors_deleted = False

        if document.chunk_count > 0 or document.status == DocumentStatus.INDEXED.value:
            await self._vector_store.delete_by_document_id(
                document.id,
                owner_id=owner_id,
                namespace=document.vector_namespace,
            )
            vectors_deleted = True

        file_path = self._safe_storage_path(document.stored_filename)
        if file_path.exists():
            file_path.unlink()

        await db.delete(document)
        await db.commit()
        return vectors_deleted
