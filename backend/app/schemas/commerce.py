"""Cart and order API contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt

from app.schemas.auth import Contract


class AddItem(Contract):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: StrictInt = 1
    mode: str = Field("add", pattern="^(add|set)$")
    budget_cap: StrictInt | None = Field(None, ge=1, le=100000)
    exclude_allergens: list[str] = Field(default_factory=list, max_length=10)
    start_new_cart: StrictBool = False


class SetQuantity(Contract):
    quantity: StrictInt


class PreviewRequest(Contract):
    budget_cap: StrictInt | None = Field(None, ge=1, le=100000)


class PlaceRequest(Contract):
    confirmation_id: str | None = None
    high_value_ack: StrictBool = False


class CancelRequest(Contract):
    reason: str | None = Field(None, max_length=300)


class CartLine(Contract):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    spice_level: int


class CartView(Contract):
    cart_id: UUID | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = Field(default_factory=list)
    total: int = 0
    eta_minutes: int | None = None
    eta_basis: str | None = None
    version: int = 0
    budget_cap: int | None = None
    extra_allergens: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Violation(Contract):
    code: str
    dish_id: str | None = None
    detail: str | None = None


class CartValidation(Contract):
    valid: bool
    violations: list[Violation]
    cart: CartView


class RestaurantRef(Contract):
    id: str
    name: str


class Delivery(Contract):
    city: str
    basis: str
    address_text: str | None = None
    lat: float | None = None
    lng: float | None = None


class PreviewView(Contract):
    confirmation_id: str
    expires_at: datetime
    restaurant: RestaurantRef
    items: list[CartLine]
    total: int
    eta_minutes: int
    eta_basis: str
    requires_high_value_ack: bool
    delivery: Delivery
    budget_cap: int | None
    warnings: list[str]


class OrderLine(Contract):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class HistoryEntry(Contract):
    status: str
    at: datetime


class Simulation(Contract):
    time_scale: int
    mode: str
    note: str | None = None


class OrderView(Contract):
    group_id: UUID | None = None
    delivery: Delivery | None = None
    order_id: UUID
    order_no: str
    status: str
    restaurant: RestaurantRef
    items: list[OrderLine]
    total: int
    eta_minutes: int
    eta_basis: str
    placed_at: datetime
    server_now: datetime
    estimated_delivery_at: datetime | None
    history: list[HistoryEntry]
    next_status: str | None
    next_status_at: datetime | None
    minutes_remaining: int
    cancellable: bool
    simulation: Simulation


class OrderList(Contract):
    orders: list[OrderView]
    next_cursor: str | None
