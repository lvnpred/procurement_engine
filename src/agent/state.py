"""LangGraph state schema for the procurement decision graph.

The state is an explicit contract between nodes. Only ``events`` uses an
append reducer (every node contributes its own trace event); every other key
is owned by exactly one node. Deterministic nodes (validate/eligibility/score/
rank) hold plain data; the only model- or I/O-touching nodes are identify
(catalog), review (LLM), and persist (SQLite).
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from decision_engine.config import DecisionEngineConfig
from decision_engine.models import (
    EvaluatedSupplier,
    PurchaseRequest,
    RejectedSupplier,
    Supplier,
)


class AgentState(TypedDict, total=False):
    # Inputs (supplied by the caller).
    raw_request: dict[str, Any]
    raw_suppliers: list[dict[str, Any]] | None
    config: DecisionEngineConfig

    # Parsed inputs.
    purchase_request: PurchaseRequest
    suppliers: list[Supplier]

    # Eligibility.
    eligible: list[Supplier]
    rejected: list[RejectedSupplier]

    # Scoring and selection.
    evaluated: list[EvaluatedSupplier]
    ranked: list[EvaluatedSupplier]
    selected_supplier: str | None
    score: float | None
    eligible_ids: list[str]

    # Review and persistence.
    review_summary: str
    supplier_explanations: dict[str, str]
    run_id: str

    # Observability: each node appends exactly one event dict.
    events: Annotated[list[dict[str, Any]], operator.add]

    # Non-fatal error marker (unused for now: validation raises fail-fast).
    error: str | None
