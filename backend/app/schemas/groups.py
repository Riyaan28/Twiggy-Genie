"""REST contracts for bonus group ordering."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, StrictInt

from app.schemas.auth import Contract, Diet
from app.schemas.commerce import OrderLine, RestaurantRef


class GroupCreate(Contract):
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    budget_cap_total: StrictInt | None = Field(default=None, ge=1, le=100000)
    per_person_cap: StrictInt | None = Field(default=None, ge=1, le=100000)
    ttl_minutes: StrictInt = Field(default=120, ge=10, le=1440)
    max_participants: StrictInt = Field(default=10, ge=2, le=20)


class GroupJoin(Contract):
    display_name: str = Field(min_length=1, max_length=40)
    diet: Diet | None = None
    allergens: list[str] = Field(default_factory=list, max_length=10)


class GroupItemChange(Contract):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: StrictInt = Field(default=1, ge=0, le=20)
    mode: str = Field(default="add", pattern="^(add|set)$")
    expected_version: StrictInt | None = Field(default=None, ge=0)


class GroupCreateView(Contract):
    group_id: UUID
    join_url: str
    expires_at: datetime
    participant_secret: str


class GroupJoinView(Contract):
    participant_id: UUID
    display_name: str
    participant_secret: str
    expires_at: datetime


class GroupParticipantView(Contract):
    participant_id: UUID
    display_name: str
    is_host: bool
    items: list[OrderLine]
    subtotal: int
    checked: bool


class GroupView(Contract):
    group_id: UUID
    restaurant: RestaurantRef
    status: str
    version: int
    expires_at: datetime
    participants: list[GroupParticipantView]
    total: int
    budget_cap_total: int | None
    per_person_cap: int | None
