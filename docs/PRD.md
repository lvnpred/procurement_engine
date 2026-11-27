# PRD — Procurement Decision Agent

## Problem

A procurement AI agent identifies multiple suppliers for a purchase request. The agent needs a
**deterministic decision engine** that evaluates each supplier against mandatory business rules,
computes configurable weighted scores, and selects the best eligible supplier — with an explainable
reason for every rejection.

## Goals

1. Deterministically select the best eligible supplier for a purchase request.
2. Report **all** rejection reasons per supplier (no short-circuiting).
3. Make every rule threshold and scoring weight **configurable at runtime** (no code change).
4. Expose the engine as a **deployable API** and a **traceable UI** that shows each node in the
   workflow, so a human or an LLM can understand *why* a decision was made.

## Users

- **Procurement agent (LLM)** — calls the API to get a selection + structured explanation.
- **Analyst / developer** — inspects node-level traces and tunes rules/weights in the UI.

## Functional requirements

- **FR1 — Selection.** `select_best_supplier(request, suppliers)` returns the selected supplier,
  score (2 dp), eligible IDs (ranked), and rejected suppliers with reasons.
- **FR2 — Mandatory rules.** Reject when price > `max_budget`, rating < `min_rating` (default 4.0),
  or delivery > `max_delivery_days` (default 7). All applicable reasons are collected.
- **FR3 — Weighted scoring.** Normalize each criterion to 0–100 and weight them (default price 40%,
  delivery 30%, rating 20%, preferred 10%). Component breakdowns are retained for audit.
- **FR4 — Tie-breaking.** Rank by unrounded score desc, then price asc, then supplier id
  lexicographically. Round to 2 dp for display only.
- **FR5 — Configuration.** Rules and criteria are stored in SQLite and loaded at run time. Enabled
  criterion weights must sum to 1.0 (± 1e-9).
- **FR6 — Agent workflow.** A LangGraph pipeline runs the stages as observable nodes:
  validate → identify → eligibility → score → rank → review → persist.
- **FR7 — Review.** A post-selection node writes a human-readable summary (DeepSeek LLM when a key
  is present, deterministic template otherwise). It never changes the selection.
- **FR8 — Observability.** Every node emits a trace event; each supplier evaluation (eligible or
  rejected) is stored with its score/component/reasons.
- **FR9 — API.** HTTP endpoints for decide, run traces, rules, criteria, and the supplier catalog.

## Non-functional requirements

- **Determinism:** same input + config ⇒ same output, regardless of LLM availability.
- **Explainability:** every rejection carries a human-readable reason.
- **Fail fast vs fail soft:** malformed input → structured validation error (HTTP 400); LLM outage →
  template fallback (never a failed decision).
- **Deployability:** single FastAPI service, Dockerfile, OpenAPI docs auto-generated.
- **Storage:** SQLite (stdlib), no external database service.

## Sample data (acceptance)

`max_budget = 50000`:

| Supplier | Price | Delivery | Rating | Preferred | Outcome |
|---|---|---|---|---|---|
| S1 | 45000 | 5 | 4.5 | yes | eligible, 40.57 |
| S2 | 42000 | 8 | 4.8 | no | rejected — delivery 8 > 7 |
| S3 | 48000 | 3 | 4.2 | yes | **selected, 45.54** |
| S4 | 51000 | 2 | 4.9 | yes | rejected — price 51000 > 50000 |

## Acceptance criteria

1. `select_best_supplier` on the sample returns S3 @ 45.54 with exactly two rejections (S2, S4).
2. A supplier violating all three rules reports all three reasons.
3. Boundary values (price == budget, rating == 4.0, delivery == 7) are eligible.
4. Editing a threshold/weight in the UI changes the next decision without a redeploy.
5. `POST /decide` returns the decision; `GET /runs/{id}` returns the full 7-node trace.
6. No `DEEPSEEK_API_KEY` ⇒ decisions still work (template review).
