"""Mandatory eligibility rules.

Each rule is an independent object implementing :class:`EligibilityRule`.
Rules never short-circuit: the engine evaluates every rule for every supplier
so that a single supplier can surface all of its rejection reasons at once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .models import PurchaseRequest, Supplier


class EligibilityRule(Protocol):
    def evaluate(self, request: PurchaseRequest, supplier: Supplier) -> str | None:
        """Return an explainable rejection reason if violated, else ``None``."""
        ...


@dataclass(frozen=True)
class MaxBudgetRule:
    """Reject when the quoted price exceeds the request's budget."""

    def evaluate(self, request: PurchaseRequest, supplier: Supplier) -> str | None:
        if supplier.price > request.max_budget:
            return f"Price ({supplier.price}) exceeds max_budget ({request.max_budget})."
        return None


@dataclass(frozen=True)
class MinRatingRule:
    """Reject when the supplier rating is below the configured threshold."""

    min_rating: float = 4.0

    def evaluate(self, request: PurchaseRequest, supplier: Supplier) -> str | None:
        if supplier.rating < self.min_rating:
            return f"Rating ({supplier.rating}) is below minimum threshold ({self.min_rating})."
        return None


@dataclass(frozen=True)
class MaxDeliveryDaysRule:
    """Reject when delivery time exceeds the configured maximum."""

    max_days: int = 7

    def evaluate(self, request: PurchaseRequest, supplier: Supplier) -> str | None:
        if supplier.delivery_days > self.max_days:
            return f"Delivery time ({supplier.delivery_days} days) exceeds maximum allowed ({self.max_days} days)."
        return None
