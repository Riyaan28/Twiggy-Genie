"""Choose one clarification before an action."""

from typing import Any

from app.agent.state import GenieState


def question(slot: str, text: str, **values: Any) -> dict[str, Any]:
    return {"pending_question": {"slot": slot, "text": text, **values}, "facts": {"question": text}}


async def clarify_gate(state: GenieState) -> dict[str, Any]:
    plan, intent = state.get("plan", {}), state.get("intent", {})
    branch = plan.get("branch", "clarify")
    profile = state.get("profile_view", {})
    writes_cart = branch in {
        "checkout",
        "cart_edit",
        "usual",
        "new_cart_ok",
        "diet_cart_ok",
        "option_choice",
        "replacement_choice",
        "add_item",
    } or (branch == "search_order" and plan.get("commitment") == "order")
    if writes_cart and profile.get("diet_unset", True):
        return question("diet", "Which diet should I use? Set your diet in your profile first.")
    looks_up_menu = branch in {"recommend", "search_order"} or (
        branch == "add_item" and bool(intent.get("dish_terms"))
    )
    if looks_up_menu and not (profile.get("city") or intent.get("city")):
        return question("city", "Which city should I search in?")
    if branch == "add_item" and "quantity" in intent.get("ambiguity", []):
        return question("quantity", "How many portions would you like to add?", intent=intent)
    if branch == "add_item" and intent.get("ambiguity"):
        return question("add_target", "Which item should I add? Tell me its item number.")
    if branch == "cancel":
        order_id = state.get("latest_order_id")
        if order_id:
            return question(
                "confirm_cancel", "Do you want to cancel your latest order?", order_id=order_id
            )
        return question("order", "Which order would you like to cancel?")
    if branch == "cart_edit" and not (
        state.get("cart_view", {}).get("items") or state.get("candidates")
    ):
        return question("target_item", "Which dish would you like to change?", intent=intent)
    if branch == "cart_edit" and intent.get("ambiguity"):
        return question("target_item", "Which dish would you like to change?", intent=intent)
    if (
        branch == "cart_edit"
        and intent.get("action") == "set_quantity"
        and not intent.get("quantity")
    ):
        return question("quantity", "How many portions would you like?", intent=intent)
    if state.get("sniffed", {}).get("oversized") or (intent.get("quantity") or 0) > 20:
        return question("quantity", "How many portions would you like, up to 20 per dish?")
    if branch == "clarify" and not (
        intent.get("dish_terms")
        or intent.get("cuisine")
        or intent.get("max_total")
        or intent.get("diet_stated")
    ):
        return question("craving", "What are you in the mood for?")
    pending = (state.get("pending_question") or {}).get("slot")
    if pending and pending != branch:
        return {"pending_question": None}
    return {}
