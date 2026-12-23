"""Private tool registrations for services scheduled after Phase 5."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.mcp.registry import ToolSpec
from app.schemas.auth import Contract
from app.schemas.catalogue import DishSearchView, DishView
from app.schemas.commerce import OrderLine, RestaurantRef
from app.schemas.mcp import (
    CreateGroupInput,
    Empty,
    GroupInput,
    GroupPreviewInput,
    GroupPreviewResult,
    SearchInput,
)


class GroupLink(Contract):
    group_id: UUID
    join_url: str
    expires_at: datetime


class GroupParticipant(Contract):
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
    participants: list[GroupParticipant]
    total: int
    budget_cap_total: int | None
    per_person_cap: int | None


class UsualOrder(Contract):
    restaurant_id: str
    dishes: list[DishView]


class UsualOrders(Contract):
    usual_orders: list[UsualOrder] = Field(default_factory=list)


async def deferred(caller: CallerContext, data: Contract) -> Contract:
    raise AppError(ErrorCode.GATEWAY_DEGRADED, details={"feature_available": False})


def genie_specs() -> list[ToolSpec]:
    return [
        ToolSpec(
            "get_recommendations",
            "Get contextual recommendations for the signed-in user.",
            SearchInput,
            DishSearchView,
            deferred,
            public=False,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "get_usual_orders",
            "Get the signed-in user's usual eligible dish sets.",
            Empty,
            UsualOrders,
            deferred,
            public=False,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "create_group_order",
            "Create a group order and return its invitation link.",
            CreateGroupInput,
            GroupLink,
            deferred,
            public=False,
        ),
        ToolSpec(
            "get_group_summary",
            "Get the current summary of an owned group order.",
            GroupInput,
            GroupView,
            deferred,
            public=False,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "preview_group_order",
            "Validate and preview an owned group order.",
            GroupPreviewInput,
            GroupPreviewResult,
            deferred,
            public=False,
        ),
    ]
