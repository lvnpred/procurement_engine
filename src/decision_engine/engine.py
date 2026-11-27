"""Deterministic supplier selection engine.

The engine is decomposed into granular, side-effect-free operations so that
the LangGraph graph can call each stage as its own observable node, while the
convenience entry points (:class:`SupplierDecisionEngine` and
:func:`select_best_supplier`) compose the same operations in one call.
"""

from __future__ import annotations

from typing import Any

from .config import DecisionEngineConfig, default_engine_config
from .models import (
    DecisionResult,
    EvaluatedSupplier,
    InvalidDecisionInputError,
    PurchaseRequest,
    RejectedSupplier,
    Supplier,
)
from .rules import EligibilityRule
from .scoring import ScoringCriterion


def parse_request(raw_request: dict[str, Any]) -> PurchaseRequest:
    """Validate and construct a :class:`PurchaseRequest` from a raw mapping."""
    if not isinstance(raw_request, dict):
        raise InvalidDecisionInputError("request must be a dictionary.")
    required = {"item", "quantity", "max_budget"}
    missing = required - raw_request.keys()
    if missing:
        raise InvalidDecisionInputError(f"request missing required fields: {sorted(missing)}")
    return PurchaseRequest(
        item=raw_request["item"],
        quantity=raw_request["quantity"],
        max_budget=raw_request["max_budget"],
    )


def parse_suppliers(raw_suppliers: list[dict[str, Any]]) -> list[Supplier]:
    """Validate and construct :class:`Supplier` objects from raw mappings."""
    if not isinstance(raw_suppliers, list):
        raise InvalidDecisionInputError("suppliers must be a list.")
    required = {"id", "price", "delivery_days", "rating", "preferred"}
    parsed: list[Supplier] = []
    for idx, item in enumerate(raw_suppliers):
        if not isinstance(item, dict):
            raise InvalidDecisionInputError(f"suppliers[{idx}] must be a dictionary.")
        missing = required - item.keys()
        if missing:
            raise InvalidDecisionInputError(f"suppliers[{idx}] missing required fields: {sorted(missing)}")
        parsed.append(
            Supplier(
                id=item["id"],
                price=item["price"],
                delivery_days=item["delivery_days"],
                rating=item["rating"],
                preferred=item["preferred"],
            )
        )
    return parsed


def ensure_unique_ids(suppliers: list[Supplier]) -> None:
    """Guarantee deterministic tie-breaking by rejecting duplicate IDs."""
    seen_ids: set[str] = set()
    for supplier in suppliers:
        if supplier.id in seen_ids:
            raise InvalidDecisionInputError(f"Duplicate supplier ID detected: '{supplier.id}'.")
        seen_ids.add(supplier.id)


def apply_eligibility_rules(
    request: PurchaseRequest,
    suppliers: list[Supplier],
    rules: tuple[EligibilityRule, ...],
) -> tuple[list[Supplier], list[RejectedSupplier]]:
    """Partition suppliers into eligible and rejected, collecting all reasons."""
    eligible: list[Supplier] = []
    rejected: list[RejectedSupplier] = []
    for supplier in suppliers:
        reasons = [
            reason
            for rule in rules
            if (reason := rule.evaluate(request, supplier)) is not None
        ]
        if reasons:
            rejected.append(RejectedSupplier(id=supplier.id, reasons=reasons))
        else:
            eligible.append(supplier)
    return eligible, rejected


def score_suppliers(
    request: PurchaseRequest,
    suppliers: list[Supplier],
    criteria: tuple[ScoringCriterion, ...],
) -> list[EvaluatedSupplier]:
    """Compute unrounded weighted scores with per-criterion breakdowns."""
    evaluations: list[EvaluatedSupplier] = []
    for supplier in suppliers:
        component_scores: dict[str, float] = {}
        unrounded_total = 0.0
        for criterion in criteria:
            raw_component = criterion.scorer(request, supplier)
            component_scores[criterion.name] = round(raw_component, 4)
            unrounded_total += criterion.weight * raw_component
        evaluations.append(
            EvaluatedSupplier(
                supplier=supplier,
                unrounded_score=unrounded_total,
                component_scores=component_scores,
            )
        )
    return evaluations


