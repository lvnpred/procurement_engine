"""Shared decision execution used by the REST API and the agentic copilot."""

from __future__ import annotations

from typing import Any

from db.database import get_criteria, get_rules
from decision_engine.config import build_config

from .graph import run_decision


def supplier_outcomes(final_state: dict[str, Any]) -> list[dict[str, Any]]:
    """Map the final graph state to per-supplier outcome dictionaries."""
    explanations = final_state.get("supplier_explanations", {})
    selected = final_state.get("selected_supplier")
    suppliers_by_id = {s.id: s for s in final_state.get("suppliers", [])}
    outcomes: list[dict[str, Any]] = []
    for evaluation in final_state.get("ranked", []):
        supplier = evaluation.supplier
        outcomes.append(
            {
                "id": supplier.id,
                "status": "selected" if supplier.id == selected else "eligible",
                "score": evaluation.display_score,
                "component_scores": evaluation.component_scores,
                "reasons": [],
                "explanation": explanations.get(supplier.id, ""),
                "price": supplier.price,
                "delivery_days": supplier.delivery_days,
                "rating": supplier.rating,
                "preferred": supplier.preferred,
            }
        )
    for rejected_supplier in final_state.get("rejected", []):
        supplier = suppliers_by_id.get(rejected_supplier.id)
        outcomes.append(
            {
                "id": rejected_supplier.id,
                "status": "rejected",
                "score": None,
                "component_scores": None,
                "reasons": rejected_supplier.reasons,
                "explanation": explanations.get(rejected_supplier.id, ""),
                "price": supplier.price if supplier else 0.0,
                "delivery_days": supplier.delivery_days if supplier else 0,
                "rating": supplier.rating if supplier else 0.0,
                "preferred": supplier.preferred if supplier else False,
            }
        )
    return outcomes


def execute_decision(
    db_path: str,
    graph: Any,
    request: dict[str, Any],
    suppliers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the deterministic pipeline and return a serialisable result plus trace."""
    config = build_config(get_rules(db_path), get_criteria(db_path))
    final_state = run_decision(graph, request, config, suppliers)
    return {
        "run_id": final_state["run_id"],
        "selected_supplier": final_state.get("selected_supplier"),
        "score": final_state.get("score"),
        "eligible_ids": final_state.get("eligible_ids", []),
        "rejected_suppliers": [r.to_dict() for r in final_state.get("rejected", [])],
        "review_summary": final_state.get("review_summary", ""),
        "suppliers": supplier_outcomes(final_state),
        "trace": final_state.get("events", []),
    }
