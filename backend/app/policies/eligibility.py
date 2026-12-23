"""The shared, deterministic eligibility policy."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.policies.eta import within_hours


class PolicyDish(Protocol):
    @property
    def allergen_data_known(self) -> bool: ...
    @property
    def allergens_raw(self) -> Sequence[str]: ...
    @property
    def veg_type(self) -> str: ...
    @property
    def jain_friendly(self) -> bool: ...
    @property
    def price(self) -> int: ...


class PolicyRestaurant(Protocol):
    @property
    def is_open(self) -> bool: ...
    @property
    def open_hours(self) -> str: ...


@dataclass(frozen=True)
class Subject:
    diet: str | None
    allergens: frozenset[str]
    extra_allergens: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Block:
    code: str
    allergen: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class Eligibility:
    blocked_by: tuple[Block, ...]

    @property
    def eligible(self) -> bool:
        return not self.blocked_by


def is_eligible(
    dish: PolicyDish,
    restaurant: PolicyRestaurant,
    subject: Subject,
    now: datetime,
    *,
    strict_open_hours: bool = False,
) -> Eligibility:
    blocked: list[Block] = []
    allergens = subject.allergens | subject.extra_allergens
    if allergens and not dish.allergen_data_known:
        blocked.append(Block("ALLERGEN_DATA_UNKNOWN"))
    for allergen in sorted(allergens.intersection(dish.allergens_raw)):
        blocked.append(Block("ALLERGEN_BLOCKED", allergen=allergen))
    diet = subject.diet or "veg"
    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }
    if dish.veg_type not in allowed.get(diet, set()):
        blocked.append(Block("DIET_BLOCKED", detail=dish.veg_type))
    if diet == "jain" and not dish.jain_friendly:
        blocked.append(Block("DIET_BLOCKED", detail="jain"))
    if not restaurant.is_open:
        blocked.append(Block("RESTAURANT_CLOSED"))
    elif strict_open_hours and not within_hours(restaurant.open_hours, now):
        blocked.append(Block("RESTAURANT_CLOSED", detail="hours"))
    if dish.price <= 0:
        blocked.append(Block("DISH_UNAVAILABLE"))
    return Eligibility(tuple(blocked))
