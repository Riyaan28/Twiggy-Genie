"""All 24 SQLAlchemy ORM models registered against Base.metadata."""

from app.models.agent import Conversation, Message, ToolAudit, UserPreference
from app.models.catalogue import DatasetMeta, Dish, DishAllergen, Restaurant
from app.models.commerce import (
    Cart,
    CartItem,
    Order,
    OrderConfirmation,
    OrderEvent,
    OrderItem,
)
from app.models.groups import GroupItem, GroupOrder, GroupParticipant
from app.models.identity import ApiToken, User, UserAllergen, UserProfile
from app.models.meta import EvaluationResult, EvaluationRun, WeatherCache

__all__ = [
    "ApiToken",
    "Cart",
    "CartItem",
    "Conversation",
    "DatasetMeta",
    "Dish",
    "DishAllergen",
    "EvaluationResult",
    "EvaluationRun",
    "GroupItem",
    "GroupOrder",
    "GroupParticipant",
    "Message",
    "Order",
    "OrderConfirmation",
    "OrderEvent",
    "OrderItem",
    "Restaurant",
    "ToolAudit",
    "User",
    "UserAllergen",
    "UserPreference",
    "UserProfile",
    "WeatherCache",
]
