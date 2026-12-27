"""Authenticated catalogue endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import CallerDep
from app.db.engine import get_session_factory
from app.schemas.catalogue import (
    DishFilters,
    DishSearchView,
    MenuFilters,
    MenuView,
    RestaurantView,
    SearchFilters,
    SearchView,
)
from app.services.catalogue import CatalogService

router = APIRouter(prefix="/api", tags=["catalogue"])


def catalog_service(request: Request) -> CatalogService:
    settings = request.app.state.settings
    return CatalogService(get_session_factory(settings), settings, request.app.state.commerce_clock)


CatalogDep = Annotated[CatalogService, Depends(catalog_service)]


@router.get("/restaurants")
async def search(
    caller: CallerDep, service: CatalogDep, filters: Annotated[SearchFilters, Query()]
) -> SearchView:
    return await service.search(caller, filters.model_dump(exclude_none=True))


@router.get("/restaurants/{rid}")
async def detail(rid: str, caller: CallerDep, service: CatalogDep) -> RestaurantView:
    return (await service.detail(caller, rid)).restaurant


@router.get("/restaurants/{rid}/menu")
async def menu(
    rid: str, caller: CallerDep, service: CatalogDep, filters: Annotated[MenuFilters, Query()]
) -> MenuView:
    return await service.detail(caller, rid, filters.model_dump(exclude_none=True))


@router.get("/dishes")
async def dishes(
    caller: CallerDep, service: CatalogDep, filters: Annotated[DishFilters, Query()]
) -> DishSearchView:
    return await service.dishes(caller, filters.model_dump(exclude_none=True))
