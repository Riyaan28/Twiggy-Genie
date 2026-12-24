"""Pure time and weather ranking for eligible dishes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class SuggestionCandidate:
    dish: Any
    restaurant: Any
    cuisine: str
    spice_level: int
    price: int
    menu_prices: tuple[int, ...]


TIME_PREFER: dict[str, frozenset[str]] = {
    "breakfast": frozenset({"South Indian", "North Indian", "Healthy"}),
    "lunch": frozenset({"Biryani", "North Indian", "South Indian", "Healthy"}),
    "snacks": frozenset({"Street Food", "Desserts"}),
    "dinner": frozenset({"North Indian", "Biryani", "Chinese", "Seafood"}),
    "late": frozenset({"Street Food", "Chinese", "Desserts"}),
}
TIME_AVOID: dict[str, frozenset[str]] = {
    "breakfast": frozenset({"Biryani", "Seafood"}),
    "lunch": frozenset({"Desserts"}),
    "snacks": frozenset({"Biryani"}),
    "dinner": frozenset({"Street Food"}),
    "late": frozenset({"Healthy"}),
}


def time_bucket(moment: datetime) -> str:
    local = moment.astimezone(ZoneInfo("Asia/Kolkata"))
    minutes = local.hour * 60 + local.minute
    if 360 <= minutes < 660:
        return "breakfast"
    if 660 <= minutes < 900:
        return "lunch"
    if 900 <= minutes < 1110:
        return "snacks"
    if 1110 <= minutes < 1380:
        return "dinner"
    return "late"


def weather_class(
    *, temperature_c: float | None, is_raining: bool, weather_code: int | None
) -> str:
    rainy_codes = set(range(51, 68)) | set(range(80, 83)) | {95, 96, 99}
    if is_raining or weather_code in rainy_codes:
        return "rainy"
    if temperature_c is not None and temperature_c >= 32:
        return "hot"
    if temperature_c is not None and temperature_c <= 18:
        return "cold"
    return "mild"


def rank_candidates(
    candidates: list[SuggestionCandidate],
    *,
    bucket: str,
    weather: str | None,
    preference_cuisines: set[str] | None = None,
    limit: int = 3,
) -> list[tuple[SuggestionCandidate, float, list[str]]]:
    preferences = preference_cuisines or set()
    ranked: list[tuple[SuggestionCandidate, float, list[str]]] = []
    for item in candidates:
        time_fit = (
            1.0
            if item.cuisine in TIME_PREFER[bucket]
            else 0.0
            if item.cuisine in TIME_AVOID[bucket]
            else 0.5
        )
        weather_fit = 0.5
        if weather == "rainy":
            weather_fit = (
                1.0
                if item.cuisine in {"Street Food", "Biryani"} or item.spice_level >= 2
                else 0.0
                if item.cuisine == "Desserts"
                else 0.5
            )
        elif weather == "hot":
            weather_fit = (
                1.0
                if item.cuisine in {"Healthy", "Desserts", "South Indian"}
                and item.spice_level <= 2
                else 0.0
                if item.spice_level >= 4
                else 0.5
            )
        elif weather == "cold":
            weather_fit = (
                1.0
                if item.cuisine in {"North Indian", "Biryani"} and item.spice_level >= 2
                else 0.5
            )
        value_fit = 1 - (item.price - min(item.menu_prices)) / max(
            1, max(item.menu_prices) - min(item.menu_prices)
        )
        preference_fit = 1.0 if item.cuisine in preferences else 0.5
        if weather is None:
            score = 0.55 * time_fit + 0.30 * preference_fit + 0.15 * value_fit
        else:
            score = 0.40 * time_fit + 0.35 * weather_fit + 0.15 * preference_fit + 0.10 * value_fit
        reasons = []
        if item.cuisine in TIME_PREFER[bucket]:
            reasons.append(f"TIME_{bucket.upper()}")
        if weather is not None:
            reasons.append(f"WEATHER_{weather.upper()}")
        if item.cuisine in preferences:
            reasons.append("PREFERENCE_TOP")
        if value_fit >= 0.75:
            reasons.append("VALUE")
        ranked.append((item, score, reasons))
    ranked.sort(key=lambda row: (-row[1], getattr(row[0].dish, "id", "")))
    return ranked[:limit]