def rank_suppliers(evaluations: list[EvaluatedSupplier]) -> list[EvaluatedSupplier]:
    """Deterministically sort by (-score, +price, +id). Rounding is deferred."""
    return sorted(
        evaluations,
        key=lambda e: (-e.unrounded_score, e.supplier.price, e.supplier.id),
    )


def build_supplier_explanations(
    request: PurchaseRequest,
    ranked: list[EvaluatedSupplier],
    rejected: list[RejectedSupplier],
) -> dict[str, str]:
    """Produce a deterministic, factual "why" line for every supplier.

    ``ranked`` is ordered winner-first. The returned mapping is used both by the
    UI and as the grounded context handed to the LLM review node, so the facts
    never depend on a model.
    """
    explanations: dict[str, str] = {}
    for index, evaluation in enumerate(ranked):
        supplier = evaluation.supplier
        components = ", ".join(
            f"{name} {value:.2f}" for name, value in evaluation.component_scores.items()
        )
        if index == 0:
            if len(ranked) > 1:
                runner = ranked[1]
                margin = evaluation.unrounded_score - runner.unrounded_score
                explanations[supplier.id] = (
                    f"{supplier.id} SELECTED: highest weighted score {evaluation.display_score}, "
                    f"ahead of {runner.supplier.id} ({runner.display_score}) by {margin:.2f}. "
                    f"Breakdown: {components}."
                )
            else:
                explanations[supplier.id] = (
                    f"{supplier.id} SELECTED: only eligible supplier, weighted score "
                    f"{evaluation.display_score}. Breakdown: {components}."
                )
        else:
            explanations[supplier.id] = (
                f"{supplier.id} eligible: price {supplier.price:.2f} within budget "
                f"{request.max_budget:.2f}, delivery {supplier.delivery_days} days, rating "
                f"{supplier.rating}, preferred {'yes' if supplier.preferred else 'no'}; "
                f"passed all mandatory rules; score {evaluation.display_score} ({components})."
            )
    for rejected_supplier in rejected:
        explanations[rejected_supplier.id] = (
            f"{rejected_supplier.id} REJECTED: " + "; ".join(rejected_supplier.reasons)
        )
    return explanations


class SupplierDecisionEngine:
    """Composes the granular stages into the reference-compatible ``evaluate``."""

    def __init__(self, config: DecisionEngineConfig | None = None) -> None:
        self.config = config or default_engine_config()

    def evaluate(self, request: PurchaseRequest, suppliers: list[Supplier]) -> DecisionResult:
        ensure_unique_ids(suppliers)

        eligible, rejected = apply_eligibility_rules(request, suppliers, self.config.rules)
        evaluations = score_suppliers(request, eligible, self.config.criteria)
        ranked = rank_suppliers(evaluations)

        if not ranked:
            return DecisionResult(
                selected_supplier=None,
                score=None,
                eligible_ids=[],
                rejected_suppliers=rejected,
            )

        winner = ranked[0]
        return DecisionResult(
            selected_supplier=winner.supplier.id,
            score=winner.display_score,
            eligible_ids=[e.supplier.id for e in ranked],
            rejected_suppliers=rejected,
            score_breakdowns={e.supplier.id: e.component_scores for e in ranked},
        )


def select_best_supplier(
    request: dict[str, Any],
    suppliers: list[dict[str, Any]],
    config: DecisionEngineConfig | None = None,
) -> dict[str, Any]:
    """Reference entry point: evaluate suppliers and select the best eligible one."""
    parsed_request = parse_request(request)
    parsed_suppliers = parse_suppliers(suppliers)
    engine = SupplierDecisionEngine(config=config)
    return engine.evaluate(parsed_request, parsed_suppliers).to_dict()
