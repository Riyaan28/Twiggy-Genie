"""Frozen eight-node LangGraph topology."""

from inspect import signature
from time import monotonic
from typing import Any, cast

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.edges import (
    recover,
    route_after_act,
    route_after_clarify,
    route_after_gate,
    route_after_route,
)
from app.agent.nodes.act import act
from app.agent.nodes.clarify_gate import clarify_gate
from app.agent.nodes.human_gate import human_gate
from app.agent.nodes.load_and_sniff import load_and_sniff
from app.agent.nodes.place import place
from app.agent.nodes.respond import respond
from app.agent.nodes.route import route
from app.agent.nodes.understand import understand
from app.agent.state import GenieState
from app.core.errors import ErrorCode


def build_graph() -> Any:
    graph = StateGraph(GenieState, context_schema=Deps)

    def traced(name: str, node: Any) -> Any:
        async def run(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
            started = monotonic()
            outcome = "OK"
            result: dict[str, Any] = {}
            try:
                for attempt in range(3 if name in {"act", "place"} else 1):
                    try:
                        result = (
                            await node(state, runtime)
                            if len(signature(node).parameters) > 1
                            else await node(state)
                        )
                    except Exception as error:
                        result = {
                            "error": {
                                "code": getattr(error, "code", ErrorCode.INTERNAL_ERROR.value),
                                "message": str(error),
                            }
                        }
                    decision = recover(
                        cast(GenieState, {**state, **result, "recovery_attempts": attempt}), name
                    )
                    if decision not in {"retry_act", "retry_place"}:
                        break
                outcome = (result.get("error") or {}).get("code", "OK")
                if name == "place" and decision == "re_preview":
                    result["recovery"] = "re_preview"
                    result["recovery_attempts"] = state.get("recovery_attempts", 0) + 1
                trace = list(state.get("meta", {}).get("node_trace", []))
                trace.append({"node": name, "outcome": outcome})
                result["meta"] = {**state.get("meta", {}), "node_trace": trace}
                return result
            finally:
                if runtime.context.audit:
                    await runtime.context.audit.record(
                        runtime.context.caller,
                        "graph_node",
                        name,
                        outcome,
                        round((monotonic() - started) * 1000),
                    )

        return run

    for name, node in {
        "load_and_sniff": load_and_sniff,
        "understand": understand,
        "route": route,
        "clarify_gate": clarify_gate,
        "act": act,
        "human_gate": human_gate,
        "place": place,
        "respond": respond,
    }.items():
        graph.add_node(name, cast(Any, node if name == "human_gate" else traced(name, node)))
    graph.add_edge(START, "load_and_sniff")
    graph.add_edge("load_and_sniff", "understand")
    graph.add_edge("understand", "route")
    graph.add_conditional_edges("route", route_after_route)
    graph.add_conditional_edges("clarify_gate", route_after_clarify)
    graph.add_conditional_edges("act", route_after_act)
    graph.add_conditional_edges("human_gate", route_after_gate)
    graph.add_conditional_edges(
        "place", lambda state: "act" if state.get("recovery") == "re_preview" else "respond"
    )
    graph.add_edge("respond", END)
    return graph
