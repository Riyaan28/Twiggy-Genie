"""Group-order REST endpoints."""

import json
from collections.abc import AsyncIterator
from time import monotonic
from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Header, Path, Request
from fastapi.responses import StreamingResponse

from app.api.deps import CallerDep, OptionalCallerDep, TokenDep, bearer_token, client_ip
from app.core.errors import AppError, ErrorCode
from app.db.engine import get_session_factory
from app.schemas.commerce import OrderView, PlaceRequest
from app.schemas.groups import (
    GroupAccountJoinView,
    GroupCreate,
    GroupCreateView,
    GroupItemChange,
    GroupJoin,
    GroupJoinView,
    GroupMemberItemChange,
    GroupMembership,
    GroupPreviewRequest,
    GroupPreviewView,
    GroupSharedCart,
    GroupView,
)
from app.services.groups import GroupService

router = APIRouter(prefix="/api", tags=["groups"])
Token = Annotated[str, Path(min_length=40, max_length=100)]


def service(request: Request) -> GroupService:
    return GroupService(
        get_session_factory(request.app.state.settings),
        request.app.state.settings,
        request.app.state.commerce_clock,
    )


def cart_signal(request: Request) -> anyio.Event:
    signal: anyio.Event | None = getattr(request.app.state, "group_cart_signal", None)
    if signal is None:
        signal = anyio.Event()
        request.app.state.group_cart_signal = signal
    return signal


def notify_carts(request: Request) -> None:
    signal = cart_signal(request)
    request.app.state.group_cart_signal = anyio.Event()
    signal.set()


@router.post("/groups", status_code=201)
async def create(body: GroupCreate, caller: CallerDep, request: Request) -> GroupCreateView:
    return await service(request).create(caller, body)


@router.post("/g/{token}/join")
async def join(
    token: Token, body: GroupJoin, caller: OptionalCallerDep, request: Request
) -> GroupJoinView | GroupAccountJoinView:
    request.app.state.rate_limiter.check([(f"group_join:ip:{client_ip(request)}", 20)])
    joined = await service(request).join(token, body, caller)
    notify_carts(request)
    return joined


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
    notify_carts(request)


@router.get("/groups")
async def memberships(caller: CallerDep, request: Request) -> list[GroupMembership]:
    return await service(request).memberships(caller)


@router.get("/groups/{group_id}/shared-cart")
async def shared_cart(group_id: UUID, caller: CallerDep, request: Request) -> GroupSharedCart:
    return await service(request).shared_cart(caller, group_id)


@router.post("/groups/{group_id}/items", status_code=204)
async def change_member_item(
    group_id: UUID, body: GroupMemberItemChange, caller: CallerDep, request: Request
) -> None:
    await service(request).change_member_item(caller, group_id, body)
    notify_carts(request)


@router.get("/groups/{group_id}/shared-cart/events", response_class=StreamingResponse)
async def shared_cart_events(
    group_id: UUID, caller: CallerDep, tokens: TokenDep, request: Request
) -> StreamingResponse:
    group_service = service(request)
    await group_service.shared_cart(caller, group_id)
    raw_token = bearer_token(request)
    streams: dict[str, int] = request.app.state.order_streams
    key = caller.user_id
    if streams.get(key, 0) >= 5:
        raise AppError(ErrorCode.TOO_MANY_STREAMS)
    streams[key] = streams.get(key, 0) + 1

    async def generate() -> AsyncIterator[str]:
        previous: tuple[int, str] | None = None
        deadline = monotonic() + 900
        try:
            while monotonic() < deadline and not await request.is_disconnected():
                signal = cart_signal(request)
                try:
                    await tokens.verify(raw_token)
                    cart = await group_service.shared_cart(caller, group_id)
                except AppError as error:
                    yield f"event: access_lost\ndata: {json.dumps(error.code.value)}\n\n"
                    return
                revision = (cart.version, cart.status)
                if revision != previous:
                    # A full snapshot on reconnect replaces any missed cart revisions.
                    yield (
                        f"id: {cart.version}\nevent: shared_cart\n"
                        f"data: {cart.model_dump_json()}\n\n"
                    )
                    previous = revision
                if cart.status in {"CANCELLED", "EXPIRED", "ORDERED"}:
                    yield "event: done\ndata: {}\n\n"
                    return
                with anyio.move_on_after(2):
                    await signal.wait()
                if not signal.is_set():
                    yield ": keep-alive\n\n"
        finally:
            streams[key] -= 1
            if not streams[key]:
                del streams[key]

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/groups/{group_id}")
async def summary(group_id: UUID, caller: CallerDep, request: Request) -> GroupView:
    return await service(request).summary(caller, group_id)


@router.post("/groups/{group_id}/preview")
async def preview(
    group_id: UUID, body: GroupPreviewRequest, caller: CallerDep, request: Request
) -> GroupPreviewView:
    result = await service(request).preview(caller, group_id, body)
    notify_carts(request)
    return result


@router.post("/groups/{group_id}/orders", status_code=201)
async def place(
    group_id: UUID, body: PlaceRequest, caller: CallerDep, request: Request
) -> OrderView:
    if body.confirmation_id is None:
        raise AppError(ErrorCode.CONFIRMATION_REQUIRED)
    result = await service(request).place(
        caller, group_id, body.confirmation_id, body.high_value_ack
    )
    notify_carts(request)
    return result


@router.delete("/groups/{group_id}/participants/{participant_id}", status_code=204)
async def remove_participant(
    group_id: UUID, participant_id: UUID, caller: CallerDep, request: Request
) -> None:
    await service(request).remove_participant(caller, group_id, participant_id)
    notify_carts(request)


@router.post("/groups/{group_id}/cancel", status_code=204)
async def cancel(group_id: UUID, caller: CallerDep, request: Request) -> None:
    await service(request).cancel(caller, group_id)
    notify_carts(request)


@router.get("/g/{token}/events", response_class=StreamingResponse)
async def events(token: Token, request: Request) -> StreamingResponse:
    group_service = service(request)
    await group_service.public_status(token)
    streams: dict[str, int] = request.app.state.order_streams
    key = "group:" + token
    if streams.get(key, 0) >= 5:
        raise AppError(ErrorCode.TOO_MANY_STREAMS)
    streams[key] = streams.get(key, 0) + 1
    last_id = request.headers.get("last-event-id")

    async def generate() -> AsyncIterator[str]:
        cursor = int(last_id) if last_id and last_id.isdigit() else 0
        deadline = monotonic() + 900
        try:
            while monotonic() < deadline and not await request.is_disconnected():
                try:
                    payload, history = await group_service.replay_events(token, cursor)
                except AppError:
                    break
                for sequence, event_payload in history:
                    status = event_payload["status"]
                    event_name = {
                        "LOCKED": "group_locked",
                        "ORDERED": "group_ordered",
                        "CANCELLED": "group_cancelled",
                    }.get(str(status), "group_updated")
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
async def guest_menu(
    token: Token,
    request: Request,
    participant_secret: Annotated[str | None, Header(alias="X-Participant-Secret")] = None,
) -> dict[str, object]:
    return await service(request).public_menu(token, participant_secret)
