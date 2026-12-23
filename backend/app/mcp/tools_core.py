"""Core MCP tool adapters over the REST commerce services."""

from app.core.allergens import normalize_allergens
from app.core.context import CallerContext
from app.mcp.registry import ToolSpec
from app.schemas.commerce import CartView, OrderView, PreviewRequest, PreviewView
from app.schemas.mcp import (
    AddInput,
    CancelInput,
    Empty,
    MenuInput,
    MenuRestaurant,
    MenuResult,
    PlaceInput,
    SearchInput,
    SearchResult,
    TrackInput,
)
from app.services.cart import CartService
from app.services.catalogue import CatalogService
from app.services.confirmation import ConfirmationService
from app.services.orders import OrderService


def core_specs(
    catalog: CatalogService,
    carts: CartService,
    confirmations: ConfirmationService,
    orders: OrderService,
) -> list[ToolSpec]:
    async def search(caller: CallerContext, data: SearchInput) -> SearchResult:
        result = await catalog.search(caller, data.model_dump(exclude_none=True))
        _, _, warnings = normalize_allergens(data.exclude_allergens)
        return SearchResult(
            restaurants=result.restaurants,
            applied_filters=result.applied_filters,
            delivery_basis=result.delivery_basis,
            notes=result.warnings + warnings,
        )

    async def menu(caller: CallerContext, data: MenuInput) -> MenuResult:
        result = await catalog.detail(caller, data.restaurant_id)
        fields = {"id", "name", "is_open", "outside_listed_hours"}
        return MenuResult(
            restaurant=MenuRestaurant.model_validate(result.restaurant.model_dump(include=fields)),
            dishes=result.dishes,
        )

    async def view(caller: CallerContext, data: Empty) -> CartView:
        return (await carts.view(caller)).cart

    async def preview(caller: CallerContext, data: PreviewRequest) -> PreviewView:
        return await confirmations.preview(caller, data.budget_cap)

    async def place(caller: CallerContext, data: PlaceInput) -> OrderView:
        return await orders.place(caller, data.confirmation_id, data.high_value_ack)

    async def track(caller: CallerContext, data: TrackInput) -> OrderView:
        return await orders.track(caller, data.order_id)

    async def cancel(caller: CallerContext, data: CancelInput) -> OrderView:
        return await orders.track(caller, data.order_id, cancel=True)

    return [
        ToolSpec(
            "search_restaurants",
            "Find restaurants and eligible dishes for the signed-in user's diet and allergies. "
            "ETA includes preparation and travel. Search before adding dishes.",
            SearchInput,
            SearchResult,
            search,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "get_menu",
            "Read a restaurant's full menu. Only offer dishes with eligible=true.",
            MenuInput,
            MenuResult,
            menu,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "add_to_cart",
            "Add by dish ID. Mode add increments, mode set replaces, and set zero removes. "
            "One restaurant per cart. Diet, allergy, availability and budget rules apply.",
            AddInput,
            CartView,
            carts.apply,
        ),
        ToolSpec(
            "view_cart",
            "Show the signed-in user's cart, total, ETA and warnings.",
            Empty,
            CartView,
            view,
            readonly=True,
            idempotent=True,
        ),
        ToolSpec(
            "preview_order",
            "Prepare an order preview and expiring confirmation ID. Show the summary "
            "and obtain explicit human approval before placing the order.",
            PreviewRequest,
            PreviewView,
            preview,
        ),
        ToolSpec(
            "place_order",
            "Place an order using a single-use ID from preview_order after explicit human "
            "approval. Set high_value_ack only after explicit acknowledgement above INR 2,000.",
            PlaceInput,
            OrderView,
            place,
            destructive=True,
        ),
        ToolSpec(
            "track_order",
            "Get the current status, history and ETA for one of the user's orders.",
            TrackInput,
            OrderView,
            track,
            idempotent=True,
        ),
        ToolSpec(
            "cancel_order",
            "Cancel an owned PLACED or ACCEPTED order and report the outcome.",
            CancelInput,
            OrderView,
            cancel,
            destructive=True,
            idempotent=True,
        ),
    ]
