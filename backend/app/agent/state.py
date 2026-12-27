"""Validated interpretation and checkpointed state for the Genie graph."""

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import Field, StrictInt

from app.schemas.auth import City, Contract, Diet

Action = Literal[
    "search_order",
    "more_options",
    "add_item",
    "add_more",
    "set_quantity",
    "remove_item",
    "replace_item",
    "checkout",
    "confirm",
    "decline",
    "cancel_order",
    "track_order",
    "repeat_last_order",
    "recommend",
    "group_order",
    "smalltalk",
    "unclear",
]
Language = Literal["en", "hi", "hinglish"]
ReplyStyle = Literal["en", "hi_latn", "hi_deva"]


class Spice(Contract):
    op: Literal["eq", "gte", "lte"]
    level: StrictInt = Field(ge=0, le=5)


class Reference(Contract):
    kind: Literal["it", "that", "ordinal", "name", "item_number"]
    text: str = Field(default="", max_length=60)
    index: StrictInt | None = Field(default=None, ge=1, le=10000)


class Modification(Contract):
    kind: Literal["less_spicy", "more_spicy", "cheaper", "swap"]


Term = Annotated[str, Field(min_length=1, max_length=40)]


class TurnIntent(Contract):
    action: Action = "unclear"
    commitment: Literal["order", "browse"] = "browse"
    dish_terms: list[Term] = Field(default_factory=list, max_length=5)
    cuisine: (
        Literal[
            "South Indian",
            "Chinese",
            "Street Food",
            "Healthy",
            "North Indian",
            "Seafood",
            "Biryani",
            "Desserts",
        ]
        | None
    ) = None
    city: City | None = None
    restaurant_ref: str | None = Field(default=None, max_length=60)
    quantity: StrictInt | None = Field(default=None, ge=1, le=50)
    spice: Spice | None = None
    max_total: StrictInt | None = Field(default=None, ge=1, le=100000)
    max_eta_minutes: StrictInt | None = Field(default=None, ge=10, le=180)
    diet_stated: Diet | None = None
    allergens_stated: list[Term] = Field(default_factory=list, max_length=10)
    unsupported_exclusions: list[Term] = Field(default_factory=list, max_length=5)
    references: list[Reference] = Field(default_factory=list, max_length=10)
    modification: Modification | None = None
    language: Language = "en"
    ambiguity: list[Term] = Field(default_factory=list, max_length=10)
    confidence: float = Field(default=0.5, ge=0, le=1)


def union(left: set[str], right: set[str]) -> set[str]:
    return left | right


class GenieState(TypedDict, total=False):
    conversation_id: str
    user_id: str
    turn: int
    messages: Annotated[list[BaseMessage], add_messages]
    profile_view: dict[str, Any]
    session_exclusions: Annotated[set[str], union]
    session_diet: str | None
    lang: Language
    reply_style: ReplyStyle
    language_hint: Language | None
    input_mode: Literal["text", "voice"]
    transcript_confidence: float | None
    text: str
    sniffed: dict[str, Any]
    intent: dict[str, Any]
    plan: dict[str, str]
    constraints: dict[str, Any]
    selected_restaurant_id: str | None
    candidates: list[dict[str, Any]]
    shown_items: dict[str, dict[str, Any]]
    displayed_options: list[str]
    discovery_intent: dict[str, Any]
    latest_order_id: str | None
    last_touched_dish_id: str | None
    cart_view: dict[str, Any]
    preview_card: dict[str, Any] | None
    confirmation_id: str | None
    group_id: str | None
    gate: dict[str, Any] | None
    pending_question: dict[str, Any] | None
    diet_conflicts: dict[str, int]
    order_view: dict[str, Any] | None
    facts: dict[str, Any]
    error: dict[str, Any] | None
    recovery_attempts: int
    recovery: str | None
    meta: dict[str, Any]
    assistant_message: str
    cards: list[dict[str, Any]]
