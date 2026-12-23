"""Catalogue response contracts."""

from typing import Literal

from pydantic import BaseModel, Field

from app.policies.eligibility import Block

Basis = Literal["exact_address", "city_centroid_fallback"]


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


class RestaurantView(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    outside_listed_hours: bool
    open_hours: str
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
