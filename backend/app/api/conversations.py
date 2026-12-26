"""Conversation management endpoints delegating to ConversationService."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_conversation_service, get_current_owner_id, get_db_session
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetail,
    ConversationSummary,
    ConversationUpdate,
)
from app.services.conversation_service import ConversationService, serialize_message

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    service: ConversationService = Depends(get_conversation_service),
) -> list[ConversationSummary]:
    return await service.list_conversations(db, owner_id=owner_id, limit=limit, offset=offset)


@router.post("", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationSummary:
    return await service.create_conversation(db, owner_id=owner_id, title=payload.title)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: str,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationDetail:
    return await service.get_conversation(db, conversation_id, owner_id=owner_id)


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationSummary:
    return await service.rename_conversation(
        db, conversation_id, owner_id=owner_id, title=payload.title
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    service: ConversationService = Depends(get_conversation_service),
) -> Response:
    await service.delete_conversation(db, conversation_id, owner_id=owner_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


__all__ = ["router", "serialize_message"]
