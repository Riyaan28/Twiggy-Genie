"""B3 contract and privacy checks that do not require a database."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.commerce import OrderLine, RestaurantRef
from app.schemas.groups import GroupCreate, GroupParticipantView, GroupView


def test_group_create_caps_and_ttl_are_bounded() -> None:
    with pytest.raises(ValidationError):
        GroupCreate(restaurant_id="R001", ttl_minutes=5)
    with pytest.raises(ValidationError):
        GroupCreate(restaurant_id="R001", max_participants=21)


def test_host_summary_hides_participant_restrictions() -> None:
    participant = GroupParticipantView(
        participant_id=uuid4(),
        display_name="Asha",
        is_host=False,
        items=[
            OrderLine(dish_id="D0001", name="Safe Dish", quantity=1, unit_price=120, line_total=120)
        ],
        subtotal=120,
        checked=True,
    )
    view = GroupView(
        group_id=uuid4(),
        restaurant=RestaurantRef(id="R001", name="Spice Garden"),
        status="OPEN",
        version=1,
        expires_at=datetime.now(UTC),
        participants=[participant],
        total=120,
        budget_cap_total=1000,
        per_person_cap=500,
    )
    payload = view.model_dump()
    assert "diet" not in str(payload)
    assert "allergens" not in str(payload)
