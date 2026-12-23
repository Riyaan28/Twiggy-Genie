"""Schedule boundaries use persisted offsets."""

from datetime import UTC, datetime, timedelta

from app.policies.lifecycle import STAGES, schedule, status_at


def test_schedule_boundaries() -> None:
    placed = datetime(2026, 1, 1, tzinfo=UTC)
    offsets = schedule(prep=10, eta=32, scale=10)
    assert offsets == [12, 30, 90, 192]
    for index, offset in enumerate(offsets):
        assert status_at(placed, offsets, placed + timedelta(seconds=offset - 1)) == STAGES[index]
        assert status_at(placed, offsets, placed + timedelta(seconds=offset)) == STAGES[index + 1]
        assert (
            status_at(placed, offsets, placed + timedelta(seconds=offset + 1)) == STAGES[index + 1]
        )
