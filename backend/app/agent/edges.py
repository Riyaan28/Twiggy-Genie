"""Frozen graph routing and bounded recovery."""

from typing import Literal

from app.agent.state import GenieState


def recover(
    state: GenieState, node: str
) -> Literal[
    "continue", "retry_act", "retry_place", "re_preview", "give_up", "ask", "explain_and_offer"
]:
    error = (state.get("error") or {}).get("code")
    attempts = state.get("recovery_attempts", 0)
    if not error:
        return "continue"
    if error in {"DB_UNAVAILABLE", "DB_CONFLICT", "MCP_TRANSPORT_ERROR"} and attempts < 2:
        return "retry_place" if node == "place" else "retry_act"
    if (
        error in {"CONFIRMATION_EXPIRED", "CONFIRMATION_STALE", "CONFIRMATION_SUPERSEDED"}
        and attempts < 2
    ):
        return "re_preview"
    if error == "UNRESOLVED_REFERENCE":
        return "ask"
    if error in {
        "ALLERGEN_BLOCKED",
        "DIET_BLOCKED",
        "BUDGET_EXCEEDED",
        "RESTAURANT_CLOSED",
        "DISH_NOT_FOUND",
        "PRICE_CHANGED",
        "CART_RESTAURANT_MISMATCH",
    }:
        return "explain_and_offer"
    return "give_up"


def route_after_route(state: GenieState) -> str:
    return (
        "respond"
        if state.get("plan", {}).get("branch") in {"converse", "refuse", "stray_confirm"}
        else "clarify_gate"
    )


def route_after_clarify(state: GenieState) -> str:
    return "respond" if state.get("facts", {}).get("question") else "act"


def route_after_act(state: GenieState) -> str:
    if state.get("preview_card") and not state.get("error"):
        return "human_gate"
    return "respond"


def route_after_gate(state: GenieState) -> str:
    decision = (state.get("gate") or {}).get("decision")
    gate = state.get("gate") or {}
    if gate.get("stage") == "ack" and not gate.get("ack_given") and decision in (None, "approve"):
        return "human_gate"
    if decision == "approve":
        return "place"
    if decision == "modify":
        return "understand"
    return "respond"
