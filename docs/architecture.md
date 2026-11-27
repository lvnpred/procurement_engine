# Architecture — Procurement Decision Agent

## Overview

The system wraps a deterministic decision engine in a LangGraph pipeline, persists configuration and
runs in SQLite, and exposes the whole thing through a FastAPI and a Streamlit UI.

```
        ┌───────────────────────────────────────────────┐
        │  Streamlit UI (run / trace / rules / catalog) │
        └───────────────────┬───────────────────────────┘
                            │ HTTP (JSON)
                  ┌─────────▼─────────┐
                  │  FastAPI (OpenAPI)│  /decide /runs/{id} /rules /criteria /suppliers /health
                  └─────────┬─────────┘
                            │
                  ┌─────────▼──────────────────────────────────────────┐
                  │ LangGraph (7 nodes)                                │
                  │  validate_input → identify_suppliers →             │
                  │  apply_eligibility → score_suppliers →             │
                  │  rank_and_select → review → persist                │
                  └─────────┬──────────────────────────────────────────┘
                            │
                  ┌─────────▼─────────┐
                  │  SQLite           │  suppliers · rules · criteria ·
                  │                   │  purchase_requests · runs · run_events · supplier_evaluations
                  └───────────────────┘
```

## Components

### `decision_engine/` — deterministic core (pure, no I/O)

- `models.py` — `PurchaseRequest`, `Supplier`, `RejectedSupplier`, `EvaluatedSupplier`,
  `DecisionResult`, `InvalidDecisionInputError`. Structural validation in `__post_init__`.
- `rules.py` — `EligibilityRule` protocol + `MaxBudgetRule`, `MinRatingRule`, `MaxDeliveryDaysRule`.
  Each returns an optional rejection reason.
- `scoring.py` — `ScoringCriterion` (name, weight, scorer) + normalization scorers (price, delivery,
  rating, preferred).
- `config.py` — `DecisionEngineConfig` (validates weights sum to 1.0) + `build_config(rules_rows,
  criteria_rows)` which reconstructs rules/criteria from database rows.
- `engine.py` — granular pure functions (`parse_*`, `apply_eligibility_rules`, `score_suppliers`,
  `rank_suppliers`) composed by `SupplierDecisionEngine.evaluate` and the `select_best_supplier`
  entry point.

### `agent/` — LangGraph orchestration

- `state.py` — `AgentState` (TypedDict). `events` uses `Annotated[list, operator.add]`.
- `nodes.py` — one function per node; each returns a partial-state update + a trace event.
- `reviewers.py` — `Reviewer` protocol, `TemplateReviewer` (deterministic), `DeepSeekReviewer`
  (OpenAI-compatible chat, fail-soft), `build_reviewer()` factory keyed off `DEEPSEEK_API_KEY`.
- `graph.py` — `build_graph(db_path, reviewer)` compiles the 7-node linear graph; `run_decision`
  invokes it.

### `db/` — SQLite persistence

- `database.py` — schema + helpers (`list_suppliers`, `get/update_rules`, `get/update_criteria`,
  `create_run`, `insert_run_event`, `insert_supplier_evaluation`, `get_run`, `list_runs`).
- `seed.py` — seeds the handout suppliers (S1–S4 + S5), rules, and criteria on first run.

### `api/` — deployable surface

- `main.py` — `create_app(db_path, reviewer)` factory + module-level `app`; maps
  `InvalidDecisionInputError` → HTTP 400.
- `routes.py` — `/decide`, `/runs`, `/runs/{id}`, `/rules`, `/rules/{name}`, `/criteria`,
  `/suppliers`, `/health`. `/decide` loads config from SQLite, invokes the graph, returns the result.
- `schemas.py` — Pydantic request/response models.

### `ui/` — Streamlit node tracker

Four tabs: **Run Decision**, **Workflow Trace** (static 7-node graph + per-node expanders),
**Rules & Criteria** (edit thresholds/weights with sum validation), **Suppliers** (catalog CRUD).
Talks to the API over HTTP.

## Key design decisions

1. **Determinism vs. agentic:** nodes 1–5 are pure functions; the LLM only appears in `review`,
   after selection, and writes text only. A missing key degrades to a template, never a wrong pick.
2. **Granular engine + graph parity:** the engine exposes the same stages the graph runs, so the
   reference `select_best_supplier` and the graph share one implementation.
3. **Config in SQLite, not code:** `build_config` reconstructs rules/criteria from rows, so the UI
   can change behavior at runtime. Each run snapshots its config for auditability.
4. **No short-circuit, no silent rounding:** all reasons collected; tie-break on unrounded floats,
   `round(2)` deferred to display.
5. **Observability as first-class:** every node emits an event; the run + trace + per-supplier
   evaluation are queryable by run id.

## Data model

```
suppliers(id PK, name, category, price, delivery_days, rating, preferred, active)
rules(id PK, name UNIQUE, enabled, threshold, description)
criteria(id PK, name UNIQUE, weight, enabled, description)
purchase_requests(id PK, item, quantity, max_budget, created_at)
runs(id PK, request_id, selected_supplier, score, config_snapshot, review_summary, created_at)
run_events(id PK, run_id, step, node, status, inputs, outputs, created_at)
supplier_evaluations(id PK, run_id, supplier_id, eligible, unrounded_score, display_score,
                     component_scores, rejection_reasons)
```

## Error handling

- **Structural/domain errors** (bad field, NaN, duplicates) raise `InvalidDecisionInputError` in the
  relevant node; FastAPI returns HTTP 400 with the message.
- **Business rejections** are data (`RejectedSupplier.reasons`), surfaced in the response, trace, and
  review summary.
- **LLM outage** is swallowed by `DeepSeekReviewer` and replaced with the template summary.

## Deployment

Single service: `uvicorn api.main:app` (Dockerfile provided). The Streamlit UI is a separate
process/client. OpenAPI docs at `/docs`.
