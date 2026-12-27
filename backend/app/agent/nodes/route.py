"""Map validated intent to a code-owned branch."""

from typing import Any

from app.agent.state import GenieState

BRANCHES = {
    "smalltalk": "converse",
    "search_order": "search_order",
    "more_options": "more_options",
    "add_item": "add_item",
    "recommend": "recommend",
    "track_order": "track",
    "cancel_order": "cancel",
    "checkout": "checkout",
    "set_quantity": "cart_edit",
    "add_more": "cart_edit",
    "remove_item": "cart_edit",
    "replace_item": "cart_edit",
    "repeat_last_order": "usual",
    "group_order": "group",
}


async def route(state: GenieState) -> dict[str, Any]:
    intent = state.get("intent", {})
    action = intent.get("action")
    observed = state.get("sniffed", {})
    slot = (state.get("pending_question") or {}).get("slot")
    branch = BRANCHES.get(str(action), "clarify")
    if branch == "recommend" and intent.get("dish_terms"):
        branch = "search_order"
    if intent.get("modification") and state.get("cart_view", {}).get("items"):
        branch = "cart_edit"
    if action == "confirm":
        if observed.get("approval") == "approve" and slot in (
            "new_cart_ok",
            "confirm_cancel",
            "replacement_choice",
            "diet_cart_ok",
        ):
            branch = slot
        else:
            branch = "stray_confirm"
    if action == "decline" and observed.get("approval") == "decline":
        branch = "decline"
    if (
        slot == "option_choice"
        and action in {"search_order", "add_item"}
        and any(
            ref.get("kind") in {"ordinal", "item_number"} for ref in intent.get("references", [])
        )
    ):
        branch = "option_choice"
    commitment = "order" if intent.get("commitment") == "order" else "browse"
    if action == "recommend":
        commitment = "browse"
    result: dict[str, Any] = {"plan": {"branch": branch, "commitment": commitment}}
    if branch in {"converse", "stray_confirm"}:
        result["pending_question"] = None
    return result
