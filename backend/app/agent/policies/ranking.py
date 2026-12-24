"""Filter and score safe catalogue candidates."""

from typing import Any


def matches(name: str, terms: list[str]) -> bool:
    folded = name.casefold()
    return any(term.casefold() in folded for term in terms) if terms else True


def score(
    dish: dict[str, Any],
    *,
    price_cap: int | None,
    eta_cap: int | None,
    cuisine_match: bool,
    term_match: bool,
    spice_fit: bool,
) -> tuple[float, float, int, str]:
    price, eta, rating = dish["price"], dish["eta_minutes"], dish["rating"]
    price_fit = max(0.0, 1 - price / price_cap) if price_cap else 0.0
    eta_margin = max(0.0, 1 - eta / eta_cap) if eta_cap else 0.0
    total = (
        3 * term_match + 1.5 * cuisine_match + spice_fit + price_fit + eta_margin + 0.5 * rating / 5
    )
    return -total, -rating, price, dish["id"]
