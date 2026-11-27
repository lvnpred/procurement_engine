"""Seed the SQLite database with the handout's suppliers, rules, and criteria."""

from __future__ import annotations

import sqlite3

from .database import init_db

_DEFAULT_SUPPLIERS = [
    {"id": "S1", "name": "Alpha Supplies", "category": "laptop", "price": 45000, "delivery_days": 5, "rating": 4.5, "preferred": True},
    {"id": "S2", "name": "Beta Distributors", "category": "laptop", "price": 42000, "delivery_days": 8, "rating": 4.8, "preferred": False},
    {"id": "S3", "name": "Gamma Tech", "category": "laptop", "price": 48000, "delivery_days": 3, "rating": 4.2, "preferred": True},
    {"id": "S4", "name": "Delta Computers", "category": "laptop", "price": 51000, "delivery_days": 2, "rating": 4.9, "preferred": True},
    {"id": "S5", "name": "Epsilon IT", "category": "laptop", "price": 44000, "delivery_days": 6, "rating": 4.6, "preferred": False},
]

_DEFAULT_RULES = [
    ("max_budget", 1, None, "Price must not exceed the purchase request's max_budget."),
    ("min_rating", 1, 4.0, "Supplier rating must be at least this value."),
    ("max_delivery_days", 1, 7, "Delivery time must be this many days or fewer."),
]

_DEFAULT_CRITERIA = [
    ("price", 0.40, 1, "Cheaper quotes score higher (40% weight)."),
    ("delivery", 0.30, 1, "Faster delivery scores higher (30% weight)."),
    ("rating", 0.20, 1, "Higher rating scores higher (20% weight)."),
    ("preferred", 0.10, 1, "Preferred suppliers score full marks (10% weight)."),
]


def seed_if_empty(db_path: str) -> None:
    """Insert defaults only when each table is empty, so edits survive restarts.

    Uses a single connection with the ``with`` context manager so all inserts
    commit atomically (a bare ``close()`` would roll back uncommitted DML).
    """
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        if conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO suppliers (id, name, category, price, delivery_days, rating, preferred, active) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                [
                    (s["id"], s["name"], s["category"], s["price"], s["delivery_days"], s["rating"], int(s["preferred"]))
                    for s in _DEFAULT_SUPPLIERS
                ],
            )

        if conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO rules (id, name, enabled, threshold, description) VALUES (?, ?, ?, ?, ?)",
                [(name, name, enabled, threshold, description) for name, enabled, threshold, description in _DEFAULT_RULES],
            )

        if conn.execute("SELECT COUNT(*) FROM criteria").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO criteria (id, name, weight, enabled, description) VALUES (?, ?, ?, ?, ?)",
                [(name, name, weight, enabled, description) for name, weight, enabled, description in _DEFAULT_CRITERIA],
            )
