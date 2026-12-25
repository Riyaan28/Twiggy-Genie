"""Initialize turn-scoped fields and retain additive restrictions."""

from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.policies.decisions import clean_text, sniff
from app.agent.state import GenieState


async def load_and_sniff(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context
    text = clean_text(state.get("text", ""))
    language_hint = state.get("language_hint")
    observed = sniff(text, language_hint)
    if state.get("input_mode") == "voice":
        observed["approval"] = "modify"
    context = await deps.loader.load(deps.caller)
    return {
        **context,
        "text": text,
        "turn": state.get("turn", 0) + 1,
        "messages": [HumanMessage(content=text)],
        "sniffed": observed,
        "session_exclusions": set(observed["allergens"]),
        "lang": state.get("lang", "en") if observed["language"] == "en" else observed["language"],
        "reply_style": "hi_deva"
        if observed["language"] == "hi"
        else "hi_latn"
        if observed["language"] == "hinglish"
        else "en",
        "language_hint": language_hint,
        "error": None,
        "recovery_attempts": 0,
        "recovery": None,
        "facts": {},
        "gate": None,
        "confirmation_id": None,
        "preview_card": None,
        "order_view": None,
        "assistant_message": "",
        "cards": [],
        "meta": {
            "llm_calls": 0,
            "tool_calls": 0,
            "node_trace": [],
            "input_mode": state.get("input_mode", "text"),
        },
    }
