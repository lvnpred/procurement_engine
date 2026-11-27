"""Unit tests for the deterministic decision engine.

Covers the handout's sample, boundary thresholds, multi-reason rejection,
unrounded-vs-rounded tie-breaking, and malformed-input guards.
"""

from __future__ import annotations

import pytest

from decision_engine import (
    DecisionEngineConfig,
    InvalidDecisionInputError,
    ScoringCriterion,
    select_best_supplier,
)


@pytest.fixture
def base_request() -> dict:
    return {"item": "Laptop", "quantity": 10, "max_budget": 50000}


def test_sample_input_from_specification(base_request: dict) -> None:
    suppliers = [
        {"id": "S1", "price": 45000, "delivery_days": 5, "rating": 4.5, "preferred": True},
        {"id": "S2", "price": 42000, "delivery_days": 8, "rating": 4.8, "preferred": False},
        {"id": "S3", "price": 48000, "delivery_days": 3, "rating": 4.2, "preferred": True},
        {"id": "S4", "price": 51000, "delivery_days": 2, "rating": 4.9, "preferred": True},
    ]
    result = select_best_supplier(base_request, suppliers)

    assert result["selected_supplier"] == "S3"
    assert result["score"] == 45.54
    assert result["eligible_ids"] == ["S3", "S1"]
    assert len(result["rejected_suppliers"]) == 2
    assert result["rejected_suppliers"][0]["id"] == "S2"
    assert "delivery time 8 days" in result["rejected_suppliers"][0]["reasons"][0]
    assert result["rejected_suppliers"][1]["id"] == "S4"
    assert "max_budget" in result["rejected_suppliers"][1]["reasons"][0]


def test_exact_eligibility_thresholds_pass(base_request: dict) -> None:
    suppliers = [
        {"id": "S_BOUNDARY", "price": 50000, "delivery_days": 7, "rating": 4.0, "preferred": False},
    ]
    result = select_best_supplier(base_request, suppliers)

    assert result["selected_supplier"] == "S_BOUNDARY"
    assert result["score"] == 16.0
    assert result["eligible_ids"] == ["S_BOUNDARY"]
    assert result["rejected_suppliers"] == []


def test_multiple_rejection_reasons_collected(base_request: dict) -> None:
    suppliers = [
        {"id": "S_BAD", "price": 50001, "delivery_days": 8, "rating": 3.9, "preferred": True},
    ]
    result = select_best_supplier(base_request, suppliers)

    assert result["selected_supplier"] is None
    assert result["score"] is None
    assert result["eligible_ids"] == []
    assert len(result["rejected_suppliers"]) == 1
    assert len(result["rejected_suppliers"][0]["reasons"]) == 3


def test_rejection_reasons_include_facts(base_request: dict) -> None:
    """Reasons must carry the supplier id, the failing value, and the threshold."""
    suppliers = [
        {"id": "S2", "price": 42000, "delivery_days": 8, "rating": 4.8, "preferred": False},
    ]
    result = select_best_supplier(base_request, suppliers)

    reason = result["rejected_suppliers"][0]["reasons"][0]
    assert "S2" in reason
    assert "8 days" in reason
    assert "7-day maximum" in reason


def test_unrounded_score_prevents_premature_tie(base_request: dict) -> None:
    config = DecisionEngineConfig(
        rules=(),
        criteria=(
            ScoringCriterion(
                name="custom",
                weight=1.0,
                scorer=lambda req, sup: 50.004 if sup.id == "S_A" else 50.001,
            ),
        ),
    )
    suppliers = [
        {"id": "S_B", "price": 10000, "delivery_days": 3, "rating": 4.5, "preferred": True},
        {"id": "S_A", "price": 20000, "delivery_days": 3, "rating": 4.5, "preferred": True},
    ]
    result = select_best_supplier(base_request, suppliers, config=config)

    assert result["selected_supplier"] == "S_A"
    assert result["score"] == 50.0


def test_exact_score_tie_breaks_by_lowest_price(base_request: dict) -> None:
    suppliers = [
        {"id": "S2", "price": 37500, "delivery_days": 7, "rating": 5.0, "preferred": True},
        {"id": "S1", "price": 25000, "delivery_days": 7, "rating": 5.0, "preferred": False},
    ]
    result = select_best_supplier(base_request, suppliers)

    assert result["selected_supplier"] == "S1"
    assert result["score"] == 40.0


def test_exact_score_and_price_tie_breaks_by_lexicographical_id(base_request: dict) -> None:
    suppliers = [
        {"id": "SUP-B", "price": 40000, "delivery_days": 5, "rating": 4.5, "preferred": True},
        {"id": "SUP-A", "price": 40000, "delivery_days": 5, "rating": 4.5, "preferred": True},
    ]
    result = select_best_supplier(base_request, suppliers)

    assert result["selected_supplier"] == "SUP-A"
    assert result["eligible_ids"] == ["SUP-A", "SUP-B"]


def test_empty_suppliers_list(base_request: dict) -> None:
    result = select_best_supplier(base_request, [])
    assert result == {
        "selected_supplier": None,
        "score": None,
        "eligible_ids": [],
        "rejected_suppliers": [],
    }


@pytest.mark.parametrize(
    "bad_request",
    [
        {"item": "", "quantity": 10, "max_budget": 50000},
        {"item": "Laptop", "quantity": 0, "max_budget": 50000},
        {"item": "Laptop", "quantity": 10, "max_budget": 0},
        {"item": "Laptop", "quantity": 10, "max_budget": -100},
        {"item": "Laptop", "quantity": 10, "max_budget": float("nan")},
        {"item": "Laptop", "quantity": True, "max_budget": 50000},
    ],
)
def test_invalid_request_raises_error(bad_request: dict) -> None:
    with pytest.raises(InvalidDecisionInputError):
        select_best_supplier(bad_request, [])


@pytest.mark.parametrize(
    "bad_supplier",
    [
        {"id": "", "price": 1000, "delivery_days": 2, "rating": 4.5, "preferred": True},
        {"id": "S1", "price": -1, "delivery_days": 2, "rating": 4.5, "preferred": True},
        {"id": "S1", "price": 1000, "delivery_days": -1, "rating": 4.5, "preferred": True},
        {"id": "S1", "price": 1000, "delivery_days": 2, "rating": 5.1, "preferred": True},
        {"id": "S1", "price": 1000, "delivery_days": 2, "rating": 4.5, "preferred": "yes"},
    ],
)
def test_invalid_supplier_raises_error(base_request: dict, bad_supplier: dict) -> None:
    with pytest.raises(InvalidDecisionInputError):
        select_best_supplier(base_request, [bad_supplier])


def test_duplicate_supplier_ids_rejected(base_request: dict) -> None:
    suppliers = [
        {"id": "S1", "price": 40000, "delivery_days": 3, "rating": 4.5, "preferred": True},
        {"id": "S1", "price": 42000, "delivery_days": 4, "rating": 4.6, "preferred": False},
    ]
    with pytest.raises(InvalidDecisionInputError, match="Duplicate supplier ID"):
        select_best_supplier(base_request, suppliers)
