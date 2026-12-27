"""Authenticated cart and order endpoints."""

from collections.abc import AsyncIterator
from time import monotonic
from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.responses import StreamingResponse

from app.api.deps import CallerDep, TokenDep
from app.core.errors import AppError, ErrorCode
from app.db.engine import get_session_factory
from app.schemas.commerce import (
    AddItem,
    CancelRequest,
    CartValidation,
    CartView,
    OrderList,
    OrderView,
    PlaceRequest,
    PreviewRequest,
    PreviewView,
    SetQuantity,
)
from app.services.cart import CartService
from app.services.confirmation import ConfirmationService
from app.services.orders import OrderService

router = APIRouter(prefix="/api", tags=["commerce"])


def carts(request: Request) -> CartService:
    return CartService(
        get_session_factory(request.app.state.settings),
        request.app.state.settings,
        request.app.state.commerce_clock,
    )


def confirmations(request: Request) -> ConfirmationService:
    return ConfirmationService(
        get_session_factory(request.app.state.settings),
        request.app.state.settings,
        request.app.state.commerce_clock,
    )


def orders(request: Request) -> OrderService:
    return OrderService(
        get_session_factory(request.app.state.settings),
        request.app.state.settings,
        request.app.state.commerce_clock,
    )


Carts = Annotated[CartService, Depends(carts)]
Confirmations = Annotated[ConfirmationService, Depends(confirmations)]
Orders = Annotated[OrderService, Depends(orders)]
DishId = Annotated[str, Path(pattern=r"^D[0-9]{4}$")]


@router.get("/cart")
async def view_cart(caller: CallerDep, service: Carts) -> CartView:
    return (await service.view(caller)).cart


@router.post("/cart/validate")
async def validate(caller: CallerDep, service: Carts) -> CartValidation:
    return await service.view(caller)


@router.post("/cart/items")
async def add(body: AddItem, caller: CallerDep, service: Carts) -> CartView:
    return await service.apply(caller, body)


@router.put("/cart/items/{dish_id}")
async def edit(dish_id: DishId, body: SetQuantity, caller: CallerDep, service: Carts) -> CartView:
    return await service.apply(
        caller, AddItem(dish_id=dish_id, quantity=body.quantity, mode="set", budget_cap=None)
    )


@router.delete("/cart/items/{dish_id}")
async def remove(dish_id: DishId, caller: CallerDep, service: Carts) -> CartView:
    return await service.apply(
        caller, AddItem(dish_id=dish_id, quantity=0, mode="set", budget_cap=None)
    )


@router.delete("/cart", status_code=204)
async def clear(caller: CallerDep, service: Carts) -> Response:
    await service.clear(caller)
    return Response(status_code=204)


@router.post("/orders/preview")
async def preview(
    caller: CallerDep, service: Confirmations, body: PreviewRequest | None = None
) -> PreviewView:
    return await service.preview(caller, body.budget_cap if body else None)


@router.post("/orders", status_code=201)
async def place(caller: CallerDep, service: Orders, body: PlaceRequest | None = None) -> OrderView:
    return await service.place(
        caller, body.confirmation_id if body else None, body.high_value_ack if body else False
    )


@router.get("/orders")
async def history(
    caller: CallerDep,
    service: Orders,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: UUID | None = None,
) -> OrderList:
    return await service.history(caller, limit, cursor)


@router.get("/orders/{order_id}")
async def track(order_id: str, caller: CallerDep, service: Orders) -> OrderView:
    return await service.track(caller, order_id)


@router.post("/orders/{order_id}/cancel")
async def cancel(
    order_id: str, caller: CallerDep, service: Orders, body: CancelRequest | None = None
) -> OrderView:
    return await service.track(caller, order_id, cancel=True, reason=body.reason if body else None)


@router.get("/orders/{order_id}/events", response_class=StreamingResponse)
async def stream(
    order_id: str,
    caller: CallerDep,
    service: Orders,
    request: Request,
    tokens: TokenDep,
    last_id: Annotated[int | None, Header(alias="Last-Event-ID", ge=0)] = None,
) -> StreamingResponse:
    view, events = await service.updates(caller, order_id)
    streams: dict[str, int] = request.app.state.order_streams
    if streams.get(caller.user_id, 0) >= 5:
        raise AppError(ErrorCode.TOO_MANY_STREAMS)
    streams[caller.user_id] = streams.get(caller.user_id, 0) + 1

    async def generate() -> AsyncIterator[str]:
        current, history = view, events
        cursor = last_id if last_id is not None else history[-1].id - 1
        deadline = monotonic() + 900
        try:
            while monotonic() < deadline and not await request.is_disconnected():
                for event in history:
                    if event.id > cursor:
                        payload = current.model_copy(
                            update={
                                "status": event.to_status,
                                "history": current.history[: event.seq],
                            }
                        )
                        if event.seq < len(history):
                            following = history[event.seq]
                            payload.next_status = following.to_status
                            payload.next_status_at = following.occurred_at
                            payload.cancellable = current.cancellable and event.to_status in (
                                "PLACED",
                                "ACCEPTED",
                            )
                        body = payload.model_dump_json()
                        yield f"id: {event.id}\nevent: order_status\ndata: {body}\n\n"
                        cursor = event.id
                if current.status in ("DELIVERED", "CANCELLED"):
                    yield f"event: done\ndata: {current.model_dump_json()}\n\n"
                    break
                yield f"event: tick\ndata: {current.model_dump_json()}\n\n"
                await anyio.sleep(1)
                try:
                    await tokens.verify(request.headers["authorization"].split()[1])
                    current, history = await service.updates(caller, order_id)
                except AppError:
                    break
        finally:
            streams[caller.user_id] -= 1
            if not streams[caller.user_id]:
                del streams[caller.user_id]

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
