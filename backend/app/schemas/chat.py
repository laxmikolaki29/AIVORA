"""Chat request and response DTO schemas."""

from pydantic import BaseModel, Field, field_validator

from app.schemas.conversation import Citation, MessageResponse


class ChatRequest(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=36)
    message: str = Field(..., min_length=1, max_length=16000)
    use_rag: bool = True
    document_ids: list[str] | None = Field(default=None, max_length=50)
    stream: bool = False

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned

    @field_validator("document_ids")
    @classmethod
    def clean_doc_ids(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [doc_id.strip() for doc_id in value if doc_id and doc_id.strip()]
        return cleaned or None


class ChatResponse(BaseModel):
    conversation_id: str
    conversation_title: str
    user_message: MessageResponse
    assistant_message: MessageResponse
    rag_used: bool
    citations: list[Citation] = Field(default_factory=list)
