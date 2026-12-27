"""Phase 6 deterministic agent acceptance tests."""

import json
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.edges import recover, route_after_gate, route_after_route
from app.agent.graph import build_graph
from app.agent.llm.router import LlmRouter
from app.agent.nodes.act import candidates
from app.agent.nodes.clarify_gate import clarify_gate
from app.agent.nodes.respond import respond
from app.agent.nodes.understand import understand
from app.agent.policies.decisions import confirmation, sniff
from app.agent.state import GenieState
from app.core.clock import FakeClock
from app.core.config import Settings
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


class RecordingLLM(FakeLLM):
    def __init__(self, output: str) -> None:
        super().__init__(output)
        self.prompt: dict[str, Any] = {}

    async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str:
        self.prompt = json.loads(messages[1]["content"])
        return self.output


def runtime_with(llm: RecordingLLM) -> Runtime[Deps]:
    return Runtime(
        context=Deps(
            CallerContext(user_id=str(uuid4()), token_id="test", kind="session"),
            cast(ContextLoader, FakeLoader()),
            FakeGateway(),
            llm,
            FakeClock(),
        )
    )


async def test_contextual_intent_gets_dialogue_roles_and_pending_question() -> None:
    llm = RecordingLLM('{"action":"search_order","city":"Pune"}')
    text = "Pune mein"
    result = await understand(
        {
            "text": text,
            "sniffed": sniff(text),
            "intent": {"action": "search_order", "dish_terms": ["dosa"], "max_total": 350},
            "pending_question": {"slot": "city", "text": "Which city should I search in?"},
            "messages": [
                HumanMessage(content="Dosa under 350"),
                AIMessage(content="Which city should I search in?"),
                HumanMessage(content=text),
            ],
        },
        runtime_with(llm),
    )
    assert llm.prompt["history"] == [
        {"role": "user", "content": "Dosa under 350"},
        {"role": "assistant", "content": "Which city should I search in?"},
    ]
    assert llm.prompt["awaiting"]["text"] == "Which city should I search in?"
    assert result["intent"]["dish_terms"] == ["dosa"]
    assert result["intent"]["max_total"] == 350


@pytest.mark.parametrize(
    "reply",
    [
        "Paneer Butter Masala at Spice Kitchen is ₹250.",
        "Paneer Butter Masala ₹250 mein mil raha hai, Spice Kitchen se.",
    ],
)
async def test_grounded_phrasing_preserves_card_and_records_assistant_reply(reply: str) -> None:
    llm = RecordingLLM(reply)
    result = await respond(
        {
            "text": "Kuch paneer wala",
            "reply_style": "hi_latn",
            "facts": {
                "options": [
                    {
                        "id": "D0001",
                        "name": "Paneer Butter Masala",
                        "restaurant_name": "Spice Kitchen",
                        "price": 250,
                        "eligible": True,
                    }
                ]
            },
        },
        runtime_with(llm),
    )
    assert result["assistant_message"] == reply
    assert result["messages"][0].content == reply
    assert result["cards"][0]["dish_id"] == "D0001"
    assert llm.prompt["options"][0]["restaurant_name"] == "Spice Kitchen"
    assert "id" not in llm.prompt["options"][0]


@pytest.mark.parametrize(
    "reply",
    [
        "Try Paneer Butter for ₹250.",
        "Paneer Butter Masala costs ₹10.",
        "Try https://example.invalid for Paneer Butter Masala.",
        "I ordered Paneer Butter Masala for you.",
        "Paneer Butter Masala is allergy-safe.",
        "पनीर बटर मसाला।",
    ],
)
async def test_invalid_recommendation_phrasing_falls_back(reply: str) -> None:
    result = await respond(
        {
            "reply_style": "en",
            "facts": {"options": [{"id": "D0001", "name": "Paneer Butter Masala", "price": 250}]},
        },
        runtime_with(RecordingLLM(reply)),
    )
    assert result["assistant_message"] == "Here are dishes that match your preferences."


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("Which city would you like me to look in?", "Which city would you like me to look in?"),
        ("What is your budget?", "Which city should I search in?"),
    ],
)
async def test_clarification_phrases_existing_question_without_changing_slot(
    reply: str,
    expected: str,
) -> None:
    llm = RecordingLLM(reply)
    result = await respond(
        {
            "text": "Find dosa",
            "pending_question": {"slot": "city", "text": "Which city should I search in?"},
            "facts": {"question": "Which city should I search in?"},
        },
        runtime_with(llm),
    )
    assert result["assistant_message"] == expected
    assert llm.prompt["question"] == "Which city should I search in?"
    assert "pending_question" not in result


async def test_router_uses_separate_temperatures_for_intent_and_phrasing() -> None:
    payloads: list[dict[str, Any]] = []

    def provider(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "result"}}]})

    settings = Settings.model_validate(
        {
            "llm_provider_order": "groq",
            "groq_api_key": "test-key",
            "llm_model_groq": "test-model",
        }
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
        router = LlmRouter(settings, client)
        messages = [{"role": "user", "content": "test input"}]
        await router.complete(messages, structured=True)
        await router.complete(messages, structured=False)

    assert [call["temperature"] for call in payloads] == [0.0, 0.6]
    assert payloads[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in payloads[1]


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
