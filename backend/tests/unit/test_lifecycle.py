"""Schedule boundaries use persisted offsets."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import AppError, ErrorCode
from app.policies.eta import hours_status
from app.policies.lifecycle import STAGES, require_transition, schedule, status_at


def test_schedule_boundaries() -> None:
    placed = datetime(2026, 1, 1, tzinfo=UTC)
    offsets = schedule(prep=10, eta=32, scale=10)
    assert offsets == [12, 30, 90, 192]
    assert schedule(prep=20, eta=38, scale=1) == [2, 30, 1200, 2280]
    for index, offset in enumerate(offsets):
        assert status_at(placed, offsets, placed + timedelta(seconds=offset - 1)) == STAGES[index]
        assert status_at(placed, offsets, placed + timedelta(seconds=offset)) == STAGES[index + 1]
        assert (
            status_at(placed, offsets, placed + timedelta(seconds=offset + 1)) == STAGES[index + 1]
        )


@pytest.mark.parametrize(
    ("previous", "following"),
    [
        ("PLACED", "PREPARING"),
        ("PREPARING", "CANCELLED"),
        ("DELIVERED", "ACCEPTED"),
        ("CANCELLED", "DELIVERED"),
    ],
)
def test_illegal_transitions(previous: str, following: str) -> None:
    with pytest.raises(AppError) as error:
        require_transition(previous, following)
    assert error.value.code == ErrorCode.INVALID_TRANSITION


def test_overnight_hours_use_restaurant_time_and_exclude_closing_boundary() -> None:
    before_close = datetime(2026, 1, 1, 20, 29, 59, tzinfo=UTC)  # 01:59:59 IST
    closing = before_close + timedelta(seconds=1)
    assert hours_status("18:00-02:00", before_close) == (True, closing)
    assert hours_status("18:00-02:00", closing) == (
        False,
        datetime(2026, 1, 2, 12, 30, tzinfo=UTC),
    )
    assert hours_status("invalid", closing) == (False, None)
