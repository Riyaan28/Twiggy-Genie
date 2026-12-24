"""Single interrupt approval gate."""

from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from app.agent.deps import Deps
from app.agent.policies.decisions import confirmation
from app.agent.state import GenieState


async def human_gate(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context
    gate = state.get("gate") or {}
    answer = interrupt(
        {
            "kind": "high_value_ack" if gate.get("stage") == "ack" else "approval",
            "preview": state.get("preview_card"),
            "expires_at": gate.get("expires_at"),
            "total": (state.get("preview_card") or {}).get("total"),
        }
    )
    if isinstance(answer, dict) and answer.get("decision") in {"approve", "decline"}:
        decision = answer["decision"]
    else:
        decision = confirmation(str(answer.get("text", "") if isinstance(answer, dict) else answer))
    expires = gate.get("expires_at")
    if expires and deps.clock.now().isoformat() > str(expires):
        return {"gate": {**gate, "pending": False, "decision": "expired"}}
    if decision == "modify":
        return {
            "gate": {**gate, "pending": False, "decision": "modify"},
            "text": str(answer.get("text", "") if isinstance(answer, dict) else answer),
        }
    if decision == "decline":
        return {"gate": {**gate, "pending": False, "decision": "decline"}}
    if gate.get("stage") == "approval" and gate.get("requires_high_value_ack"):
        return {"gate": {**gate, "stage": "ack", "decision": None}}
    return {
        "gate": {
            **gate,
            "pending": False,
            "decision": "approve",
            "ack_given": gate.get("stage") == "ack" or gate.get("ack_given", False),
        }
    }
