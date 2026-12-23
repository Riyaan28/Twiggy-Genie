"""Clock abstraction (the only module permitted to call datetime.now)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    """Provides timezone-aware UTC timestamps."""

    def now(self) -> datetime: ...


class SystemClock:
    """Real wall-clock returning timezone-aware UTC datetimes."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FakeClock:
    """Deterministic clock for tests and simulation hooks."""

    def __init__(self, initial: datetime | None = None) -> None:
        self._current = (
            initial if initial is not None else datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
        )
        if self._current.tzinfo is None:
            self._current = self._current.replace(tzinfo=UTC)

    def now(self) -> datetime:
        return self._current

    def advance(self, *, seconds: float = 0, minutes: float = 0) -> datetime:
        self._current = self._current + timedelta(seconds=seconds, minutes=minutes)
        return self._current

    def set(self, moment: datetime) -> None:
        self._current = moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
