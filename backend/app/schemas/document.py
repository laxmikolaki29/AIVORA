"""Document DTO schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    chunk_count: int
    page_count: int | None = None
    error_message: str | None = None
    vector_namespace: str
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    total: int


class DocumentDeleteResponse(BaseModel):
    id: str
    deleted: bool
    vectors_deleted: bool
