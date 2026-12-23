"""TC-ELG-001–007, 010 and ETA contracts over the original dataset."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.allergens import normalize_allergens
from app.core.constants import ALLERGENS, CITY_CENTROIDS
from app.policies.eligibility import Subject, is_eligible
from app.policies.eta import eta, within_hours

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[3]


@dataclass
class Dish:
    veg_type: str
    jain_friendly: bool
    allergens_raw: list[str]
    price: int = 100
    allergen_data_known: bool = True


@dataclass
class Restaurant:
    is_open: bool = True
    open_hours: str = "00:00-23:59"


def test_all_dishes_against_independent_diet_and_allergen_oracle() -> None:
    records = json.loads((ROOT / "data/twiggy_genie_v1/dishes.json").read_text(encoding="utf-8"))
    assert len(records) == 3000
    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
        None: {"veg"},
    }
    for record in records:
        dish = Dish(
            record["veg_type"], record["jain_friendly"], record["allergens"], record["price"]
        )
        for diet, types in allowed.items():
            for allergen in ALLERGENS:
                expected = (
                    dish.veg_type in types
                    and (diet != "jain" or dish.jain_friendly)
                    and allergen not in dish.allergens_raw
                )
                result = is_eligible(dish, Restaurant(), Subject(diet, frozenset([allergen])), NOW)
                assert result.eligible == expected, record["id"]


def test_unknown_allergens_and_aliases() -> None:
    assert normalize_allergens(["nuts", "seafood", "unknown"]) == (
        ["peanut", "shellfish", "tree_nut"],
        ["unknown"],
        ["fish allergies cannot be verified from this data", "Unrecognized allergen: unknown"],
    )
    dish = Dish("veg", True, [], allergen_data_known=False)
    result = is_eligible(dish, Restaurant(), Subject("veg", frozenset(["dairy"])), NOW)
    assert result.blocked_by[0].code == "ALLERGEN_DATA_UNKNOWN"
    assert not is_eligible(
        Dish("veg", True, ["dairy"]),
        Restaurant(),
        Subject("veg", frozenset(), frozenset(["dairy"])),
        NOW,
    ).eligible


def test_eta_and_hours() -> None:
    point = CITY_CENTROIDS["Pune"]
    assert eta(point, "Pune", None, 12) == (0, 0, 12, "city_centroid_fallback")
    assert eta(point, "Pune", point, 12) == (0, 0, 12, "exact_address")
    distance, travel, total, _ = eta((0, 0), "Pune", (0, 1), 10)
    assert distance == pytest.approx(111.2)
    assert travel == 289 and total == 299
    assert within_hours("22:00-02:00", datetime(2026, 1, 1, 19, 30, tzinfo=UTC))
    assert not within_hours("22:00-02:00", NOW)
    assert is_eligible(
        Dish("veg", True, []),
        Restaurant(open_hours="22:00-02:00"),
        Subject("veg", frozenset()),
        NOW,
    ).eligible
    assert not is_eligible(
        Dish("veg", True, []),
        Restaurant(open_hours="22:00-02:00"),
        Subject("veg", frozenset()),
        NOW,
        strict_open_hours=True,
    ).eligible
