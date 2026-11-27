"""Decision engine configuration: rules + weighted criteria.

Rules and criteria are data-driven: they are built from database rows so the
API/UI can change thresholds and weights without touching code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable

from .models import InvalidDecisionInputError
from .rules import EligibilityRule, MaxBudgetRule, MaxDeliveryDaysRule, MinRatingRule
from .scoring import (
    ScoringCriterion,
    make_delivery_scorer,
    preferred_scorer,
    price_scorer,
    rating_scorer,
)

# Canonical criterion scorers. "delivery" is built from the configured
# max_delivery_days, so it is handled specially in :func:`build_config`.
_CRITERION_SCORERS = {
    "price": price_scorer,
    "rating": rating_scorer,
    "preferred": preferred_scorer,
}


@dataclass(frozen=True)
class DecisionEngineConfig:
    rules: tuple[EligibilityRule, ...]
    criteria: tuple[ScoringCriterion, ...]

    def __post_init__(self) -> None:
        if not self.criteria:
            raise InvalidDecisionInputError("DecisionEngineConfig requires at least one scoring criterion.")
        total_weight = sum(c.weight for c in self.criteria)
        if not math.isclose(total_weight, 1.0, rel_tol=1e-9, abs_tol=1e-9):
            raise InvalidDecisionInputError(f"Criterion weights must sum to 1.0, got {total_weight}.")
        if any(c.weight < 0 for c in self.criteria):
            raise InvalidDecisionInputError("Criterion weights cannot be negative.")


def default_engine_config(max_delivery_days: int = 7, min_rating: float = 4.0) -> DecisionEngineConfig:
    """The handout's canonical configuration."""
    return DecisionEngineConfig(
        rules=(
            MaxBudgetRule(),
            MinRatingRule(min_rating=min_rating),
            MaxDeliveryDaysRule(max_days=max_delivery_days),
        ),
        criteria=(
            ScoringCriterion(name="price", weight=0.40, scorer=price_scorer),
            ScoringCriterion(name="delivery", weight=0.30, scorer=make_delivery_scorer(max_delivery_days)),
            ScoringCriterion(name="rating", weight=0.20, scorer=rating_scorer),
            ScoringCriterion(name="preferred", weight=0.10, scorer=preferred_scorer),
        ),
    )


def _build_rule(row: dict[str, Any]) -> EligibilityRule | None:
    """Build one rule object from a ``rules`` table row, or ``None`` if disabled."""
    if not bool(row.get("enabled", True)):
        return None
    name = row["name"]
    threshold = row.get("threshold")
    if name == "max_budget":
        return MaxBudgetRule()
    if name == "min_rating":
        return MinRatingRule(min_rating=float(threshold))
    if name == "max_delivery_days":
        return MaxDeliveryDaysRule(max_days=int(threshold))
    raise InvalidDecisionInputError(f"Unknown mandatory rule: {name!r}.")


def _build_criterion(row: dict[str, Any], max_delivery_days: int) -> ScoringCriterion | None:
    """Build one criterion from a ``criteria`` table row, or ``None`` if disabled."""
    if not bool(row.get("enabled", True)):
        return None
    name = row["name"]
    weight = float(row["weight"])
    if name == "delivery":
        scorer = make_delivery_scorer(max_delivery_days)
    elif name in _CRITERION_SCORERS:
        scorer = _CRITERION_SCORERS[name]
    else:
        raise InvalidDecisionInputError(f"Unknown scoring criterion: {name!r}.")
    return ScoringCriterion(name=name, weight=weight, scorer=scorer)


def build_config(rules_rows: Iterable[dict[str, Any]], criteria_rows: Iterable[dict[str, Any]]) -> DecisionEngineConfig:
    """Build a validated :class:`DecisionEngineConfig` from database rows."""
    rules_rows = list(rules_rows)
    criteria_rows = list(criteria_rows)

    max_delivery_days = 7
    for row in rules_rows:
        if row.get("name") == "max_delivery_days" and bool(row.get("enabled", True)):
            max_delivery_days = int(row.get("threshold") or 7)

    rules = tuple(r for row in rules_rows if (r := _build_rule(row)) is not None)
    criteria = tuple(c for row in criteria_rows if (c := _build_criterion(row, max_delivery_days)) is not None)
    return DecisionEngineConfig(rules=rules, criteria=criteria)
