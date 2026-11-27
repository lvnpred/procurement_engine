"""SQLite persistence package."""

from .database import (
    create_run,
    get_criteria,
    get_run,
    get_rules,
    init_db,
    insert_run_event,
    insert_supplier_evaluation,
    list_runs,
    list_suppliers,
    list_suppliers_full,
    update_criteria,
    update_rule,
    upsert_supplier,
)
from .seed import seed_if_empty

__all__ = [
    "create_run",
    "get_criteria",
    "get_run",
    "get_rules",
    "init_db",
    "insert_run_event",
    "insert_supplier_evaluation",
    "list_runs",
    "list_suppliers",
    "list_suppliers_full",
    "seed_if_empty",
    "update_criteria",
    "update_rule",
    "upsert_supplier",
]
