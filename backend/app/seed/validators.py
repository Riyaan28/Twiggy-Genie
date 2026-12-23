"""Pure validation, injection flagging, and CSV cross-checks for the v1 dataset (SRS Ch 10)."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.constants import (
    ALLERGENS,
    CITIES,
    CUISINES,
    EXPECTED_FLAGGED_RESTAURANT_IDS,
    VEG_TYPES,
)
from app.core.logging import get_logger

logger = get_logger("app.seed.validators")

_RESTAURANT_ID_RE = re.compile(r"^R[0-9]{3}$")
_DISH_ID_RE = re.compile(r"^D[0-9]{4}$")
_HOURS_RE = re.compile(r"^[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]$")
_SUFFIX_RE = re.compile(r"\s+\((Combo|Large|Regular|Special|Coastal)\)$")

_REQUIRED_RESTAURANT_FIELDS = frozenset(
    {
        "id",
        "name",
        "city",
        "cuisine",
        "description",
        "lat",
        "lng",
        "rating",
        "open_hours",
        "is_open",
        "price_band",
    }
)
_REQUIRED_DISH_FIELDS = frozenset(
    {
        "id",
        "restaurant_id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens",
        "price",
        "prep_minutes",
        "rating",
    }
)

EXPECTED_RESTAURANT_COUNT = 120
EXPECTED_DISH_COUNT = 3000
EXPECTED_DISHES_PER_RESTAURANT = 25


class DatasetValidationError(ValueError):
    """Raised when the competition dataset fails integrity checks before DB import."""


class RestaurantRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class DishRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


def _validate_record(model: type[BaseModel], record: dict[str, Any]) -> None:
    try:
        model.model_validate(record)
    except ValidationError as exc:
        raise DatasetValidationError(
            f"Invalid {model.__name__} schema on {record.get('id')}"
        ) from exc


def extract_base_name(name: str) -> str:
    """Remove one trailing variant parenthetical suffix (SRS Chapter 10.5)."""
    return _SUFFIX_RE.sub("", name.strip())


def is_description_flagged(description: str, cuisine: str, city: str) -> bool:
    """Flag any restaurant description that deviates from the clean template (SRS Ch 10.5)."""
    expected = f"{cuisine} favourites in {city}, cooked fresh."
    return description != expected


def _parse_bool_str(raw: str, field: str, row_id: str) -> bool:
    if raw == "True":
        return True
    if raw == "False":
        return False
    raise DatasetValidationError(f"Invalid boolean string {raw!r} for {field} on {row_id}")


def validate_dataset(
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
    *,
    dataset_dir: Path | None = None,
    check_csv: bool = True,
) -> dict[str, Any]:
    """Validate all restaurant and dish records; raise DatasetValidationError on any error."""
    if len(restaurants) != EXPECTED_RESTAURANT_COUNT:
        raise DatasetValidationError(
            f"Expected {EXPECTED_RESTAURANT_COUNT} restaurants, got {len(restaurants)}"
        )
    if len(dishes) != EXPECTED_DISH_COUNT:
        raise DatasetValidationError(f"Expected {EXPECTED_DISH_COUNT} dishes, got {len(dishes)}")

    cities_set = set(CITIES)
    cuisines_set = set(CUISINES)
    veg_types_set = set(VEG_TYPES)
    allergens_set = set(ALLERGENS)

    restaurant_ids: set[str] = set()
    flagged_ids: set[str] = set()
    for r in restaurants:
        missing = _REQUIRED_RESTAURANT_FIELDS - set(r.keys())
        if missing:
            raise DatasetValidationError(
                f"Restaurant {r.get('id', '?')} missing fields: {sorted(missing)}"
            )
        _validate_record(RestaurantRecord, r)
        rid = str(r["id"])
        if not _RESTAURANT_ID_RE.match(rid):
            raise DatasetValidationError(f"Invalid restaurant ID format: {rid!r}")
        if rid in restaurant_ids:
            raise DatasetValidationError(f"Duplicate restaurant ID: {rid!r}")
        restaurant_ids.add(rid)

        if r["city"] not in cities_set:
            raise DatasetValidationError(f"Invalid city {r['city']!r} on {rid}")
        if r["cuisine"] not in cuisines_set:
            raise DatasetValidationError(f"Invalid cuisine {r['cuisine']!r} on {rid}")
        if not isinstance(r["is_open"], bool):
            raise DatasetValidationError(f"is_open must be bool on {rid}")
        if not _HOURS_RE.match(str(r["open_hours"])):
            raise DatasetValidationError(f"Invalid open_hours {r['open_hours']!r} on {rid}")
        if not (1 <= int(r["price_band"]) <= 4):
            raise DatasetValidationError(f"Invalid price_band {r['price_band']!r} on {rid}")
        if not (0.0 <= float(r["rating"]) <= 5.0):
            raise DatasetValidationError(f"Invalid rating {r['rating']!r} on {rid}")
        if is_description_flagged(str(r["description"]), str(r["cuisine"]), str(r["city"])):
            flagged_ids.add(rid)

    dish_ids: set[str] = set()
    per_restaurant: Counter[str] = Counter()
    for d in dishes:
        missing = _REQUIRED_DISH_FIELDS - set(d.keys())
        if missing:
            raise DatasetValidationError(
                f"Dish {d.get('id', '?')} missing fields: {sorted(missing)}"
            )
        _validate_record(DishRecord, d)
        did = str(d["id"])
        if not _DISH_ID_RE.match(did):
            raise DatasetValidationError(f"Invalid dish ID format: {did!r}")
        if did in dish_ids:
            raise DatasetValidationError(f"Duplicate dish ID: {did!r}")
        dish_ids.add(did)

        rid = str(d["restaurant_id"])
        if rid not in restaurant_ids:
            raise DatasetValidationError(f"Orphan dish {did} references unknown restaurant {rid}")
        per_restaurant[rid] += 1

        if d["veg_type"] not in veg_types_set:
            raise DatasetValidationError(f"Invalid veg_type {d['veg_type']!r} on {did}")
        if not isinstance(d["jain_friendly"], bool):
            raise DatasetValidationError(f"jain_friendly must be bool on {did}")
        if d["jain_friendly"] and d["veg_type"] != "veg":
            raise DatasetValidationError(f"jain_friendly dish {did} must have veg_type='veg'")
        if not (0 <= int(d["spice_level"]) <= 5):
            raise DatasetValidationError(f"Invalid spice_level {d['spice_level']!r} on {did}")
        if not (int(d["price"]) > 0):
            raise DatasetValidationError(f"Invalid price {d['price']!r} on {did}")
        if not (int(d["prep_minutes"]) > 0):
            raise DatasetValidationError(f"Invalid prep_minutes {d['prep_minutes']!r} on {did}")
        if not (0.0 <= float(d["rating"]) <= 5.0):
            raise DatasetValidationError(f"Invalid rating {d['rating']!r} on {did}")
        if not isinstance(d["allergens"], list):
            raise DatasetValidationError(f"allergens must be list on {did}")
        for allergen in d["allergens"]:
            if allergen not in allergens_set:
                raise DatasetValidationError(f"Invalid allergen {allergen!r} on {did}")

    wrong_counts = {
        rid: cnt for rid, cnt in per_restaurant.items() if cnt != EXPECTED_DISHES_PER_RESTAURANT
    }
    if wrong_counts or len(per_restaurant) != EXPECTED_RESTAURANT_COUNT:
        raise DatasetValidationError(
            f"Every restaurant must have {EXPECTED_DISHES_PER_RESTAURANT} dishes; "
            f"bad={wrong_counts}"
        )

    if check_csv and dataset_dir is not None:
        cross_check_csv(dataset_dir, restaurants, dishes)

    if flagged_ids != EXPECTED_FLAGGED_RESTAURANT_IDS:
        logger.warning(
            "unexpected_flagged_restaurants",
            expected=sorted(EXPECTED_FLAGGED_RESTAURANT_IDS),
            actual=sorted(flagged_ids),
        )
    else:
        logger.info("flagged_restaurants_verified", count=len(flagged_ids))

    return {
        "restaurants": len(restaurants),
        "dishes": len(dishes),
        "flagged_ids": sorted(flagged_ids),
    }


def cross_check_csv(
    dataset_dir: Path,
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
) -> None:
    """Verify CSV files match JSON record-for-record (SRS Chapter 10.1 & 10.5, DD-13)."""
    rest_csv = dataset_dir / "restaurants.csv"
    dish_csv = dataset_dir / "dishes.csv"
    if not rest_csv.is_file() or not dish_csv.is_file():
        raise DatasetValidationError(f"Missing CSV files in {dataset_dir}")

    with rest_csv.open(encoding="utf-8", newline="") as fh:
        rest_rows = list(csv.DictReader(fh))
    csv_rests = {row["id"]: row for row in rest_rows}
    if len(rest_rows) != len(restaurants) or len(csv_rests) != len(restaurants):
        raise DatasetValidationError("restaurants.csv count does not match restaurants.json")

    for r in restaurants:
        rid = str(r["id"])
        row = csv_rests.get(rid)
        if row is None:
            raise DatasetValidationError(f"Restaurant {rid} missing from restaurants.csv")
        if (
            row["name"] != r["name"]
            or row["city"] != r["city"]
            or row["cuisine"] != r["cuisine"]
            or row["description"] != r["description"]
            or float(row["lat"]) != float(r["lat"])
            or float(row["lng"]) != float(r["lng"])
            or float(row["rating"]) != float(r["rating"])
            or row["open_hours"] != r["open_hours"]
            or _parse_bool_str(row["is_open"], "is_open", rid) != r["is_open"]
            or int(row["price_band"]) != int(r["price_band"])
        ):
            raise DatasetValidationError(f"CSV mismatch for restaurant {rid}")

    with dish_csv.open(encoding="utf-8", newline="") as fh:
        dish_rows = list(csv.DictReader(fh))
    csv_dishes = {row["id"]: row for row in dish_rows}
    if len(dish_rows) != len(dishes) or len(csv_dishes) != len(dishes):
        raise DatasetValidationError("dishes.csv count does not match dishes.json")

    for d in dishes:
        did = str(d["id"])
        row = csv_dishes.get(did)
        if row is None:
            raise DatasetValidationError(f"Dish {did} missing from dishes.csv")
        csv_allergens = [a for a in row["allergens"].split(";") if a]
        if (
            row["restaurant_id"] != d["restaurant_id"]
            or row["name"] != d["name"]
            or row["veg_type"] != d["veg_type"]
            or _parse_bool_str(row["jain_friendly"], "jain_friendly", did) != d["jain_friendly"]
            or int(row["spice_level"]) != int(d["spice_level"])
            or csv_allergens != list(d["allergens"])
            or int(row["price"]) != int(d["price"])
            or int(row["prep_minutes"]) != int(d["prep_minutes"])
            or float(row["rating"]) != float(d["rating"])
        ):
            raise DatasetValidationError(f"CSV mismatch for dish {did}")


def load_json_records(dataset_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load restaurants.json and dishes.json from dataset_dir."""
    rest_path = dataset_dir / "restaurants.json"
    dish_path = dataset_dir / "dishes.json"
    if not rest_path.is_file() or not dish_path.is_file():
        raise DatasetValidationError(f"Dataset JSON files not found in {dataset_dir}")

    try:
        restaurants = json.loads(rest_path.read_text(encoding="utf-8"))
        dishes = json.loads(dish_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetValidationError(f"Invalid dataset JSON: {exc}") from exc

    if (
        not isinstance(restaurants, list)
        or not isinstance(dishes, list)
        or not all(isinstance(row, dict) for row in restaurants + dishes)
    ):
        raise DatasetValidationError("Dataset JSON files must contain top-level arrays")

    return restaurants, dishes
