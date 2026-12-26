"""Group-order REST endpoints."""

import json
from collections.abc import AsyncIterator
from time import monotonic
from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Header, Path, Request
from fastapi.responses import StreamingResponse

from app.api.deps import CallerDep, client_ip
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
    request.app.state.rate_limiter.check([(f"group_join:ip:{client_ip(request)}", 20)])
    return await service(request).join(token, body)


@router.post("/g/{token}/items", status_code=204)
async def add_item(
    token: Token,
    body: GroupItemChange,
    request: Request,
    participant_secret: Annotated[str | None, Header(alias="X-Participant-Secret")] = None,
) -> None:
    if not participant_secret:
        raise AppError(ErrorCode.NOT_FOUND)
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
    await group_service.public_status(token)
    streams: dict[str, int] = request.app.state.order_streams
    key = "group:" + token
    if streams.get(key, 0) >= 5:
        raise AppError(ErrorCode.TOO_MANY_STREAMS)
    streams[key] = streams.get(key, 0) + 1
    journal: dict[str, list[tuple[int, str, dict[str, object]]]] = request.app.state.group_events
    history = journal.setdefault(token, [])
    last_id = request.headers.get("last-event-id")

    async def generate() -> AsyncIterator[str]:
        last = json.dumps(history[-1][2], sort_keys=True) if history else None
        cursor = int(last_id) if last_id and last_id.isdigit() else 0
        deadline = monotonic() + 900
        try:
            while monotonic() < deadline and not await request.is_disconnected():
                try:
                    payload = await group_service.public_status(token)
                except AppError:
                    break
                fingerprint = json.dumps(payload, sort_keys=True)
                if fingerprint != last:
                    sequence = history[-1][0] + 1 if history else 1
                    event_name = (
                        "group_ordered" if payload["status"] == "ORDERED" else "group_updated"
                    )
                    history.append((sequence, event_name, payload))
                    del history[:-100]
                    last = fingerprint
                for sequence, event_name, event_payload in history:
                    if sequence > cursor:
                        body = json.dumps(event_payload)
                        yield f"id: {sequence}\nevent: {event_name}\ndata: {body}\n\n"
                        cursor = sequence
                if (
                    payload["status"] in {"CANCELLED", "EXPIRED"}
                    or payload["order_status"] == "DELIVERED"
                ):
                    yield f"event: done\ndata: {json.dumps(payload)}\n\n"
                    break
                yield f"event: tick\ndata: {json.dumps(payload)}\n\n"
                await anyio.sleep(2)
        finally:
            streams[key] -= 1
            if not streams[key]:
                del streams[key]

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/g/{token}/menu")
async def guest_menu(token: Token, request: Request) -> dict[str, object]:
    return await service(request).public_menu(token)
