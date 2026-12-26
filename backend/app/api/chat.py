"""Chat endpoints (standard JSON and SSE streaming) enforcing owner and conversation isolation."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_conversation_service,
    get_current_owner_id,
    get_db_session,
    get_document_service,
    get_gemini_service,
    get_rag_service,
    get_settings,
)
from app.core.config import Settings
from app.core.database import get_session_factory
from app.core.exceptions import AivoraError, ConfigurationError
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.conversation_service import ConversationService, serialize_message
from app.services.document_service import DocumentService
from app.services.gemini_service import GeminiService
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _require_chat_configured(settings: Settings) -> None:
    missing = settings.missing_chat_env_vars
    if missing:
        vars_str = ", ".join(missing)
        raise ConfigurationError(
            f"Gemini chat is not configured yet. Add to backend/.env: {vars_str}.",
            code="gemini_not_configured",
        )


async def _persist_partial_if_any(
    *,
    conversation_service: ConversationService,
    conv_id: str,
    owner_id: str,
    parts: list[str],
    citations: list,
    model_used: str | None,
) -> None:
    partial = "".join(parts).strip()
    if not partial:
        return
    try:
        async with get_session_factory()() as stream_db:
            await conversation_service.add_message(
                stream_db,
                conversation_id=conv_id,
                owner_id=owner_id,
                role="assistant",
                content=partial,
                rag_used=bool(citations),
                citations=citations,
                model_used=model_used,
            )
    except Exception:
        logger.debug("Failed to save partial assistant reply after disconnect.")


async def _run_streaming_chat(
    *,
    request: Request,
    payload: ChatRequest,
    owner_id: str,
    db: AsyncSession,
    settings: Settings,
    conversation_service: ConversationService,
    document_service: DocumentService,
    gemini_service: GeminiService,
    rag_service: RAGService,
) -> StreamingResponse:
    _require_chat_configured(settings)

    verified_doc_ids = (
        await document_service.verify_document_ownership(db, payload.document_ids, owner_id=owner_id)
        if payload.document_ids
        else None
    )

    conversation = await conversation_service.get_or_create_for_chat(
        db,
        owner_id=owner_id,
        conversation_id=payload.conversation_id,
        first_message=payload.message,
    )
    user_message = await conversation_service.add_message(
        db,
        conversation_id=conversation.id,
        owner_id=owner_id,
        role="user",
        content=payload.message,
    )
    history = await conversation_service.get_conversation_history(
        db, conversation.id, owner_id=owner_id
    )

    conv_id = conversation.id
    conv_title = conversation.title
    model_used = gemini_service.chat_model_name or None
    user_msg_serialized = serialize_message(user_message).model_dump(mode="json")

    async def event_generator() -> AsyncIterator[str]:
        collected_parts: list[str] = []
        citations: list = []
        completed = False
        try:
            yield _sse_event(
                "meta",
                {
                    "conversation_id": conv_id,
                    "conversation_title": conv_title,
                    "user_message": user_msg_serialized,
                },
            )

            async with get_session_factory()() as stream_db:
                retrieval = await rag_service.retrieve_detailed(
                    stream_db,
                    payload.message,
                    owner_id=owner_id,
                    use_rag=payload.use_rag,
                    document_ids=verified_doc_ids,
                    history=history,
                )
            candidate_citations = retrieval.citations
            retrieval_attempted = payload.use_rag and retrieval.retrieved_count > 0

            instructions = rag_service.build_instructions(
                retrieval.context_text,
                retrieval_attempted=retrieval_attempted,
                sufficient_evidence=retrieval.sufficient_evidence,
            )
            async for delta in rag_service.stream_answer(instructions=instructions, history=history):
                if await request.is_disconnected():
                    logger.info("Client disconnected during streaming for conversation %s", conv_id)
                    break
                collected_parts.append(delta)
                yield _sse_event("token", {"delta": delta})

            full_answer = "".join(collected_parts).strip()
            citations = rag_service.filter_used_citations(full_answer, candidate_citations)
            rag_used = bool(citations)

            if not full_answer:
                return

            if citations:
                yield _sse_event(
                    "citations",
                    {"citations": [c.model_dump() for c in citations]},
                )

            async with get_session_factory()() as stream_db:
                assistant_message = await conversation_service.add_message(
                    stream_db,
                    conversation_id=conv_id,
                    owner_id=owner_id,
                    role="assistant",
                    content=full_answer,
                    rag_used=rag_used,
                    citations=citations,
                    model_used=model_used,
                )
                assistant_payload = serialize_message(assistant_message).model_dump(mode="json")
                completed = True

            yield _sse_event(
                "done",
                {
                    "conversation_id": conv_id,
                    "conversation_title": conv_title,
                    "assistant_message": assistant_payload,
                    "rag_used": rag_used,
                },
            )
        except asyncio.CancelledError:
            logger.info("Streaming task cancelled for conversation %s", conv_id)
            if not completed:
                await _persist_partial_if_any(
                    conversation_service=conversation_service,
                    conv_id=conv_id,
                    owner_id=owner_id,
                    parts=collected_parts,
                    citations=citations,
                    model_used=model_used,
                )
            raise
        except AivoraError as exc:
            yield _sse_event("error", {"code": exc.code, "message": exc.message})
        except Exception:
            logger.exception("Unexpected streaming error for conversation %s", conv_id)
            yield _sse_event(
                "error",
                {"code": "stream_error", "message": "An unexpected error occurred while streaming."},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("", response_model=ChatResponse)
async def chat(
    request: Request,
    payload: ChatRequest,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    conversation_service: ConversationService = Depends(get_conversation_service),
    document_service: DocumentService = Depends(get_document_service),
    gemini_service: GeminiService = Depends(get_gemini_service),
    rag_service: RAGService = Depends(get_rag_service),
):
    if payload.stream:
        return await _run_streaming_chat(
            request=request,
            payload=payload,
            owner_id=owner_id,
            db=db,
            settings=settings,
            conversation_service=conversation_service,
            document_service=document_service,
            gemini_service=gemini_service,
            rag_service=rag_service,
        )

    _require_chat_configured(settings)

    verified_doc_ids = (
        await document_service.verify_document_ownership(db, payload.document_ids, owner_id=owner_id)
        if payload.document_ids
        else None
    )

    conversation = await conversation_service.get_or_create_for_chat(
        db,
        owner_id=owner_id,
        conversation_id=payload.conversation_id,
        first_message=payload.message,
    )
    user_message = await conversation_service.add_message(
        db,
        conversation_id=conversation.id,
        owner_id=owner_id,
        role="user",
        content=payload.message,
    )
    history = await conversation_service.get_conversation_history(
        db, conversation.id, owner_id=owner_id
    )

    retrieval = await rag_service.retrieve_detailed(
        db,
        payload.message,
        owner_id=owner_id,
        use_rag=payload.use_rag,
        document_ids=verified_doc_ids,
        history=history,
    )
    retrieval_attempted = payload.use_rag and retrieval.retrieved_count > 0
    instructions = rag_service.build_instructions(
        retrieval.context_text,
        retrieval_attempted=retrieval_attempted,
        sufficient_evidence=retrieval.sufficient_evidence,
    )
    answer = await rag_service.generate_answer(instructions=instructions, history=history)

    citations = rag_service.filter_used_citations(answer, retrieval.citations)
    rag_used = bool(citations)
    assistant_message = await conversation_service.add_message(
        db,
        conversation_id=conversation.id,
        owner_id=owner_id,
        role="assistant",
        content=answer,
        rag_used=rag_used,
        citations=citations,
        model_used=gemini_service.chat_model_name or None,
    )

    return ChatResponse(
        conversation_id=conversation.id,
        conversation_title=conversation.title,
        user_message=serialize_message(user_message),
        assistant_message=serialize_message(assistant_message),
        rag_used=rag_used,
        citations=citations,
    )


@router.post("/stream")
async def chat_stream(
    request: Request,
    payload: ChatRequest,
    owner_id: str = Depends(get_current_owner_id),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    conversation_service: ConversationService = Depends(get_conversation_service),
    document_service: DocumentService = Depends(get_document_service),
    gemini_service: GeminiService = Depends(get_gemini_service),
    rag_service: RAGService = Depends(get_rag_service),
) -> StreamingResponse:
    return await _run_streaming_chat(
        request=request,
        payload=payload,
        owner_id=owner_id,
        db=db,
        settings=settings,
        conversation_service=conversation_service,
        document_service=document_service,
        gemini_service=gemini_service,
        rag_service=rag_service,
    )
