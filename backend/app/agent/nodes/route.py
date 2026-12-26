"""Map validated intent to a code-owned branch."""

from typing import Any

from app.agent.state import GenieState

BRANCHES = {
    "smalltalk": "converse",
    "search_order": "search_order",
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
    if intent.get("modification") and state.get("cart_view", {}).get("items"):
        branch = "cart_edit"
    if action == "confirm":
        if observed.get("approval") == "approve" and slot in (
            "new_cart_ok",
            "confirm_cancel",
            "replacement_choice",
        ):
            branch = slot
        else:
            branch = "stray_confirm"
    if action == "decline" and observed.get("approval") == "decline":
        branch = "decline"
    commitment = (
        "order"
        if observed.get("order")
        or (
            intent.get("dish_terms")
            and (intent.get("quantity") or "please" in state.get("text", "").casefold())
        )
        else "browse"
    )
    if branch == "recommend" or "want to eat" in state.get("text", "").lower():
        commitment = "browse"
    return {"plan": {"branch": branch, "commitment": commitment}}
