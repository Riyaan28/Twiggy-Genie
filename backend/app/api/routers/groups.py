"""Group-order REST endpoints."""

import json
from collections.abc import AsyncIterator
from time import monotonic
from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Header, Path, Request
from fastapi.responses import StreamingResponse

from app.api.deps import CallerDep
from app.core.errors import AppError, ErrorCode
from app.db.engine import get_session_factory
from app.schemas.commerce import OrderView, PlaceRequest
from app.schemas.groups import (
    GroupCreate,
    GroupCreateView,
    GroupItemChange,
    GroupJoin,
    GroupJoinView,
    GroupPreviewRequest,
    GroupPreviewView,
    GroupView,
)
from app.services.groups import GroupService

router = APIRouter(prefix="/api", tags=["groups"])
Token = Annotated[str, Path(min_length=40, max_length=100)]


def service(request: Request) -> GroupService:
    return GroupService(get_session_factory(request.app.state.settings), request.app.state.settings)


@router.post("/groups", status_code=201)
async def create(body: GroupCreate, caller: CallerDep, request: Request) -> GroupCreateView:
    return await service(request).create(caller, body)


@router.post("/g/{token}/join")
async def join(token: Token, body: GroupJoin, request: Request) -> GroupJoinView:
    return await service(request).join(token, body)


@router.post("/g/{token}/items", status_code=204)
async def add_item(
    token: Token,
    body: GroupItemChange,
    request: Request,
    participant_secret: Annotated[str | None, Header(alias="X-Participant-Secret")] = None,
) -> None:
    if not participant_secret:
        raise AppError(ErrorCode.UNAUTHENTICATED)
    await service(request).add_item(token, participant_secret, body)


@router.get("/groups/{group_id}")
async def summary(group_id: UUID, caller: CallerDep, request: Request) -> GroupView:
    return await service(request).summary(caller, group_id)


@router.post("/groups/{group_id}/preview")
async def preview(
    group_id: UUID, body: GroupPreviewRequest, caller: CallerDep, request: Request
) -> GroupPreviewView:
    return await service(request).preview(caller, group_id, body)


@router.post("/groups/{group_id}/orders", status_code=201)
async def place(
    group_id: UUID, body: PlaceRequest, caller: CallerDep, request: Request
) -> OrderView:
    if body.confirmation_id is None:
        raise AppError(ErrorCode.CONFIRMATION_REQUIRED)
    return await service(request).place(caller, group_id, body.confirmation_id, body.high_value_ack)


@router.delete("/groups/{group_id}/participants/{participant_id}", status_code=204)
async def remove_participant(
    group_id: UUID, participant_id: UUID, caller: CallerDep, request: Request
) -> None:
    await service(request).remove_participant(caller, group_id, participant_id)


@router.post("/groups/{group_id}/cancel", status_code=204)
async def cancel(group_id: UUID, caller: CallerDep, request: Request) -> None:
    await service(request).cancel(caller, group_id)


@router.get("/g/{token}/events", response_class=StreamingResponse)
async def events(token: Token, request: Request) -> StreamingResponse:
    group_service = service(request)

    async def generate() -> AsyncIterator[str]:
        last: str | None = None
        deadline = monotonic() + 900
        while monotonic() < deadline and not await request.is_disconnected():
            try:
                payload = await group_service.public_status(token)
            except AppError:
                break
            fingerprint = json.dumps(payload, sort_keys=True)
            if fingerprint != last:
                yield f"event: group_status\ndata: {json.dumps(payload)}\n\n"
                last = fingerprint
            if (
                payload["status"] in {"CANCELLED", "EXPIRED"}
                or payload["order_status"] == "DELIVERED"
            ):
                break
            yield ": heartbeat\n\n"
            await anyio.sleep(5)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/g/{token}/menu")
async def guest_menu(token: Token, request: Request) -> dict[str, object]:
    return await service(request).public_menu(token)
