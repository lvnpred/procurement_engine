# AGENTS.md — Coding Standards

Project: **Procurement Decision Agent** (LangGraph + deterministic decision engine).

Standards below are adapted from the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html)
and [LangGraph best practices](https://docs.langchain.com/oss/python/langgraph/). Follow these when
adding rules, scoring criteria, graph nodes, API routes, or UI screens.

## Python style (Google)

- **Indentation:** 4 spaces; continuation lines aligned or hanging-indented.
- **Line length:** 80 characters where reasonable; docstring summary line ≤ 80 chars.
- **Naming:** `module_name`, `ClassName`, `function_name`, `method_name`, `GLOBAL_CONSTANT`,
  `instance_var`, `function_parameter`. No single-letter names except loop counters (`i`, `j`, `k`)
  and `e` for exception handlers. Don't put the type in the name (`id_to_name_dict`).
- **Type hints:** annotate all public function arguments and return values in source. Use `from
  __future__ import annotations`. Type-check with `pyrefly`/`mypy` where configured.
- **Docstrings:** every public module, class, function, and method gets a triple-quoted `"""..."""`
  docstring — a one-line summary ending with a period, then a blank line, then details. Google-style
  `Args:`/`Returns:`/`Raises:` sections for anything non-trivial.
- **Strings:** f-strings first, then `%` formatting; avoid `"{}".format()`.
- **Imports:** standard library → third-party → first-party, one import per line, no `import *`.

## Domain rules (deterministic engine)

- **Two error classes, never mixed:** structural/domain violations raise
  `InvalidDecisionInputError` (fail fast); business-rule violations are collected as explainable
  `RejectedSupplier.reasons` (never raised).
- **No short-circuiting:** evaluate every mandatory rule for every supplier so one supplier can
  surface all its rejection reasons.
- **Determinism is sacred:** rank on unrounded `float` (`-score, +price, +id`); `round(..., 2)` only
  at the presentation boundary (`display_score`). Guard `bool` vs `int` (`isinstance(x, bool)`)
  because `True` is an `int` subclass.
- **Configurability:** thresholds and weights live in SQLite, never in code. Add a rule by
  implementing one `EligibilityRule`; add a criterion by adding a `ScoringCriterion` + scorer and a
  `criteria` row. Weights of enabled criteria must sum to 1.0 within `1e-9`.

## LangGraph (agent) rules

- **State is an explicit contract:** `AgentState` is a `TypedDict`; each key is owned by exactly one
  node. Only `events` uses the `Annotated[list, operator.add]` append reducer.
- **Nodes are pure functions:** take state, return a partial-state update. Deterministic nodes
  (validate/eligibility/score/rank) do no I/O; only `identify_suppliers` (catalog), `review` (LLM),
  and `persist` (SQLite) touch the outside world.
- **Keep state lean:** don't stuff raw LLM responses or blobs into state — it is serialized on every
  node transition. Store the trace in SQLite, not in state.
- **Node boundaries = checkpoints:** one job per node; failures resume with less rework.
- **LLM never changes the decision:** the `review` node writes a summary after selection. It must
  fail soft (fall back to `TemplateReviewer`) so a missing key never breaks a run.
- **Every rejection is explainable:** the `apply_eligibility` node output and the per-supplier
  evaluation row both carry the exact reasons, so the UI and the LLM can explain any bypass.

## Project conventions

- **Layout:** `src/` packages (`decision_engine`, `agent`, `db`, `api`, `ui`); tests in `tests/`;
  docs in `docs/`. Keep files under 500 lines.
- **Persistence:** SQLite via stdlib `sqlite3` only — no ORM. Open a short-lived connection per call.
- **Validation:** enforce invariants at system boundaries (API schemas + model `__post_init__`).
- **Testing:** pytest. Cover boundary thresholds, multi-reason rejection, tie-breaking, malformed
  input, and one graph/API integration test each. `pythonpath = ["src"]` is configured.
