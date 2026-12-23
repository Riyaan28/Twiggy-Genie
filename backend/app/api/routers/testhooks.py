"""Opt-in development hooks for deterministic commerce acceptance tests."""

from datetime import datetime, timedelta
from hmac import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import Field, StrictBool, StrictInt

from app.api.deps import CallerDep
from app.core.clock import SystemClock
from app.core.errors import AppError, ErrorCode
from app.db.engine import get_session_factory
from app.db.uow import UnitOfWork
from app.models.catalogue import Dish, Restaurant
from app.schemas.auth import Contract
from app.seed.loader import resolve_dataset_dir, seed_database


class CommerceClock(SystemClock):
    offset = timedelta()

    def now(self) -> datetime:
        return super().now() + self.offset


async def authorized(
    request: Request, caller: CallerDep, key: Annotated[str, Header(alias="X-Test-Hook-Key")] = ""
) -> None:
    settings = request.app.state.settings
    if (
        settings.is_production
        or not settings.enable_test_hooks
        or not settings.test_hook_key
        or not compare_digest(key.encode(), settings.test_hook_key.encode())
    ):
        raise AppError(ErrorCode.NOT_FOUND)


router = APIRouter(
    prefix="/api/test-hooks", dependencies=[Depends(authorized)], tags=["test hooks"]
)


class OpenBody(Contract):
    is_open: StrictBool


class PriceBody(Contract):
    price: StrictInt = Field(ge=1, le=1000000)


class ClockBody(Contract):
    offset_seconds: StrictInt = Field(ge=0, le=31536000)


@router.post("/restaurants/{rid}/open", status_code=204)
async def open_restaurant(rid: str, body: OpenBody, request: Request) -> Response:
    async with UnitOfWork(get_session_factory(request.app.state.settings)) as uow:
        restaurant = await uow.session.get(Restaurant, rid)
        if restaurant is None:
            raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
        restaurant.is_open = body.is_open
    return Response(status_code=204)


@router.post("/dishes/{dish_id}/price", status_code=204)
async def change_price(dish_id: str, body: PriceBody, request: Request) -> Response:
    async with UnitOfWork(get_session_factory(request.app.state.settings)) as uow:
        dish = await uow.session.get(Dish, dish_id)
        if dish is None:
            raise AppError(ErrorCode.DISH_NOT_FOUND)
        dish.price = body.price
    return Response(status_code=204)


@router.post("/clock", status_code=204)
async def advance(body: ClockBody, request: Request) -> Response:
    request.app.state.commerce_clock.offset += timedelta(seconds=body.offset_seconds)
    return Response(status_code=204)


@router.post("/reset", status_code=204)
async def reset(request: Request) -> Response:
    settings = request.app.state.settings
    async with UnitOfWork(get_session_factory(settings)) as uow:
        await seed_database(uow.session, resolve_dataset_dir(settings.dataset_dir))
    request.app.state.commerce_clock.offset = timedelta()
    return Response(status_code=204)
