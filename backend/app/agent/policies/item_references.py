"""Resolve only items that were displayed in this conversation or are in its cart."""

import re
from typing import Any

from app.agent.lexicon import normalize
from app.agent.policies.ranking import matches
from app.agent.state import GenieState

_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_NUMBER = re.compile(
    r"\bitem\s+(?:number\s+|no\.?\s*|#\s*)?(\d+|"
    + "|".join(_NUMBER_WORDS)
    + r")\b|(?<!\w)#\s*(\d+)\b",
    re.IGNORECASE,
)


def item_numbers(text: str) -> list[tuple[int, tuple[int, int]]]:
    result = []
    for match in _NUMBER.finditer(normalize(text)):
        value = (match[1] or match[2]).casefold()
        number = _NUMBER_WORDS[value] if value in _NUMBER_WORDS else int(value)
        result.append((number, match.span()))
    return result


def display_items(
    state: GenieState, options: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    ledger = dict(state.get("shown_items", {}))
    by_id = {item["id"]: number for number, item in ledger.items()}
    ids: list[str] = []
    for dish in options:
        dish_id = dish.get("id")
        if not dish_id:
            continue
        number = by_id.get(dish_id)
        if number is None:
            number = str(len(ledger) + 1)
            by_id[dish_id] = number
        ledger[number] = {
            "id": dish_id,
            "restaurant_id": dish.get("restaurant_id"),
            "name": dish.get("name"),
            "max_total": state.get("intent", {}).get("max_total"),
        }
        ids.append(number)
    return ledger, ids


def resolve(state: GenieState, *, adding: bool = False) -> dict[str, Any] | None:
    intent = state.get("intent", {})
    ledger = state.get("shown_items", {})
    latest = state.get("displayed_options", [])
    cart = state.get("cart_view", {})
    cart_items = {
        line["dish_id"]: {
            "id": line["dish_id"],
            "name": line["name"],
            "restaurant_id": cart.get("restaurant_id"),
            "quantity": line["quantity"],
        }
        for line in cart.get("items", [])
    }
    numbered = [
        ref for ref in intent.get("references", []) if ref.get("kind") in {"ordinal", "item_number"}
    ]
    if numbered:
        if len(numbered) != 1:
            return None
        index = numbered[0].get("index")
        if not index:
            return None
        if numbered[0]["kind"] == "ordinal":
            if index > len(latest):
                return None
            key = latest[index - 1]
        else:
            key = str(index)
        option = ledger.get(key)
        if not option:
            return None
        return option if adding else cart_items.get(option["id"])

    names = intent.get("dish_terms", []) or [
        ref["text"]
        for ref in intent.get("references", [])
        if ref.get("kind") == "name" and ref.get("text")
    ]
    if names:
        pool = {
            **cart_items,
            **({ledger[n]["id"]: ledger[n] for n in latest if n in ledger} if adding else {}),
        }
        found = [
            item
            for item in pool.values()
            if matches(item["name"] or "", names) or item["id"].casefold() in names
        ]
        return found[0] if len(found) == 1 else None
    if adding:
        pointed = any(ref.get("kind") in {"it", "that"} for ref in intent.get("references", []))
        return ledger.get(latest[0]) if pointed and len(latest) == 1 else None
    known = state.get("last_touched_dish_id")
    if known in cart_items:
        return cart_items[known]
    return next(iter(cart_items.values())) if len(cart_items) == 1 else None
