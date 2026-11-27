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
            return (
                f"{supplier.id}: price {supplier.price:.2f} exceeds max_budget "
                f"{request.max_budget:.2f} by {supplier.price - request.max_budget:.2f} — not eligible."
            )
        return None


@dataclass(frozen=True)
class MinRatingRule:
    """Reject when the supplier rating is below the configured threshold."""

    min_rating: float = 4.0

    def evaluate(self, request: PurchaseRequest, supplier: Supplier) -> str | None:
        if supplier.rating < self.min_rating:
            return (
                f"{supplier.id}: rating {supplier.rating} is below the required "
                f"minimum {self.min_rating} — not eligible."
            )
        return None


@dataclass(frozen=True)
class MaxDeliveryDaysRule:
    """Reject when delivery time exceeds the configured maximum."""

    max_days: int = 7

    def evaluate(self, request: PurchaseRequest, supplier: Supplier) -> str | None:
        if supplier.delivery_days > self.max_days:
            return (
                f"{supplier.id}: delivery time {supplier.delivery_days} days exceeds "
                f"the {self.max_days}-day maximum — not eligible."
            )
        return None
