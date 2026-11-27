"""SQLite persistence for suppliers, rules, criteria, runs, and node traces.

Uses only the standard-library :mod:`sqlite3` (no ORM) to stay dependency-light.
Each function opens its own short-lived connection, which is safe across
FastAPI's thread pool and keeps the layer trivially testable with a temp file.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT,
    price REAL NOT NULL,
    delivery_days INTEGER NOT NULL,
    rating REAL NOT NULL,
    preferred INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS rules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    enabled INTEGER NOT NULL DEFAULT 1,
    threshold REAL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS criteria (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    weight REAL NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    description TEXT
);

CREATE TABLE IF NOT EXISTS purchase_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    max_budget REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    request_id INTEGER,
    selected_supplier TEXT,
    score REAL,
    config_snapshot TEXT,
    review_summary TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    step INTEGER NOT NULL,
    node TEXT NOT NULL,
    status TEXT NOT NULL,
    inputs TEXT,
    outputs TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS supplier_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    eligible INTEGER NOT NULL,
    unrounded_score REAL,
    display_score REAL,
    component_scores TEXT,
    rejection_reasons TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str) -> None:
    """Create the schema if it does not already exist."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.executescript(_SCHEMA)


# --------------------------------------------------------------------------
# Suppliers (catalog)
# --------------------------------------------------------------------------

def _supplier_engine_fields(row: sqlite3.Row) -> dict[str, Any]:
    """Project a catalog row down to the fields the engine consumes."""
    return {
        "id": row["id"],
        "price": row["price"],
        "delivery_days": row["delivery_days"],
        "rating": row["rating"],
        "preferred": bool(row["preferred"]),
    }


def list_suppliers(db_path: str, active_only: bool = True) -> list[dict[str, Any]]:
    """Return engine-ready supplier dicts from the catalog."""
    query = "SELECT id, price, delivery_days, rating, preferred FROM suppliers"
    if active_only:
        query += " WHERE active = 1"
    query += " ORDER BY id"
    with _connect(db_path) as conn:
        rows = conn.execute(query).fetchall()
    return [_supplier_engine_fields(row) for row in rows]


def list_suppliers_full(db_path: str) -> list[dict[str, Any]]:
    """Return the full catalog (with name/category/active) for the UI."""
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM suppliers ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def upsert_supplier(db_path: str, supplier: dict[str, Any]) -> None:
    """Insert or replace a single catalog supplier."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO suppliers (id, name, category, price, delivery_days, rating, preferred, active)
            VALUES (:id, :name, :category, :price, :delivery_days, :rating, :preferred, :active)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                category = excluded.category,
                price = excluded.price,
                delivery_days = excluded.delivery_days,
                rating = excluded.rating,
                preferred = excluded.preferred,
                active = excluded.active
            """,
            {
                "id": supplier["id"],
                "name": supplier.get("name", supplier["id"]),
                "category": supplier.get("category"),
                "price": supplier["price"],
                "delivery_days": supplier["delivery_days"],
                "rating": supplier["rating"],
                "preferred": int(supplier["preferred"]),
                "active": int(supplier.get("active", True)),
            },
        )


# --------------------------------------------------------------------------
# Rules and criteria (configuration)
# --------------------------------------------------------------------------

def get_rules(db_path: str) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT name, enabled, threshold, description FROM rules ORDER BY name").fetchall()
    return [dict(row) for row in rows]


def update_rule(db_path: str, name: str, threshold: float, enabled: bool) -> None:
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE rules SET threshold = :threshold, enabled = :enabled WHERE name = :name",
            {"name": name, "threshold": threshold, "enabled": int(enabled)},
        )
        if cur.rowcount == 0:
            raise KeyError(f"Unknown rule: {name!r}.")


def get_criteria(db_path: str) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT name, weight, enabled, description FROM criteria ORDER BY name").fetchall()
    return [dict(row) for row in rows]


def update_criteria(db_path: str, name: str, weight: float, enabled: bool) -> None:
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE criteria SET weight = :weight, enabled = :enabled WHERE name = :name",
            {"name": name, "weight": weight, "enabled": int(enabled)},
        )
        if cur.rowcount == 0:
            raise KeyError(f"Unknown criterion: {name!r}.")


# --------------------------------------------------------------------------
# Runs and traces
# --------------------------------------------------------------------------

def create_run(
    db_path: str,
    *,
    item: str,
    quantity: int,
    max_budget: float,
    selected_supplier: str | None,
    score: float | None,
    config_snapshot: dict[str, Any],
    review_summary: str,
) -> str:
    """Persist a run header and its purchase request; returns the run id."""
    run_id = uuid.uuid4().hex
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO purchase_requests (item, quantity, max_budget, created_at) VALUES (?, ?, ?, ?)",
            (item, quantity, max_budget, _now()),
        )
        request_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO runs (id, request_id, selected_supplier, score, config_snapshot, review_summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                selected_supplier,
                score,
                json.dumps(config_snapshot),
                review_summary,
                _now(),
            ),
        )
    return run_id


def insert_run_event(db_path: str, run_id: str, event: dict[str, Any]) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO run_events (run_id, step, node, status, inputs, outputs, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                event.get("step"),
                event.get("node"),
                event.get("status", "ok"),
                json.dumps(event.get("inputs", {})),
                json.dumps(event.get("outputs", {})),
                _now(),
            ),
        )


def insert_supplier_evaluation(
    db_path: str,
    run_id: str,
    *,
    supplier_id: str,
    eligible: bool,
    unrounded_score: float | None = None,
    display_score: float | None = None,
    component_scores: dict[str, float] | None = None,
    rejection_reasons: list[str] | None = None,
) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO supplier_evaluations
                (run_id, supplier_id, eligible, unrounded_score, display_score, component_scores, rejection_reasons)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                supplier_id,
                int(eligible),
                unrounded_score,
                display_score,
                json.dumps(component_scores or {}),
                json.dumps(rejection_reasons or []),
            ),
        )


def get_run(db_path: str, run_id: str) -> dict[str, Any] | None:
    """Return a run with its ordered events and per-supplier evaluations."""
    with _connect(db_path) as conn:
        run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if run is None:
            return None
        events = conn.execute(
            "SELECT step, node, status, inputs, outputs FROM run_events WHERE run_id = ? ORDER BY step",
            (run_id,),
        ).fetchall()
        evaluations = conn.execute(
            "SELECT supplier_id, eligible, unrounded_score, display_score, component_scores, rejection_reasons "
            "FROM supplier_evaluations WHERE run_id = ? ORDER BY supplier_id",
            (run_id,),
        ).fetchall()

    result = dict(run)
    result["events"] = [
        {
            "step": e["step"],
            "node": e["node"],
            "status": e["status"],
            "inputs": json.loads(e["inputs"]),
            "outputs": json.loads(e["outputs"]),
        }
        for e in events
    ]
    result["evaluations"] = [
        {
            "supplier_id": e["supplier_id"],
            "eligible": bool(e["eligible"]),
            "unrounded_score": e["unrounded_score"],
            "display_score": e["display_score"],
            "component_scores": json.loads(e["component_scores"]),
            "rejection_reasons": json.loads(e["rejection_reasons"]),
        }
        for e in evaluations
    ]
    return result


def list_runs(db_path: str, limit: int = 50) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, selected_supplier, score, review_summary, created_at FROM runs "
            "ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
