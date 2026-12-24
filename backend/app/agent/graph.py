"""Frozen eight-node LangGraph topology."""

from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agent.deps import Deps
from app.agent.edges import (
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


def build_graph() -> Any:
    graph = StateGraph(GenieState, context_schema=Deps)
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
        graph.add_node(name, node)  # type: ignore[call-overload]
    graph.add_edge(START, "load_and_sniff")
    graph.add_edge("load_and_sniff", "understand")
    graph.add_edge("understand", "route")
    graph.add_conditional_edges("route", route_after_route)
    graph.add_conditional_edges("clarify_gate", route_after_clarify)
    graph.add_conditional_edges("act", route_after_act)
    graph.add_conditional_edges("human_gate", route_after_gate)
    graph.add_edge("place", "respond")
    graph.add_edge("respond", END)
    return graph
