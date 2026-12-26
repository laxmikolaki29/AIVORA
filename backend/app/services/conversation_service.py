"""Dedicated conversation management service enforcing owner and thread isolation."""

import json
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.conversation import Conversation, Message
from app.schemas.conversation import (
    Citation,
    ConversationDetail,
    ConversationSummary,
    MessageResponse,
)


def auto_conversation_title(message: str) -> str:
    cleaned = " ".join(message.strip().split())
    if len(cleaned) <= 60:
        return cleaned
    return f"{cleaned[:57].rstrip()}..."


def serialize_message(message: Message) -> MessageResponse:
    try:
        raw_citations = json.loads(message.citations_json or "[]")
        citations = [Citation.model_validate(item) for item in raw_citations]
    except Exception:
        citations = []
    return MessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,  # type: ignore[arg-type]
        content=message.content,
        rag_used=message.rag_used,
        citations=citations,
        model_used=message.model_used,
        created_at=message.created_at,
    )


class ConversationService:
    """Manages conversations and messages strictly isolated by owner_id and conversation_id."""

    async def _require_owned_conversation(
        self,
        db: AsyncSession,
        conversation_id: str,
        *,
        owner_id: str,
        include_messages: bool = False,
    ) -> Conversation:
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        if include_messages:
            stmt = stmt.options(selectinload(Conversation.messages))
        conversation = (await db.execute(stmt)).scalar_one_or_none()
        if conversation is None:
            raise NotFoundError(
                f"Conversation '{conversation_id}' not found.",
                code="conversation_not_found",
            )
        if conversation.owner_id != owner_id:
            raise ForbiddenError(
                "You do not have permission to access this conversation.",
                code="conversation_forbidden",
            )
        return conversation

    async def list_conversations(
        self,
        db: AsyncSession,
        *,
        owner_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ConversationSummary]:
        stmt = (
            select(Conversation, func.count(Message.id).label("message_count"))
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .where(Conversation.owner_id == owner_id)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await db.execute(stmt)).all()
        return [
            ConversationSummary(
                id=conv.id,
                title=conv.title,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
                message_count=int(count),
            )
            for conv, count in rows
        ]

    async def create_conversation(
        self,
        db: AsyncSession,
        *,
        owner_id: str,
        title: str | None = None,
    ) -> ConversationSummary:
        conversation = Conversation(owner_id=owner_id, title=title or "New Chat")
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
        return ConversationSummary(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            message_count=0,
        )

    async def get_conversation(
        self,
        db: AsyncSession,
        conversation_id: str,
        *,
        owner_id: str,
    ) -> ConversationDetail:
        conversation = await self._require_owned_conversation(
            db, conversation_id, owner_id=owner_id, include_messages=True
        )
        return ConversationDetail(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            messages=[serialize_message(msg) for msg in conversation.messages],
        )

    async def rename_conversation(
        self,
        db: AsyncSession,
        conversation_id: str,
        *,
        owner_id: str,
        title: str,
    ) -> ConversationSummary:
        conversation = await self._require_owned_conversation(
            db, conversation_id, owner_id=owner_id
        )
        conversation.title = title
        conversation.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(conversation)
        count = (
            await db.execute(
                select(func.count(Message.id)).where(Message.conversation_id == conversation.id)
            )
        ).scalar_one()
        return ConversationSummary(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            message_count=int(count),
        )

    async def delete_conversation(
        self,
        db: AsyncSession,
        conversation_id: str,
        *,
        owner_id: str,
    ) -> None:
        conversation = await self._require_owned_conversation(
            db, conversation_id, owner_id=owner_id
        )
        await db.delete(conversation)
        await db.commit()

    async def get_or_create_for_chat(
        self,
        db: AsyncSession,
        *,
        owner_id: str,
        conversation_id: str | None,
        first_message: str,
    ) -> Conversation:
        if conversation_id:
            return await self._require_owned_conversation(db, conversation_id, owner_id=owner_id)
        conversation = Conversation(
            owner_id=owner_id,
            title=auto_conversation_title(first_message),
        )
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
        return conversation

    async def add_message(
        self,
        db: AsyncSession,
        *,
        conversation_id: str,
        owner_id: str,
        role: str,
        content: str,
        rag_used: bool = False,
        citations: list[Citation] | None = None,
        model_used: str | None = None,
    ) -> Message:
        conversation = await self._require_owned_conversation(
            db, conversation_id, owner_id=owner_id
        )
        message = Message(
            conversation_id=conversation.id,
            role=role,
            content=content,
            rag_used=rag_used,
            citations_json=json.dumps(
                [c.model_dump() for c in (citations or [])], ensure_ascii=False
            ),
            model_used=model_used,
        )
        db.add(message)
        if role == "user" and conversation.title == "New Chat":
            conversation.title = auto_conversation_title(content)
        conversation.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(message)
        return message

    async def get_conversation_history(
        self,
        db: AsyncSession,
        conversation_id: str,
        *,
        owner_id: str,
    ) -> list[Message]:
        """Return messages strictly belonging to conversation_id AND owner_id."""
        conversation = await self._require_owned_conversation(
            db, conversation_id, owner_id=owner_id
        )
        result = await db.execute(
            select(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(
                Message.conversation_id == conversation.id,
                Conversation.owner_id == owner_id,
            )
            .order_by(Message.created_at.asc())
        )
        return list(result.scalars().all())
