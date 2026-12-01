"""HTTP routes exposing the decision engine and the agentic copilot."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from agent.copilot import chat
from agent.service import execute_decision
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

from .schemas import (
    ChatRequest,
    ChatResponse,
    CriteriaBatchUpdate,
    DecideRequest,
    DecideResponse,
    RuleUpdate,
    SupplierCatalogIn,
)

router = APIRouter()


@dataclass
class AppContext:
    """Shared dependencies bound at app creation."""

    db_path: str
    graph: Any
    chat_client: Any = None


def get_context(request: Request) -> AppContext:
    return request.app.state.ctx


@router.post("/decide", response_model=DecideResponse)
def decide(body: DecideRequest, ctx: AppContext = Depends(get_context)) -> DecideResponse:
    """Run the full deterministic decision pipeline and return the selection."""
    result = execute_decision(
        ctx.db_path,
        ctx.graph,
        body.purchase_request.model_dump(),
        [s.model_dump() for s in body.suppliers] if body.suppliers is not None else None,
    )
    return DecideResponse(**{k: v for k, v in result.items() if k in DecideResponse.model_fields})


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(body: ChatRequest, ctx: AppContext = Depends(get_context)) -> ChatResponse:
    """Agentic endpoint: the LLM picks tools; every tool call is a visible step."""
    result = chat(
        [message.model_dump() for message in body.messages],
        ctx.db_path,
        ctx.graph,
        client=ctx.chat_client,
    )
    return ChatResponse(**result)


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
