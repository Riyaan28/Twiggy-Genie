"""Pure delivery distance and opening-hours calculations."""

from datetime import UTC, datetime, time, timedelta
from math import asin, cos, radians, sin, sqrt
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.constants import CIRCUITY, CITY_CENTROIDS, SPEED_KMPH

RESTAURANT_TZ = ZoneInfo("Asia/Kolkata")


def hours_status(window: str, now: datetime) -> tuple[bool, datetime | None]:
    """Return schedule status and the next opening or closing, in UTC."""
    local = now.astimezone(RESTAURANT_TZ)
    try:
        start, end = (time.fromisoformat(value) for value in window.split("-"))
    except ValueError:
        return False, None
    if start == end:
        return True, None
    today = local.date()
    opening = datetime.combine(today, start, RESTAURANT_TZ)
    closing = datetime.combine(today, end, RESTAURANT_TZ)
    if start < end:
        opened = opening <= local < closing
        boundary = (
            closing if opened else opening if local < opening else opening + timedelta(days=1)
        )
    elif local < closing:
        opened, boundary = True, closing
    elif local < opening:
        opened, boundary = False, opening
    else:
        opened, boundary = True, closing + timedelta(days=1)
    return opened, boundary.astimezone(UTC)


def within_hours(window: str, now: datetime) -> bool:
    return hours_status(window, now)[0]


def eta(
    restaurant: tuple[float, float],
    city: str,
    coordinates: tuple[float, float] | None,
    prep_minutes: int,
) -> tuple[float, int, int, Literal["exact_address", "city_centroid_fallback"]]:
    target = coordinates or CITY_CENTROIDS[city]
    lat1, lon1 = map(radians, restaurant)
    lat2, lon2 = map(radians, target)
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    distance = 6371 * 2 * asin(min(1, sqrt(a)))
    travel = round(distance * CIRCUITY * 60 / SPEED_KMPH)
    return (
        round(distance, 1),
        travel,
        prep_minutes + travel,
        ("exact_address" if coordinates else "city_centroid_fallback"),
    )
