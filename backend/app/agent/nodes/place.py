"""Place only after the approval gate has completed."""

from typing import Any

from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.state import GenieState
from app.core.errors import ErrorCode


async def place(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context
    gate = state.get("gate") or {}
    confirmation_id = state.get("confirmation_id")
    if gate.get("decision") != "approve" or not confirmation_id:
        return {
            "error": {
                "code": ErrorCode.GATE_VIOLATION.value,
                "message": "Approval is required before placement.",
            }
        }
    try:
        order = await deps.tool(
            "place_order",
            {
                "confirmation_id": confirmation_id,
                "high_value_ack": bool(gate.get("ack_given")),
            },
        )
        return {
            "order_view": order,
            "confirmation_id": None,
            "preview_card": None,
            "gate": None,
            "facts": {"order": order},
            "error": None,
        }
    except Exception as exc:
        if hasattr(exc, "code"):
            return {"error": {"code": exc.code, "message": str(exc)}}
        return {"error": {"code": ErrorCode.INTERNAL_ERROR.value, "message": str(exc)}}
