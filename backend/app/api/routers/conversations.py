"""Conversation REST and SSE adapters."""

import json
from collections.abc import AsyncIterator
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import Field

from app.api.deps import CallerDep
from app.core.errors import AppError, ErrorCode
from app.schemas.auth import Contract
from app.services.conversations import ConversationService

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConversationCreate(Contract):
    title: str | None = Field(default=None, max_length=120)


class TurnRequest(Contract):
    text: str | None = Field(default=None, max_length=2000)
    decision: str | None = Field(default=None, pattern="^(approve|decline)$")
    language_hint: str | None = Field(default=None, pattern="^(en|hi|hinglish)$")
    input_mode: str | None = Field(default=None, pattern="^(text|voice)$")
    transcript_confidence: float | None = Field(default=None, ge=0, le=1)

    @property
    def valid_input(self) -> bool:
        return (self.text is None) != (self.decision is None)


def service(request: Request) -> ConversationService:
    return cast(ConversationService, request.app.state.conversation_service)


@router.post("", status_code=201)
async def create(body: ConversationCreate, caller: CallerDep, request: Request) -> dict[str, Any]:
    row = await service(request).create(caller, body.title)
    return {"id": str(row.id), "created_at": row.created_at}


@router.get("/{conversation_id}")
async def get(conversation_id: UUID, caller: CallerDep, request: Request) -> dict[str, Any]:
    row = await service(request).get(caller, conversation_id)
    return {
        "id": str(row.id),
        "title": row.title,
        "last_turn": row.last_turn,
        "gate_pending": row.gate_pending,
        "pending_preview": await service(request).pending_preview(caller, conversation_id)
        if row.gate_pending
        else None,
    }


@router.get("/{conversation_id}/messages")
async def history(
    conversation_id: UUID, caller: CallerDep, request: Request
) -> list[dict[str, Any]]:
    return [
        {"id": m.id, "turn": m.turn, "role": m.role, "content": m.content, "meta": m.meta}
        for m in await service(request).messages(caller, conversation_id)
    ]


@router.post("/{conversation_id}/turns")
async def turn(
    conversation_id: UUID, body: TurnRequest, caller: CallerDep, request: Request
) -> StreamingResponse:
    if not body.valid_input:
        raise AppError(ErrorCode.VALIDATION_ERROR)
    request.app.state.rate_limiter.check([(f"turn:user:{caller.user_id}", 30)])
    await service(request).get(caller, conversation_id)
    streams: dict[str, int] = request.app.state.order_streams
    if streams.get(caller.user_id, 0) >= 5:
        raise AppError(ErrorCode.TOO_MANY_STREAMS)
    streams[caller.user_id] = streams.get(caller.user_id, 0) + 1

    async def stream() -> AsyncIterator[str]:
        try:
            async for name, payload in service(request).stream_turn(
                caller,
                conversation_id,
                body.text,
                body.decision,
                body.language_hint,
                body.input_mode,
                body.transcript_confidence,
            ):
                if await request.is_disconnected():
                    break
                yield f"event: {name}\ndata: {json.dumps(payload)}\n\n"
        except AppError as error:
            payload = {"code": error.code.value, "message": error.message_en}
            yield f"event: error\ndata: {json.dumps(payload)}\n\n"
        finally:
            streams[caller.user_id] -= 1
            if not streams[caller.user_id]:
                del streams[caller.user_id]

    return StreamingResponse(stream(), media_type="text/event-stream")
