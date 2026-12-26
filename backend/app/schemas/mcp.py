"""Typed MCP contracts shared by the registry and both transports."""

from typing import Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, StrictBool, StrictInt, model_validator

from app.schemas.auth import Contract
from app.schemas.catalogue import Basis, DishView, RestaurantView, SearchFilters
from app.schemas.commerce import AddItem, PreviewRequest, PreviewView


class Empty(Contract):
    pass


class SearchInput(SearchFilters):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered_spice(self) -> Self:
        if self.spice_min is not None and self.spice_max is not None:
            if self.spice_min > self.spice_max:
                raise ValueError("spice_min must be at most spice_max")
        return self


class SearchResult(Contract):
    restaurants: list[RestaurantView]
    applied_filters: dict[str, object]
    delivery_basis: Basis
    notes: list[str]


class MenuInput(Contract):
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")


class MenuRestaurant(Contract):
    id: str
    name: str
    is_open: bool
    outside_listed_hours: bool


class MenuResult(Contract):
    restaurant: MenuRestaurant
    dishes: list[DishView]


class AddInput(AddItem):
    quantity: StrictInt = Field(default=1, ge=0, le=20)
    mode: Literal["add", "set"] = "add"


class PlaceInput(Contract):
    confirmation_id: str = Field(pattern=r"^cnf_[A-Za-z0-9_-]{32}$")
    high_value_ack: StrictBool = False


class TrackInput(Contract):
    order_id: str = Field(
        pattern=r"^(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|ORD-[A-Z2-7]{6})$"
    )


class CancelInput(TrackInput):
    reason: str | None = Field(default=None, max_length=200)


class CreateGroupInput(MenuInput):
    budget_cap_total: StrictInt | None = Field(default=None, ge=1)
    per_person_cap: StrictInt | None = Field(default=None, ge=1)
    ttl_minutes: StrictInt = Field(default=120, ge=10, le=1440)
    max_participants: StrictInt = Field(default=10, ge=2, le=20)


class GroupInput(Contract):
    group_id: UUID


class GroupPreviewInput(GroupInput, PreviewRequest):
    expected_version: StrictInt = Field(ge=0)


class GroupPreviewResult(PreviewView):
    group_id: UUID


class PlaceGroupInput(PlaceInput, GroupInput):
    pass


class ReplaceCartInput(AddInput):
    old_dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    expected_version: StrictInt = Field(ge=0)
