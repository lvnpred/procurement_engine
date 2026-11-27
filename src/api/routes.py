"""HTTP routes exposing the decision engine and its observability surface."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from agent.graph import run_decision
from db.database import (
    get_criteria,
    get_run,
    get_rules,
    list_runs,
    list_suppliers_full,
    update_criteria,
    update_rule,
    upsert_supplier,
)
from decision_engine.config import build_config

from .schemas import (
    CriteriaBatchUpdate,
    DecideRequest,
    DecideResponse,
    RuleUpdate,
    SupplierCatalogIn,
    SupplierOutcome,
)

router = APIRouter()


@dataclass
class AppContext:
    """Shared dependencies bound at app creation."""

    db_path: str
    graph: Any


def get_context(request: Request) -> AppContext:
    return request.app.state.ctx


def _load_config(db_path: str):
    return build_config(get_rules(db_path), get_criteria(db_path))


@router.post("/decide", response_model=DecideResponse)
def decide(body: DecideRequest, ctx: AppContext = Depends(get_context)) -> DecideResponse:
    """Run the full decision pipeline and return the selected supplier."""
    config = _load_config(ctx.db_path)
    raw_request = body.purchase_request.model_dump()
    raw_suppliers = [s.model_dump() for s in body.suppliers] if body.suppliers is not None else None

    final_state = run_decision(ctx.graph, raw_request, config, raw_suppliers)

    return DecideResponse(
        run_id=final_state["run_id"],
        selected_supplier=final_state.get("selected_supplier"),
        score=final_state.get("score"),
        eligible_ids=final_state.get("eligible_ids", []),
        rejected_suppliers=[r.to_dict() for r in final_state.get("rejected", [])],
        review_summary=final_state.get("review_summary", ""),
        suppliers=_supplier_outcomes(final_state),
    )


def _supplier_outcomes(final_state: dict[str, Any]) -> list[SupplierOutcome]:
    """Map the final graph state to a per-supplier outcome list."""
    explanations = final_state.get("supplier_explanations", {})
    selected = final_state.get("selected_supplier")
    outcomes: list[SupplierOutcome] = []
    for evaluation in final_state.get("ranked", []):
        outcomes.append(
            SupplierOutcome(
                id=evaluation.supplier.id,
                status="selected" if evaluation.supplier.id == selected else "eligible",
                score=evaluation.display_score,
                component_scores=evaluation.component_scores,
                reasons=[],
                explanation=explanations.get(evaluation.supplier.id, ""),
            )
        )
    for rejected_supplier in final_state.get("rejected", []):
        outcomes.append(
            SupplierOutcome(
                id=rejected_supplier.id,
                status="rejected",
                score=None,
                component_scores=None,
                reasons=rejected_supplier.reasons,
                explanation=explanations.get(rejected_supplier.id, ""),
            )
        )
    return outcomes


@router.get("/runs")
def runs(ctx: AppContext = Depends(get_context)):
    return list_runs(ctx.db_path)


@router.get("/runs/{run_id}")
def run_detail(run_id: str, ctx: AppContext = Depends(get_context)):
    run = get_run(ctx.db_path, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id!r} not found.")
    return run


@router.get("/rules")
def rules(ctx: AppContext = Depends(get_context)):
    return get_rules(ctx.db_path)


@router.put("/rules/{name}")
def update_single_rule(name: str, body: RuleUpdate, ctx: AppContext = Depends(get_context)):
    try:
        update_rule(ctx.db_path, name, body.threshold, body.enabled)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown rule: {name!r}.")
    return get_rules(ctx.db_path)


@router.get("/criteria")
def criteria(ctx: AppContext = Depends(get_context)):
    return get_criteria(ctx.db_path)


@router.put("/criteria")
def update_criteria_batch(body: CriteriaBatchUpdate, ctx: AppContext = Depends(get_context)):
    enabled = [c for c in body.criteria if c.enabled]
    total = sum(c.weight for c in enabled)
    if not math.isclose(total, 1.0, rel_tol=1e-9, abs_tol=1e-9):
        raise HTTPException(status_code=400, detail=f"Criterion weights must sum to 1.0, got {total}.")
    if any(c.weight < 0 for c in enabled):
        raise HTTPException(status_code=400, detail="Criterion weights cannot be negative.")
    for criterion in body.criteria:
        try:
            update_criteria(ctx.db_path, criterion.name, criterion.weight, criterion.enabled)
        except KeyError:
            raise HTTPException(status_code=404, detail=f"Unknown criterion: {criterion.name!r}.")
    return get_criteria(ctx.db_path)


@router.get("/suppliers")
def suppliers(ctx: AppContext = Depends(get_context)):
    return list_suppliers_full(ctx.db_path)


@router.post("/suppliers")
def add_supplier(body: SupplierCatalogIn, ctx: AppContext = Depends(get_context)):
    upsert_supplier(ctx.db_path, body.model_dump())
    return list_suppliers_full(ctx.db_path)


@router.get("/health")
def health():
    return {"status": "ok"}
