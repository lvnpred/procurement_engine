"""Domain models and exceptions for the deterministic decision engine.

These types carry no I/O: they are pure data plus structural validation,
so they can be reused by the LangGraph nodes, the API, and the tests.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


class InvalidDecisionInputError(ValueError):
    """Raised when structural or domain invariants of the input are violated.

    Distinct from business-rule rejections, which are collected as
    explainable reasons rather than raised as errors.
    """


@dataclass(frozen=True)
class PurchaseRequest:
    item: str
    quantity: int
    max_budget: float

    def __post_init__(self) -> None:
        if not isinstance(self.item, str) or not self.item.strip():
            raise InvalidDecisionInputError("PurchaseRequest.item must be a non-empty string.")
        if (
            isinstance(self.quantity, bool)
            or not isinstance(self.quantity, int)
            or self.quantity <= 0
        ):
            raise InvalidDecisionInputError("PurchaseRequest.quantity must be a positive integer.")
        if (
            isinstance(self.max_budget, bool)
            or not isinstance(self.max_budget, (int, float))
            or math.isnan(self.max_budget)
            or math.isinf(self.max_budget)
            or self.max_budget <= 0
        ):
            raise InvalidDecisionInputError("PurchaseRequest.max_budget must be a positive finite number.")


@dataclass(frozen=True)
class Supplier:
    id: str
    price: float
    delivery_days: int
    rating: float
    preferred: bool

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise InvalidDecisionInputError("Supplier.id must be a non-empty string.")
        if (
            isinstance(self.price, bool)
            or not isinstance(self.price, (int, float))
            or math.isnan(self.price)
            or math.isinf(self.price)
            or self.price < 0
        ):
            raise InvalidDecisionInputError(f"Supplier '{self.id}': price must be a non-negative finite number.")
        if isinstance(self.delivery_days, bool) or not isinstance(self.delivery_days, int) or self.delivery_days < 0:
            raise InvalidDecisionInputError(f"Supplier '{self.id}': delivery_days must be a non-negative integer.")
        if (
            isinstance(self.rating, bool)
            or not isinstance(self.rating, (int, float))
            or math.isnan(self.rating)
            or math.isinf(self.rating)
            or not (0.0 <= self.rating <= 5.0)
        ):
            raise InvalidDecisionInputError(f"Supplier '{self.id}': rating must be between 0.0 and 5.0.")
        if not isinstance(self.preferred, bool):
            raise InvalidDecisionInputError(f"Supplier '{self.id}': preferred must be a boolean.")


@dataclass(frozen=True)
class RejectedSupplier:
    id: str
    reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "reasons": list(self.reasons)}


@dataclass(frozen=True)
class EvaluatedSupplier:
    supplier: Supplier
    unrounded_score: float
    component_scores: dict[str, float]

    @property
    def display_score(self) -> float:
        return round(self.unrounded_score, 2)


@dataclass(frozen=True)
class DecisionResult:
    selected_supplier: str | None
    score: float | None
    eligible_ids: list[str]
    rejected_suppliers: list[RejectedSupplier]
    # Audit metadata for agent observability / debugging.
    score_breakdowns: dict[str, dict[str, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_supplier": self.selected_supplier,
            "score": self.score,
            "eligible_ids": list(self.eligible_ids),
            "rejected_suppliers": [r.to_dict() for r in self.rejected_suppliers],
        }
