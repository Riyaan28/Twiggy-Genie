import pytest
from pydantic import BaseModel, ValidationError

from app.api.routers.conversations import ConversationCreate, TurnRequest
from app.core.catalogue_text import catalogue_name
from app.core.errors import AppError
from app.core.ratelimit import RateLimiter
from app.schemas.mcp import PlaceInput


def test_catalogue_names_remove_controls_and_bidi() -> None:
    assert catalogue_name("  Ｄosa\u202e\x00  Masala  ") == "Dosa Masala"


@pytest.mark.parametrize(
    "schema,payload",
    [
        (ConversationCreate, {"title": "Dinner", "user_id": "other"}),
        (TurnRequest, {"text": "Dosa", "confirmation_id": "injected"}),
    ],
)
def test_conversation_rejects_unknown_fields(
    schema: type[BaseModel], payload: dict[str, str]
) -> None:
    with pytest.raises(ValidationError):
        schema.model_validate(payload)


@pytest.mark.parametrize("size", [22, 31, 33])
def test_confirmation_length_is_exact(size: int) -> None:
    with pytest.raises(ValidationError):
        PlaceInput(confirmation_id="cnf_" + "A" * size)
    assert PlaceInput(confirmation_id="cnf_" + "A" * 32)


def test_rate_limit_isolated_per_key() -> None:
    limiter = RateLimiter()
    for _ in range(30):
        limiter.check([("turn:user:a", 30)])
    with pytest.raises(AppError):
        limiter.check([("turn:user:a", 30)])
    limiter.check([("turn:user:b", 30)])
