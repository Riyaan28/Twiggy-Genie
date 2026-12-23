"""Authenticated catalogue endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.deps import CallerDep
from app.core.constants import CUISINES
from app.db.engine import get_session_factory
from app.schemas.catalogue import DishSearchView, MenuView, RestaurantView, SearchView
from app.services.catalogue import CatalogService

router = APIRouter(prefix="/api", tags=["catalogue"])
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
Veg = Literal["veg", "egg", "nonveg"]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    city: City | None = None
    max_price: int | None = Field(None, ge=1)
    spice_min: int | None = Field(None, ge=0, le=5)
    spice_max: int | None = Field(None, ge=0, le=5)


class SearchFilters(Filters):
    cuisine: str | None = None
    veg_only: bool | None = None
    min_rating: float | None = Field(None, ge=0, le=5)
    max_eta_minutes: int | None = Field(None, ge=10, le=180)
    dish_query: str | None = Field(None, max_length=60)
    open_only: bool = True
    exclude_allergens: list[Annotated[str, Field(max_length=30)]] = Field(
        default_factory=list, max_length=10
    )
    limit: int = Field(10, ge=1, le=25)

    @field_validator("cuisine")
    @classmethod
    def cuisine_valid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        for cuisine in CUISINES:
            if cuisine.casefold() == value.casefold():
                return cuisine
        raise ValueError("Unknown cuisine")


class MenuFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    veg_type: Veg | None = None
    max_price: int | None = Field(None, ge=1)
    spice_min: int | None = Field(None, ge=0, le=5)
    spice_max: int | None = Field(None, ge=0, le=5)
    q: str | None = Field(None, max_length=60)
    eligible_only: bool = False


class DishFilters(Filters):
    q: str | None = Field(None, max_length=60)
    veg_type: Veg | None = None
    max_eta_minutes: int | None = Field(None, ge=10, le=180)
    limit: int = Field(10, ge=1, le=25)
    exclude_allergens: list[Annotated[str, Field(max_length=30)]] = Field(
        default_factory=list, max_length=10
    )


def catalog_service(request: Request) -> CatalogService:
    settings = request.app.state.settings
    return CatalogService(get_session_factory(settings), settings)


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
