"""API integration tests using FastAPI's TestClient."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import create_app

SAMPLE_PAYLOAD = {
    "purchase_request": {"item": "Laptop", "quantity": 10, "max_budget": 50000},
    "suppliers": [
        {"id": "S1", "price": 45000, "delivery_days": 5, "rating": 4.5, "preferred": True},
        {"id": "S2", "price": 42000, "delivery_days": 8, "rating": 4.8, "preferred": False},
        {"id": "S3", "price": 48000, "delivery_days": 3, "rating": 4.2, "preferred": True},
        {"id": "S4", "price": 51000, "delivery_days": 2, "rating": 4.9, "preferred": True},
    ],
}


@pytest.fixture
def client(tmp_path):
    app = create_app(db_path=str(tmp_path / "procurement.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_decide_returns_s3(client):
    response = client.post("/decide", json=SAMPLE_PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert body["selected_supplier"] == "S3"
    assert body["score"] == 45.54
    assert body["eligible_ids"] == ["S3", "S1"]
    assert body["run_id"]

    outcomes = body["suppliers"]
    assert len(outcomes) == 4
    by_id = {outcome["id"]: outcome for outcome in outcomes}
    assert by_id["S3"]["status"] == "selected"
    assert by_id["S1"]["status"] == "eligible"
    assert by_id["S2"]["status"] == "rejected"
    assert "delivery" in by_id["S2"]["explanation"]
    assert "S4" in by_id["S4"]["explanation"]

    # Raw supplier facts are carried through for the UI report.
    assert by_id["S3"]["price"] == 48000
    assert by_id["S3"]["rating"] == 4.2
    assert by_id["S2"]["delivery_days"] == 8
    assert by_id["S2"]["preferred"] is False


def test_decide_invalid_input_returns_400(client):
    payload = {
        "purchase_request": {"item": "Laptop", "quantity": 0, "max_budget": 50000},
        "suppliers": [],
    }
    response = client.post("/decide", json=payload)
    assert response.status_code == 400
    assert "quantity" in response.json()["detail"]


def test_run_trace_is_retrievable(client):
    response = client.post("/decide", json=SAMPLE_PAYLOAD)
    run_id = response.json()["run_id"]

    trace = client.get(f"/runs/{run_id}")
    assert trace.status_code == 200
    assert len(trace.json()["events"]) == 7


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_chat_endpoint_uses_client(tmp_path):
    from fastapi.testclient import TestClient

    class StubClient:
        def complete(self, messages, tools):
            return {"role": "assistant", "content": "stub reply"}

    app = create_app(db_path=str(tmp_path / "procurement.db"), chat_client=StubClient())
    with TestClient(app) as chat_client:
        response = chat_client.post("/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "stub reply"
    assert body["steps"] == []
    assert body["decision"] is None


def test_rules_and_criteria_readable(client):
    rules = client.get("/rules").json()
    assert {r["name"] for r in rules} == {"max_budget", "min_rating", "max_delivery_days"}
    criteria = client.get("/criteria").json()
    assert {c["name"] for c in criteria} == {"price", "delivery", "rating", "preferred"}


def test_criteria_weight_validation(client):
    bad = {"criteria": [
        {"name": "price", "weight": 0.5, "enabled": True},
        {"name": "delivery", "weight": 0.5, "enabled": True},
        {"name": "rating", "weight": 0.5, "enabled": True},
        {"name": "preferred", "weight": 0.5, "enabled": True},
    ]}
    response = client.put("/criteria", json=bad)
    assert response.status_code == 400
    assert "sum to 1.0" in response.json()["detail"]
