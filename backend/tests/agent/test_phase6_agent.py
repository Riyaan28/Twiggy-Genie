"""Phase 6 deterministic agent acceptance tests."""

from typing import Any, cast
from uuid import uuid4

import pytest

from app.agent.deps import Deps
from app.agent.edges import recover, route_after_gate, route_after_route
from app.agent.graph import build_graph
from app.agent.nodes.act import candidates
from app.agent.nodes.clarify_gate import clarify_gate
from app.agent.policies.decisions import confirmation, sniff
from app.agent.state import GenieState
from app.core.clock import FakeClock
from app.core.context import CallerContext
from app.services.context_loader import ContextLoader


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
        return self.output if structured else "Hello!"


class FakeLoader:
    async def load(self, caller: CallerContext) -> dict[str, Any]:
        return {
            "profile_view": {
                "diet": None,
                "allergens": [],
                "city": None,
                "default_budget": None,
                "diet_unset": True,
                "has_coords": False,
            },
            "cart_view": {"items": []},
            "latest_order_id": None,
        }


class FakeGateway:
    async def call(self, name: str, args: dict[str, Any], caller: CallerContext) -> dict[str, Any]:
        raise AssertionError("Smalltalk should not call tools.")


class SearchGateway:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, name: str, args: dict[str, Any], caller: CallerContext) -> dict[str, Any]:
        self.calls.append((name, args))
        return {"restaurants": []}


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


async def test_graph_nodes_receive_runtime_dependencies() -> None:
    caller = CallerContext(user_id=str(uuid4()), token_id="test", kind="session")
    llm = FakeLLM('{"action":"smalltalk","confidence":0.9}')
    deps = Deps(
        caller=caller,
        loader=cast(ContextLoader, FakeLoader()),
        gateway=FakeGateway(),
        llm=llm,
        clock=FakeClock(),
    )

    result = (
        await build_graph()
        .compile()
        .ainvoke(
            {"conversation_id": str(uuid4()), "user_id": caller.user_id, "text": "Hello"},
            context=deps,
        )
    )

    assert result["assistant_message"] == "What would you like to eat?"
    assert llm.calls == 1


async def test_candidates_use_message_city_when_profile_has_none() -> None:
    caller = CallerContext(user_id=str(uuid4()), token_id="test", kind="session")
    gateway = SearchGateway()
    deps = Deps(
        caller=caller,
        loader=cast(ContextLoader, FakeLoader()),
        gateway=gateway,
        llm=FakeLLM(),
        clock=FakeClock(),
    )
    state: GenieState = {
        "intent": {"city": "Pune"},
        "profile_view": {"city": None},
        "session_exclusions": set(),
    }

    assert await candidates(state, deps) == []
    assert gateway.calls[0][1]["city"] == "Pune"


async def test_clarify_city_before_search_when_profile_has_none() -> None:
    result = await clarify_gate(
        {
            "plan": {"branch": "recommend"},
            "intent": {"dish_terms": ["dosa"]},
            "profile_view": {"city": None},
        }
    )

    assert result["pending_question"]["slot"] == "city"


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


@pytest.mark.parametrize(
    "message",
    ["mujhe bhuk lgri hai", "any street food in Mumbai", "I want to eat something spicy under 500"],
)
async def test_screenshot_requests_produce_hindi_cards(message: str) -> None:
    class Loader(FakeLoader):
        async def load(self, caller: CallerContext) -> dict[str, Any]:
            data = await super().load(caller)
            data["profile_view"].update(city="Mumbai", diet="veg", diet_unset=False)
            return data

    class MenuGateway:
        async def call(
            self, name: str, args: dict[str, Any], caller: CallerContext
        ) -> dict[str, Any]:
            if name == "search_restaurants":
                assert args["city"] == "Mumbai"
                return {"restaurants": [{"id": "R001", "name": "Test kitchen"}]}
            if name == "get_recommendations":
                if args.get("city"):
                    assert args["city"] == "Mumbai"
                return {
                    "dishes": [
                        {
                            "id": "D0001",
                            "restaurant_id": "R001",
                            "name": "Dosa",
                            "price": 150,
                            "eta_minutes": 20,
                            "rating": 4.5,
                            "spice_level": 3,
                            "veg_type": "veg",
                            "allergens": [],
                            "eligible": True,
                        }
                    ]
                }
            assert name == "get_menu"
            return {
                "dishes": [
                    {
                        "id": "D0001",
                        "name": "Dosa",
                        "price": 150,
                        "eta_minutes": 20,
                        "rating": 4.5,
                        "spice_level": 3,
                        "veg_type": "veg",
                        "allergens": [],
                        "eligible": True,
                    }
                ]
            }

    caller = CallerContext(user_id=str(uuid4()), token_id="test", kind="session")
    deps = Deps(
        caller,
        cast(ContextLoader, Loader()),
        MenuGateway(),
        FakeLLM('{"action":"unclear"}'),
        FakeClock(),
    )
    result = (
        await build_graph()
        .compile()
        .ainvoke({"text": message, "language_hint": "hi", "user_id": caller.user_id}, context=deps)
    )
    assert result["cards"][0]["dish_id"] == "D0001"
    assert "व्यंजन" in result["assistant_message"]
