"""Schedule boundaries use persisted offsets."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import AppError, ErrorCode
from app.policies.lifecycle import STAGES, require_transition, schedule, status_at


def test_schedule_boundaries() -> None:
    placed = datetime(2026, 1, 1, tzinfo=UTC)
    offsets = schedule(prep=10, eta=32, scale=10)
    assert offsets == [12, 30, 90, 192]
    assert schedule(prep=10, eta=32, scale=1) == [120, 300, 900, 1920]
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
