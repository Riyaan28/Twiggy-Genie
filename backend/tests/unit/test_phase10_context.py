"""TC-CTX-001, 002, 005 pure context ranking checks."""

from datetime import UTC, datetime
from types import SimpleNamespace

from app.policies.suggestions import (
    SuggestionCandidate,
    rank_candidates,
    time_bucket,
    weather_class,
)


def candidate(dish_id: str, cuisine: str, price: int, spice: int = 2) -> SuggestionCandidate:
    return SuggestionCandidate(
        SimpleNamespace(id=dish_id),
        SimpleNamespace(id="R001"),
        cuisine,
        spice,
        price,
        (100, 300),
    )


def test_time_bucket_edges_are_in_ist() -> None:
    assert time_bucket(datetime(2026, 1, 1, 0, 29, tzinfo=UTC)) == "late"
    assert time_bucket(datetime(2026, 1, 1, 0, 30, tzinfo=UTC)) == "breakfast"
    assert time_bucket(datetime(2026, 1, 1, 17, 30, tzinfo=UTC)) == "dinner"


def test_weather_classes_are_deterministic() -> None:
    assert weather_class(temperature_c=35, is_raining=False, weather_code=0) == "hot"
    assert weather_class(temperature_c=24, is_raining=True, weather_code=0) == "rainy"
    assert weather_class(temperature_c=12, is_raining=False, weather_code=0) == "cold"


def test_ranking_uses_time_and_tie_breaks_by_dish_id() -> None:
    ranked = rank_candidates(
        [candidate("D0002", "Biryani", 100), candidate("D0001", "South Indian", 100)],
        bucket="breakfast",
        weather=None,
        limit=2,
    )
    assert ranked[0][0].dish.id == "D0001"
    assert "TIME_BREAKFAST" in ranked[0][2]
