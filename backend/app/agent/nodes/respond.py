"""Facts-first response with a deterministic fallback."""

import re
from typing import Any

from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.policies.decisions import clean_text
from app.agent.state import GenieState


def _fact_names(value: Any) -> list[str]:
    names: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"name", "restaurant_name"} and isinstance(item, str) and item.strip():
                names.append(item.strip())
            else:
                names.extend(_fact_names(item))
    elif isinstance(value, list):
        for item in value:
            names.extend(_fact_names(item))
    return names


def names_preserved(reply: str, facts: dict[str, Any]) -> bool:
    """Reject a reply that partially mentions a known menu or restaurant name."""
    folded = reply.casefold()
    for name in _fact_names(facts):
        name_folded = name.casefold()
        if name_folded in folded:
            continue
        words = name_folded.split()
        if len(words) > 1 and any(
            " ".join(words[:size]) in folded for size in range(2, len(words))
        ):
            return False
    return True


def template(state: GenieState) -> str:
    error = state.get("error") or {}
    style = state.get("reply_style", "en")
    if error:
        return str(
            error.get("message")
            or (
                "Samajh nahi aaya, dobara bolein?"
                if style != "en"
                else "I couldn't complete that request."
            )
        )
    facts = state.get("facts", {})
    if "question" in facts:
        return str(facts["question"])
    if state.get("preview_card"):
        return (
            "Yeh aapka order preview hai. Place karne ke liye haan boliye."
            if style != "en"
            else "Here is your order preview. Please approve it to place the order."
        )
    order_view = state.get("order_view") or {}
    if order_view:
        return (
            f"Aapka order {order_view.get('status', 'ready')} hai."
            if style != "en"
            else f"Your order is {order_view.get('status', 'ready')}."
        )
    if facts.get("options"):
        return (
            "Aapki preferences ke hisaab se kuch options mile."
            if style != "en"
            else "I found a few options that fit your preferences."
        )
    if facts.get("cart"):
        return "Aapka cart update ho gaya." if style != "en" else "Your cart has been updated."
    return "Aap kya khana chahenge?" if style != "en" else "What would you like to eat?"


async def respond(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context
    fallback = template(state)
    reply_style = state.get("reply_style", "en")
    facts = state.get("facts", {})
    if not facts and not state.get("preview_card") and not state.get("order_view"):
        return {"assistant_message": fallback, "cards": []}
    if facts.get("options") or facts.get("cart") or facts.get("order") or state.get("preview_card"):
        cards = [state["preview_card"]] if state.get("preview_card") else []
        if not cards and facts.get("options"):
            cards = [
                {
                    **{
                        key: option.get(key)
                        for key in (
                            "veg_type",
                            "allergens",
                            "spice_level",
                            "rating",
                            "prep_minutes",
                        )
                    },
                    "type": "dish",
                    "dish_id": option.get("id"),
                    "name": option.get("name"),
                    "restaurant_name": option.get("restaurant_name"),
                    "price": option.get("price"),
                    "eta_minutes": option.get("eta_minutes"),
                    "eligible": option.get("eligible", True),
                }
                for option in facts["options"][:3]
            ]
        return {"assistant_message": fallback, "cards": cards}
    try:
        result = await deps.llm.complete(
            [
                {
                    "role": "system",
                    "content": (
                        "Use only the supplied facts. Never invent numbers or IDs. "
                        f"Reply exclusively in the requested style: {reply_style}. "
                        "Keep dish and restaurant names exactly as supplied."
                    ),
                },
                {"role": "user", "content": str(state.get("facts", {}))},
            ],
            structured=False,
        )
        result = clean_text(result)
        numbers = re.findall(r"\d+", result)
        allowed = set(re.findall(r"\d+", str(state.get("facts", {}))))
        message = (
            result
            if all(number in allowed for number in numbers)
            and names_preserved(result, state.get("facts", {}))
            and (reply_style == "en" or not result.isascii())
            else fallback
        )
    except Exception:
        message = fallback
    cards = [state["preview_card"]] if state.get("preview_card") else []
    if not cards and facts.get("options"):
        cards = [
            {
                "type": "dish",
                "dish_id": option.get("id"),
                "name": option.get("name"),
                "restaurant_name": option.get("restaurant_name"),
                "price": option.get("price"),
                "eta_minutes": option.get("eta_minutes"),
                "eligible": option.get("eligible", True),
            }
            for option in facts["options"][:3]
        ]
    return {
        "assistant_message": message,
        "cards": cards,
    }
