"""Conversation REST and SSE adapters."""

import json
from collections.abc import AsyncIterator
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import CallerDep
from app.core.errors import AppError, ErrorCode
from app.services.conversations import ConversationService

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class TurnRequest(BaseModel):
    text: str | None = Field(default=None, max_length=2000)
    decision: str | None = Field(default=None, pattern="^(approve|decline)$")
    language_hint: str | None = Field(default=None, pattern="^(en|hi|hinglish)$")
    input_mode: str | None = Field(default=None, pattern="^(text|voice)$")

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
    result = await service(request).turn(
        caller, conversation_id, body.text, body.decision, body.language_hint, body.input_mode
    )

    async def stream() -> AsyncIterator[str]:
        yield 'event: progress\ndata: {"node":"graph","label":"Preparing your request"}\n\n'
        for call in result.get("tool_calls", []):
            payload = {
                "call_id": call.get("call_id", "unknown"),
                "tool": call.get("tool", "unknown"),
                "arguments": call.get("arguments", {}),
            }
            yield f"event: tool_call\ndata: {json.dumps(payload)}\n\n"
        message = json.dumps({"text": result.get("assistant_message", "")})
        if result.get("assistant_message"):
            yield f"event: token\ndata: {message}\n\n"
        if result.get("cards"):
            yield f"event: cards\ndata: {json.dumps({'cards': result['cards']})}\n\n"
        if result.get("__interrupt__"):
            interrupt_value = result["__interrupt__"][0].value
            interrupt = json.dumps(interrupt_value)
            yield f"event: interrupt\ndata: {interrupt}\n\n"
        if result.get("gate"):
            interrupt = json.dumps({"kind": "approval", "preview": result.get("preview_card")})
            yield f"event: interrupt\ndata: {interrupt}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")
