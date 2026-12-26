"""Document management endpoints enforcing owner-scoped validation, upload, listing, and deletion."""

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_owner_id, get_db_session, get_document_service
from app.schemas.document import DocumentDeleteResponse, DocumentListResponse, DocumentResponse
from app.services.document_service import DocumentService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    doc_service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    document = await doc_service.upload_and_index(db, file, owner_id=owner_id)
    return DocumentResponse.model_validate(document)


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    status_filter: str | None = Query(default=None, alias="status"),
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    doc_service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    documents = await doc_service.list_documents(db, owner_id=owner_id, status_filter=status_filter)
    return DocumentListResponse(
        documents=[DocumentResponse.model_validate(doc) for doc in documents],
        total=len(documents),
    )


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: str,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    doc_service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    document = await doc_service.get_document(db, document_id, owner_id=owner_id)
    return DocumentResponse.model_validate(document)


@router.delete("/{document_id}", response_model=DocumentDeleteResponse)
async def delete_document(
    document_id: str,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    doc_service: DocumentService = Depends(get_document_service),
) -> DocumentDeleteResponse:
    vectors_deleted = await doc_service.delete_document(db, document_id, owner_id=owner_id)
    return DocumentDeleteResponse(
        id=document_id,
        deleted=True,
        vectors_deleted=vectors_deleted,
    )
