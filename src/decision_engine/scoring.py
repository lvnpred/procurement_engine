"""Configurable weighted scoring criteria.

Each criterion normalizes one supplier attribute to a 0-100 component score
and carries a weight. Weights are validated by :class:`DecisionEngineConfig`
to sum to 1.0 (within floating-point tolerance).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .models import PurchaseRequest, Supplier

Scorer = Callable[[PurchaseRequest, Supplier], float]


@dataclass(frozen=True)
class ScoringCriterion:
    name: str
    weight: float
    scorer: Scorer


def price_scorer(request: PurchaseRequest, supplier: Supplier) -> float:
    """Cheaper quotes score higher; floor at zero for over-budget quotes."""
    return max(0.0, (1.0 - (supplier.price / request.max_budget)) * 100.0)


def make_delivery_scorer(max_delivery_days: int) -> Scorer:
    """Faster delivery scores higher, normalized against the configured max."""

    def scorer(request: PurchaseRequest, supplier: Supplier) -> float:
        return ((max_delivery_days - supplier.delivery_days) / max_delivery_days) * 100.0

    return scorer


def rating_scorer(request: PurchaseRequest, supplier: Supplier) -> float:
    """Rating is already on a 0-5 scale; normalize to 0-100."""
    return (supplier.rating / 5.0) * 100.0


def preferred_scorer(request: PurchaseRequest, supplier: Supplier) -> float:
    """Preferred suppliers get the full component, others zero."""
    return 100.0 if supplier.preferred else 0.0
