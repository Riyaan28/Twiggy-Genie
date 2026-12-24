"""Facts-first response with a deterministic fallback."""

import re
from typing import Any

from app.agent.deps import Deps
from app.agent.policies.decisions import clean_text
from app.agent.state import GenieState


def template(state: GenieState) -> str:
    error = state.get("error") or {}
    if error:
        return str(error.get("message") or "I couldn't complete that request.")
    facts = state.get("facts", {})
    if "question" in facts:
        return str(facts["question"])
    if state.get("preview_card"):
        return "Here is your order preview. Please approve it to place the order."
    order_view = state.get("order_view") or {}
    if order_view:
        return f"Your order is {order_view.get('status', 'ready')}."
    if facts.get("options"):
        return "I found a few options that fit your preferences."
    if facts.get("cart"):
        return "Your cart has been updated."
    return "What would you like to eat?"


async def respond(state: GenieState, deps: Deps) -> dict[str, Any]:
    fallback = template(state)
    try:
        result = await deps.llm.complete(
            [
                {
                    "role": "system",
                    "content": "Use only the supplied facts. Never invent numbers or IDs.",
                },
                {"role": "user", "content": str(state.get("facts", {}))},
            ],
            structured=False,
        )
        result = clean_text(result)
        numbers = re.findall(r"d+", result)
        allowed = set(re.findall(r"d+", str(state.get("facts", {}))))
        message = result if all(number in allowed for number in numbers) else fallback
    except Exception:
        message = fallback
    return {
        "assistant_message": message,
        "cards": [state["preview_card"]] if state.get("preview_card") else [],
    }
