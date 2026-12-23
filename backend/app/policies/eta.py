"""Pure delivery distance and opening-hours calculations."""

from datetime import datetime
from math import asin, cos, radians, sin, sqrt
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.constants import CIRCUITY, CITY_CENTROIDS, SPEED_KMPH


def within_hours(window: str, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")
    start, end = window.split("-")
    return start <= local < end if start < end else local >= start or local < end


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
