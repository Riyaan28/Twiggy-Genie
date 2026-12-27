"""Catalogue response contracts."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import CUISINES
from app.policies.eligibility import Block

Basis = Literal["exact_address", "city_centroid_fallback"]


class RestaurantAvailability(BaseModel):
    is_open: bool
    open_hours: str
    next_opening_at: datetime | None = None
    availability_changes_at: datetime | None = None
    availability_checked_at: datetime | None = None


class DishView(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    eligible: bool
    blocked_by: list[Block]
    restaurant_name: str | None = None
    availability: RestaurantAvailability | None = None


class RestaurantView(RestaurantAvailability):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    outside_listed_hours: bool
    distance_km: float
    travel_minutes: int
    eta_basis: Basis
    description: str
    matching_dishes: list[DishView]
    warnings: list[str] = Field(default_factory=list)


class SearchView(BaseModel):
    restaurants: list[RestaurantView]
    applied_filters: dict[str, object]
    delivery_basis: Basis
    warnings: list[str]


class MenuView(BaseModel):
    restaurant: RestaurantView
    dishes: list[DishView]
    counts: dict[str, int]
    warnings: list[str] = Field(default_factory=list)


class DishSearchView(BaseModel):
    dishes: list[DishView]
    warnings: list[str] = Field(default_factory=list)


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
