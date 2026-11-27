"""LangGraph node functions.

Each node is a pure function of the state that returns a partial-state update.
Nodes 1-5 are deterministic; ``identify_suppliers`` reads the catalog,
``review`` may call an LLM, and ``persist`` writes to SQLite.
"""

from __future__ import annotations

from typing import Any

from db.database import (
    create_run,
    insert_run_event,
    insert_supplier_evaluation,
    list_suppliers,
)
from decision_engine.config import DecisionEngineConfig
from decision_engine.engine import (
    apply_eligibility_rules,
    build_supplier_explanations,
    parse_request,
    parse_suppliers,
    rank_suppliers,
    score_suppliers as score_eligible,
)
from decision_engine.models import EvaluatedSupplier, RejectedSupplier, Supplier

from .reviewers import Reviewer
from .state import AgentState


def _event(step: int, node: str, outputs: dict[str, Any], status: str = "ok") -> dict[str, Any]:
    return {"step": step, "node": node, "status": status, "inputs": {}, "outputs": outputs}


def validate_input(state: AgentState) -> dict[str, Any]:
    """Parse and structurally validate the purchase request (fail fast)."""
    request = parse_request(state["raw_request"])
    return {
        "purchase_request": request,
        "events": [
            _event(
                1,
                "validate_input",
                {"item": request.item, "quantity": request.quantity, "max_budget": request.max_budget},
            )
        ],
    }


def identify_suppliers(state: AgentState, db_path: str) -> dict[str, Any]:
    """Source candidate suppliers from the payload or the catalog."""
    raw_suppliers = state.get("raw_suppliers")
    if raw_suppliers is not None:
        suppliers = parse_suppliers(raw_suppliers)
        source = "payload"
    else:
        suppliers = [Supplier(**row) for row in list_suppliers(db_path, active_only=True)]
        source = "catalog"
    return {
        "suppliers": suppliers,
        "events": [_event(2, "identify_suppliers", {"source": source, "supplier_ids": [s.id for s in suppliers]})],
    }


def apply_eligibility(state: AgentState) -> dict[str, Any]:
    """Evaluate every mandatory rule for every supplier, collecting all reasons."""
    config: DecisionEngineConfig = state["config"]
    eligible, rejected = apply_eligibility_rules(
        state["purchase_request"], state["suppliers"], config.rules
    )
    return {
        "eligible": eligible,
        "rejected": rejected,
        "events": [
            _event(
                3,
                "apply_eligibility",
                {
                    "eligible": [s.id for s in eligible],
                    "rejected": [r.to_dict() for r in rejected],
                },
            )
        ],
    }


def score_suppliers(state: AgentState) -> dict[str, Any]:
    """Compute weighted component scores for every eligible supplier."""
    config: DecisionEngineConfig = state["config"]
    evaluated = score_eligible(state["purchase_request"], state["eligible"], config.criteria)
    return {
        "evaluated": evaluated,
        "events": [
            _event(
                4,
                "score_suppliers",
                {"scores": {e.supplier.id: round(e.unrounded_score, 4) for e in evaluated}},
            )
        ],
    }


def rank_and_select(state: AgentState) -> dict[str, Any]:
    """Deterministically rank eligible suppliers and pick the winner."""
    ranked: list[EvaluatedSupplier] = rank_suppliers(state["evaluated"])
    winner = ranked[0] if ranked else None
    selected = winner.supplier.id if winner else None
    score = winner.display_score if winner else None
    eligible_ids = [e.supplier.id for e in ranked]
    return {
        "ranked": ranked,
        "selected_supplier": selected,
        "score": score,
        "eligible_ids": eligible_ids,
        "events": [_event(5, "rank_and_select", {"selected": selected, "score": score, "eligible_ids": eligible_ids})],
    }


def review(state: AgentState, reviewer: Reviewer) -> dict[str, Any]:
    """Write a detailed, grounded explanation; never changes the selection."""
    request = state["purchase_request"]
    ranked = state.get("ranked", [])
    rejected = state.get("rejected", [])
    explanations = build_supplier_explanations(request, ranked, rejected)
    ordered = [explanations[e.supplier.id] for e in ranked] + [
        explanations[r.id] for r in rejected
    ]
    context = {
        "selected_supplier": state.get("selected_supplier"),
        "score": state.get("score"),
        "suppliers": ordered,
    }
    summary = reviewer.review(request, context)
    return {
        "review_summary": summary,
        "supplier_explanations": explanations,
        "events": [_event(6, "review", {"summary": summary})],
    }


def persist(state: AgentState, db_path: str) -> dict[str, Any]:
    """Persist the run, its node trace, and per-supplier evaluations atomically."""
    config: DecisionEngineConfig = state["config"]
    request = state["purchase_request"]

    config_snapshot = {
        "rules": [
            {"name": rule.__class__.__name__}
            for rule in config.rules
        ],
        "criteria": [
            {"name": c.name, "weight": c.weight}
            for c in config.criteria
        ],
    }

    run_id = create_run(
        db_path,
        item=request.item,
        quantity=request.quantity,
        max_budget=request.max_budget,
        selected_supplier=state.get("selected_supplier"),
        score=state.get("score"),
        config_snapshot=config_snapshot,
        review_summary=state.get("review_summary", ""),
    )

    persist_event = _event(7, "persist", {"run_id": run_id})
    for event in state.get("events", []) + [persist_event]:
        insert_run_event(db_path, run_id, event)

    for evaluation in state.get("evaluated", []):
        insert_supplier_evaluation(
            db_path,
            run_id,
            supplier_id=evaluation.supplier.id,
            eligible=True,
            unrounded_score=evaluation.unrounded_score,
            display_score=evaluation.display_score,
            component_scores=evaluation.component_scores,
            rejection_reasons=[],
        )

    for rejected in state.get("rejected", []):
        insert_supplier_evaluation(
            db_path,
            run_id,
            supplier_id=rejected.id,
            eligible=False,
            rejection_reasons=rejected.reasons,
        )

    return {"run_id": run_id, "events": [persist_event]}
