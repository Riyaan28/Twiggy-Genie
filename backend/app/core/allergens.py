"""Normalize user-provided allergen aliases according to section 22.2."""

from __future__ import annotations

from collections.abc import Sequence

_ALIASES: dict[str, tuple[str, ...]] = {}
for canonical, aliases in {
    "peanut": "peanut|peanuts|groundnut|groundnuts|moongfali|mungfali",
    "tree_nut": "tree nut|tree nuts|tree_nut|almond|cashew|walnut|pistachio|hazelnut|kaju|badam",
    "dairy": "dairy|milk|lactose|doodh",
    "gluten": "gluten|wheat|maida",
    "soy": "soy|soya|soybean",
    "egg": "egg|eggs|anda",
    "shellfish": "shellfish|prawn|prawns|shrimp|crab|lobster|jhinga|seafood",
}.items():
    for alias in aliases.split("|"):
        _ALIASES[alias] = (canonical,)
_ALIASES["nut"] = _ALIASES["nuts"] = ("peanut", "tree_nut")


def normalize_allergens(raw: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
    canonical: set[str] = set()
    unknown: list[str] = []
    warnings: list[str] = []
    for value in raw:
        key = value.strip().lower()
        if key not in _ALIASES:
            unknown.append(value.strip())
            warnings.append(f"Unrecognized allergen: {value.strip()}")
        else:
            canonical.update(_ALIASES[key])
            if key == "seafood":
                warnings.append("fish allergies cannot be verified from this data")
    return sorted(canonical), unknown, warnings
