"""Compile the procurement decision graph.

The graph is a linear pipeline of seven nodes. Nodes 1-5 are deterministic;
``review`` may call an LLM; ``persist`` writes the trace to SQLite.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from langgraph.graph import END, START, StateGraph

from . import nodes
from .reviewers import Reviewer, build_reviewer
from .state import AgentState


def build_graph(db_path: str, reviewer: Reviewer | None = None) -> Any:
    """Build and compile the graph bound to a database path and reviewer."""
    reviewer = reviewer or build_reviewer()

    graph = StateGraph(AgentState)
    graph.add_node("validate_input", nodes.validate_input)
    graph.add_node("identify_suppliers", partial(nodes.identify_suppliers, db_path=db_path))
    graph.add_node("apply_eligibility", nodes.apply_eligibility)
    graph.add_node("score_suppliers", nodes.score_suppliers)
    graph.add_node("rank_and_select", nodes.rank_and_select)
    graph.add_node("review", partial(nodes.review, reviewer=reviewer))
    graph.add_node("persist", partial(nodes.persist, db_path=db_path))

    graph.add_edge(START, "validate_input")
    graph.add_edge("validate_input", "identify_suppliers")
    graph.add_edge("identify_suppliers", "apply_eligibility")
    graph.add_edge("apply_eligibility", "score_suppliers")
    graph.add_edge("score_suppliers", "rank_and_select")
    graph.add_edge("rank_and_select", "review")
    graph.add_edge("review", "persist")
    graph.add_edge("persist", END)

    return graph.compile()


def run_decision(
    graph: Any,
    raw_request: dict[str, Any],
    config: Any,
    raw_suppliers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Invoke the graph once and return the final state as a plain dict."""
    initial_state: dict[str, Any] = {
        "raw_request": raw_request,
        "raw_suppliers": raw_suppliers,
        "config": config,
        "events": [],
    }
    return graph.invoke(initial_state)
