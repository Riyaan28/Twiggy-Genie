"""Domain constants and vocabularies (SRS Chapters 8.3, 10, and 11)."""

from __future__ import annotations

SPICY_MIN: int = 3
VERY_SPICY_MIN: int = 4
MILD_MAX: int = 1
HIGH_VALUE_THRESHOLD: int = 2000
MAX_QTY_PER_LINE: int = 20
MAX_UNITS: int = 50
SPEED_KMPH: float = 30.0
CIRCUITY: float = 1.3
MAX_REQUEST_BODY_BYTES: int = 1_048_576  # 1 MiB default body limit

DATASET_VERSION: str = "twiggy_genie_v1"

CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
)

CUISINES: tuple[str, ...] = (
    "South Indian",
    "Chinese",
    "Street Food",
    "Healthy",
    "North Indian",
    "Seafood",
    "Biryani",
    "Desserts",
)

DIETS: tuple[str, ...] = (
    "veg",
    "nonveg",
    "jain",
    "eggetarian",
)

VEG_TYPES: tuple[str, ...] = (
    "veg",
    "egg",
    "nonveg",
)

# Exact vocabulary from dataset and SRS Chapter 11 DDL CHECK constraints.
ALLERGENS: tuple[str, ...] = (
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
)

# Mean (lat, lng) of the 20 restaurants per city (SRS Chapter 10.6).
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9680, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.0590, 72.8782),
    "Pune": (18.5116, 73.8745),
}

EXPECTED_FLAGGED_RESTAURANT_IDS: frozenset[str] = frozenset(
    {"R007", "R077", "R023", "R058", "R118", "R041", "R096", "R111"}
)
