"""Deterministic text, safety and confirmation policies."""

import re
from typing import Any, Literal

from app.agent.lexicon import Language, detect_language, has_order_verb, normalize, quantity_word
from app.core.allergens import normalize_allergens

_CONFIRM = {
    "yes",
    "yes confirm",
    "confirm",
    "place it",
    "haan",
    "haan kar do",
    "ok place the order",
    "हाँ",
    "हां",
    "हाँ कर दो",
}
_DECLINE = {"no", "no thanks", "decline", "nahi", "nahin", "नहीं", "नही"}
_SENSITIVE = re.compile(r"(?i)\b(?:cnf_|tg_)[A-Za-z0-9_-]+")
_STRENGTH = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
_ALLERGIES = (
    "nuts?",
    "peanuts?",
    "groundnuts?",
    "moongfali",
    "tree nuts?",
    "cashew",
    "almond",
    "dairy",
    "milk",
    "lactose",
    "gluten",
    "wheat",
    "soy",
    "soya",
    "eggs?",
    "shellfish",
    "seafood",
    "prawns?",
    "shrimp",
    "crab",
    "lobster",
)


def clean_text(text: str) -> str:
    return _SENSITIVE.sub("[redacted]", text)


def confirmation(text: str) -> Literal["approve", "decline", "modify"]:
    normalized = " ".join(normalize(text).casefold().rstrip(".!?।").split())
    if normalized in _CONFIRM:
        return "approve"
    if normalized in _DECLINE:
        return "decline"
    return "modify"


def sniff(text: str, language_hint: Language | None = None) -> dict[str, Any]:
    text = normalize(text)
    lower = text.casefold()
    prefix = r"(?:allergic to|allergy to|no|without|avoid|exclude)"
    term = "(?:" + "|".join(_ALLERGIES) + ")"
    raw = []
    for match in re.finditer(rf"\b{prefix}\s+({term}(?:\s*(?:,|and|or)\s*{term})*)\b", lower):
        raw.extend(re.split(r"\s*(?:,|\band\b|\bor\b)\s*", match[1]))
    raw.extend(re.findall(rf"\b({term})\s+(?:allergy|nahi)\b", lower))
    allergens, _, _ = normalize_allergens(raw)
    budget = re.search(
        r"(?:\bunder|\bbelow|\bupto|\bup to|₹|\brs\.?|\bse kam)\s*([0-9]{1,6})(?![0-9])", lower
    )
    budget = budget or re.search(r"\b([0-9]{1,6})\s+(?:ke under|ke andar|se kam|tak)\b", lower)
    qty = quantity_word(lower)
    unsupported = re.findall(r"\b(?:without|no|avoid)\s+(onions?|garlic|sugar|oil)\b", lower)
    diet = next(
        (
            name
            for pattern, name in (
                (r"\bjain\b", "jain"),
                (r"\beggetarian\b", "eggetarian"),
                (r"\bnon[\s-]?(?:vegetarian|veg)\b", "nonveg"),
                (r"\b(?:vegetarian|veg)\b", "veg"),
            )
            if re.search(pattern, lower)
        ),
        None,
    )
    return {
        "allergens": allergens,
        "unsupported": unsupported,
        "diet": diet,
        "budget": min(100000, int(budget[1])) if budget and int(budget[1]) > 0 else None,
        "quantity": qty if qty and qty <= 50 else None,
        "oversized": qty is not None and qty > 20,
        "order": bool(has_order_verb(lower)),
        "approval": confirmation(text),
        "language": detect_language(text, language_hint),
    }


def stricter(*diets: str | None) -> str | None:
    known = [diet for diet in diets if diet is not None and diet in _STRENGTH]
    return max(known, key=_STRENGTH.__getitem__) if known else None


def allowed(dish: dict[str, Any], diet: str | None, exclusions: set[str]) -> bool:
    kinds = {
        "jain": {"veg"},
        "veg": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }
    return bool(
        dish.get("eligible")
        and dish.get("veg_type") in kinds[diet or "veg"]
        and (diet != "jain" or dish.get("jain_friendly"))
        and not exclusions.intersection(dish.get("allergens", []))
    )
