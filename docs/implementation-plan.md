# Implementation Plan — Procurement Decision Agent

Build order with acceptance criteria. Each task is independently verifiable.

## 1. Scaffold project
- `pyproject.toml`, `src/` package layout, `AGENTS.md`, `.gitignore`, `.env.example`, `Dockerfile`.
- **Done when:** `pip install -e ".[dev]"` succeeds and imports resolve.

## 2. Deterministic engine core
- `decision_engine/{models,rules,scoring,config,engine}.py`.
- **Done when:** `select_best_supplier` matches the reference output for the sample.

## 3. Engine unit tests
- Boundary thresholds, multi-reason rejection, tie-breaking (unrounded/price/id), empty input,
  malformed input, duplicate IDs.
- **Done when:** `pytest tests/test_decision_engine.py` is green.

## 4. SQLite persistence + seed
- `db/{database,seed}.py`: schema, catalog, rules/criteria CRUD, run/trace/evaluation storage, seed.
- **Done when:** `seed_if_empty` populates S1–S5, 3 rules, 4 criteria on first run.

## 5. LangGraph graph
- `agent/{state,nodes,reviewers,graph}.py`: 7-node pipeline, append-reducer trace, pluggable reviewer.
- **Done when:** `test_graph.py` shows the correct winner and a 7-event persisted trace.

## 6. FastAPI surface
- `api/{main,routes,schemas}.py`: `/decide`, `/runs`, `/runs/{id}`, `/rules`, `/criteria`,
  `/suppliers`, `/health`; `InvalidDecisionInputError` → 400.
- **Done when:** `test_api.py` green; `/docs` renders OpenAPI.

## 7. Streamlit UI
- `ui/app.py`: run, trace (static graph + per-node expanders), rules/criteria editor, catalog.
- **Done when:** a decision run from the UI shows the winner and a clickable 7-node trace.

## 8. Config validation & integration tests
- Weight-sum and threshold guards (API + engine); config-change-takes-effect test.
- **Done when:** `pytest` is fully green.

## 9. Deployment
- Dockerfile + run instructions; OpenAPI docs; `.env` handling.
- **Done when:** `docker build` + `docker run` serve `/health` and `/decide`.

## Out of scope (deliberate)
- Authentication/authorization, multi-user tenancy, migrations tooling, async queueing, and
  dynamic graph branching (the pipeline is linear today). Supplier *discovery* beyond the seeded
  catalog is a plug-in point (`identify_suppliers`) but not implemented.
