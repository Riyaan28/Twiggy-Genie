"""Phase 6 deterministic agent acceptance tests."""

from typing import Any

import pytest

from app.agent.edges import recover, route_after_gate, route_after_route
from app.agent.graph import build_graph
from app.agent.policies.decisions import confirmation, sniff
from app.agent.state import GenieState


class FakeLLM:
    def __init__(
        self,
        output: str = (
            '{"action":"search_order","dish_terms":["dosa"],"commitment":"browse","confidence":0.9}'
        ),
    ) -> None:
        self.output = output
        self.calls = 0

    async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str:
        self.calls += 1
        return self.output


def test_frozen_topology_and_routing() -> None:
    graph = build_graph()
    assert set(graph.nodes) == {
        "load_and_sniff",
        "understand",
        "route",
        "clarify_gate",
        "act",
        "human_gate",
        "place",
        "respond",
    }
    assert route_after_route({"plan": {"branch": "search_order"}}) == "clarify_gate"
    assert route_after_route({"plan": {"branch": "stray_confirm"}}) == "respond"
    assert route_after_gate({"gate": {"decision": "approve", "stage": "approval"}}) == "place"
    assert route_after_gate({"gate": {"decision": "approve", "stage": "ack"}}) == "human_gate"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("yes", "approve"),
        ("haan kar do", "approve"),
        ("yes but add lassi", "modify"),
        ("nahi", "decline"),
        ("maybe", "modify"),
    ],
)
def test_confirmation_grammar(text: str, expected: str) -> None:
    assert confirmation(text) == expected


def test_sniff_is_deterministic_and_safety_overlay() -> None:
    result = sniff("I want dosa for two under ₹350, allergic to peanuts, no onion")
    assert result["allergens"] == ["peanut"]
    assert result["quantity"] == 2
    assert result["budget"] == 350
    assert result["unsupported"] == ["onion"]
    assert result["order"] is True
    assert "cnf_" not in str(result)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"error": None}, "continue"),
        ({"error": {"code": "DB_UNAVAILABLE"}, "recovery_attempts": 0}, "retry_act"),
        ({"error": {"code": "DB_UNAVAILABLE"}, "recovery_attempts": 2}, "give_up"),
        ({"error": {"code": "CONFIRMATION_STALE"}, "recovery_attempts": 0}, "re_preview"),
        ({"error": {"code": "UNRESOLVED_REFERENCE"}, "recovery_attempts": 0}, "ask"),
    ],
)
def test_recovery_table(state: dict[str, Any], expected: str) -> None:
    assert recover(GenieState(**state), "act") == expected  # type: ignore[typeddict-item]
