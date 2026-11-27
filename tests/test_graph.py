"""Tests for the LangGraph graph: node execution, persistence, and config-driven behavior."""

from __future__ import annotations

from agent.graph import build_graph, run_decision
from agent.reviewers import TemplateReviewer
from db.database import get_run, get_rules, init_db, update_rule
from db.seed import seed_if_empty
from decision_engine.config import build_config

SAMPLE_REQUEST = {"item": "Laptop", "quantity": 10, "max_budget": 50000}
SAMPLE_SUPPLIERS = [
    {"id": "S1", "price": 45000, "delivery_days": 5, "rating": 4.5, "preferred": True},
    {"id": "S2", "price": 42000, "delivery_days": 8, "rating": 4.8, "preferred": False},
    {"id": "S3", "price": 48000, "delivery_days": 3, "rating": 4.2, "preferred": True},
    {"id": "S4", "price": 51000, "delivery_days": 2, "rating": 4.9, "preferred": True},
]


def _config(db_path: str):
    return build_config(get_rules(db_path), _criteria(db_path))


def _criteria(db_path: str):
    from db.database import get_criteria

    return get_criteria(db_path)


def test_graph_selects_s3_and_persists_trace(tmp_path):
    db_path = str(tmp_path / "procurement.db")
    seed_if_empty(db_path)
    graph = build_graph(db_path, reviewer=TemplateReviewer())

    state = run_decision(graph, SAMPLE_REQUEST, _config(db_path), SAMPLE_SUPPLIERS)

    assert state["selected_supplier"] == "S3"
    assert state["score"] == 45.54
    assert state["eligible_ids"] == ["S3", "S1"]
    assert "S3 SELECTED" in state["review_summary"]
    assert "S2 REJECTED" in state["review_summary"]
    assert "S4 REJECTED" in state["review_summary"]
    assert set(state["supplier_explanations"]) == {"S1", "S2", "S3", "S4"}

    run = get_run(db_path, state["run_id"])
    assert run is not None
    assert [e["node"] for e in run["events"]] == [
        "validate_input",
        "identify_suppliers",
        "apply_eligibility",
        "score_suppliers",
        "rank_and_select",
        "review",
        "persist",
    ]
    rejected_ids = {e["supplier_id"] for e in run["evaluations"] if not e["eligible"]}
    assert rejected_ids == {"S2", "S4"}


def test_graph_uses_catalog_when_no_suppliers(tmp_path):
    db_path = str(tmp_path / "procurement.db")
    seed_if_empty(db_path)
    graph = build_graph(db_path, reviewer=TemplateReviewer())

    state = run_decision(graph, SAMPLE_REQUEST, _config(db_path), raw_suppliers=None)

    assert state["selected_supplier"] == "S3"
    assert "catalog" in state["events"][1]["outputs"]["source"]


def test_config_change_alters_selection(tmp_path):
    db_path = str(tmp_path / "procurement.db")
    seed_if_empty(db_path)
    graph = build_graph(db_path, reviewer=TemplateReviewer())

    # Raising min_rating to 4.5 excludes S3 (rating 4.2), so S1 wins.
    update_rule(db_path, "min_rating", 4.5, True)
    state = run_decision(graph, SAMPLE_REQUEST, _config(db_path), SAMPLE_SUPPLIERS)

    assert state["selected_supplier"] == "S1"
    rejected_ids = {r.id for r in state["rejected"]}
    assert "S3" in rejected_ids


def test_empty_graph_returns_no_selection(tmp_path):
    db_path = str(tmp_path / "procurement.db")
    init_db(db_path)
    seed_if_empty(db_path)
    graph = build_graph(db_path, reviewer=TemplateReviewer())

    state = run_decision(graph, SAMPLE_REQUEST, _config(db_path), [])

    assert state["selected_supplier"] is None
    assert state["score"] is None


class _RecordingReviewer:
    """Stub that captures the context handed to the review node."""

    def __init__(self) -> None:
        self.context: dict | None = None

    def review(self, request, context):
        self.context = context
        return "stub summary"


def test_review_receives_full_supplier_context(tmp_path):
    db_path = str(tmp_path / "procurement.db")
    seed_if_empty(db_path)
    reviewer = _RecordingReviewer()
    graph = build_graph(db_path, reviewer=reviewer)

    state = run_decision(graph, SAMPLE_REQUEST, _config(db_path), SAMPLE_SUPPLIERS)

    assert reviewer.context is not None
    assert len(reviewer.context["suppliers"]) == 4
    joined = " ".join(reviewer.context["suppliers"])
    assert "S3 SELECTED" in joined
    assert "S1 eligible" in joined
    assert "S2 REJECTED" in joined
    assert "S4 REJECTED" in joined
    assert state["review_summary"] == "stub summary"
