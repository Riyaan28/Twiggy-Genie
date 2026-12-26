"""Private tool registrations for services scheduled after Phase 5."""

from uuid import UUID

from pydantic import Field
from sqlalchemy import select

from app.core.context import CallerContext
from app.mcp.registry import ToolSpec
from app.models.commerce import Order, OrderItem
from app.schemas.auth import Contract
from app.schemas.catalogue import DishSearchView, DishView
from app.schemas.commerce import AddItem, CartView, OrderView
from app.schemas.groups import (
    GroupCreate,
    GroupCreateView,
    GroupPreviewRequest,
    GroupPreviewView,
    GroupView,
)
from app.schemas.mcp import (
    CreateGroupInput,
    Empty,
    GroupInput,
    GroupPreviewInput,
    PlaceGroupInput,
    ReplaceCartInput,
    SearchInput,
)
from app.services.cart import CartService
from app.services.catalogue import CatalogService
from app.services.groups import GroupService
from app.services.suggestions import SuggestionService


class UsualOrder(Contract):
    restaurant_id: str
    dishes: list[DishView]


class UsualOrders(Contract):
    usual_orders: list[UsualOrder] = Field(default_factory=list)


def genie_specs(
    catalog: CatalogService,
    groups: GroupService,
    suggestions: SuggestionService,
    carts: CartService,
) -> list[ToolSpec]:
    async def replace(caller: CallerContext, data: ReplaceCartInput) -> CartView:
        item = AddItem.model_validate(data.model_dump(exclude={"old_dish_id", "expected_version"}))
        return await carts.apply(
            caller, item, replacement=(data.old_dish_id, data.expected_version)
        )

    async def recommend(caller: CallerContext, data: SearchInput) -> DishSearchView:
        result = await catalog.search(caller, data.model_dump(exclude_none=True))
        dishes = [d for r in result.restaurants for d in r.matching_dishes if d.eligible]
        if not data.dish_query and not data.cuisine:
            context = await suggestions.suggest(caller, limit=12)
            order = {item["dish"]["id"]: index for index, item in enumerate(context["items"])}
            dishes.sort(key=lambda dish: (order.get(dish.id, 12), dish.id))
        return DishSearchView(dishes=dishes[:12], warnings=result.warnings)

    async def usual(caller: CallerContext, data: Empty) -> UsualOrders:
        async with groups.factory() as session:
            orders = list(
                (
                    await session.scalars(
                        select(Order)
                        .where(Order.user_id == UUID(caller.user_id), Order.status != "CANCELLED")
                        .order_by(Order.placed_at.desc())
                        .limit(3)
                    )
                ).all()
            )
            result = []
            for order in orders:
                items = list(
                    (
                        await session.scalars(
                            select(OrderItem).where(OrderItem.order_id == order.id)
                        )
                    ).all()
                )
                menu = await catalog.detail(caller, order.restaurant_id)
                eligible = {d.id: d for d in menu.dishes if d.eligible}
                dishes = [eligible[item.dish_id] for item in items if item.dish_id in eligible]
                if dishes:
                    result.append(UsualOrder(restaurant_id=order.restaurant_id, dishes=dishes))
            return UsualOrders(usual_orders=result)

    async def create(caller: CallerContext, data: CreateGroupInput) -> GroupCreateView:
        return await groups.create(caller, GroupCreate(**data.model_dump()))

    async def summary(caller: CallerContext, data: GroupInput) -> GroupView:
        return await groups.summary(caller, data.group_id)

    async def preview(caller: CallerContext, data: GroupPreviewInput) -> GroupPreviewView:
        return await groups.preview(
            caller,
            data.group_id,
            GroupPreviewRequest(expected_version=data.expected_version, budget_cap=data.budget_cap),
        )

    async def place(caller: CallerContext, data: PlaceGroupInput) -> OrderView:
        return await groups.place(caller, data.group_id, data.confirmation_id, data.high_value_ack)

    return [
        ToolSpec(
            "replace_cart_item",
            "Replace a cart line in one transaction.",
            ReplaceCartInput,
            CartView,
            replace,
            public=False,
        ),
        ToolSpec(
            "get_recommendations",
            "Get contextual recommendations for the signed-in user.",
            SearchInput,
            DishSearchView,
            recommend,
            public=False,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "get_usual_orders",
            "Get the signed-in user's usual eligible dish sets.",
            Empty,
            UsualOrders,
            usual,
            public=False,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "create_group_order",
            "Create a group order and return its invitation link.",
            CreateGroupInput,
            GroupCreateView,
            create,
            public=False,
        ),
        ToolSpec(
            "get_group_summary",
            "Get the current summary of an owned group order.",
            GroupInput,
            GroupView,
            summary,
            public=False,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "preview_group_order",
            "Validate and preview an owned group order.",
            GroupPreviewInput,
            GroupPreviewView,
            preview,
            public=False,
        ),
        ToolSpec(
            "place_group_order",
            "Place an owned group order after explicit preview approval.",
            PlaceGroupInput,
            OrderView,
            place,
            public=False,
            destructive=True,
        ),
    ]
