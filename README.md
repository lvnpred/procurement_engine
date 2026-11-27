# Procurement Decision Agent

A LangGraph-based agent that picks the best eligible supplier for a purchase request using a
**deterministic decision engine**. Every rejection is explainable, every rule/weight is configurable
at runtime (SQLite), and a Streamlit UI lets you watch each node in the workflow.

## Architecture

```
POST /decide ─▶ LangGraph (7 nodes) ─▶ SQLite (suppliers · rules · criteria · runs · traces)
                     │
        FastAPI ── /decide · /runs/{id} · /rules · /criteria · /suppliers · /health
                     │
        Streamlit UI ── Run decision · Workflow trace · Rules & criteria · Suppliers
```

| Node | Purpose | I/O |
|---|---|---|
| `validate_input` | Parse + validate request (fail fast) | pure |
| `identify_suppliers` | Source suppliers from payload or catalog | catalog |
| `apply_eligibility` | All mandatory rules → all rejection reasons | pure |
| `score_suppliers` | Weighted component scores (40/30/20/10) | pure |
| `rank_and_select` | Deterministic `-score, +price, +id` tie-break | pure |
| `review` | Human-readable summary (DeepSeek or template) | LLM |
| `persist` | Write run + trace + evaluations to SQLite | SQLite |

## Quickstart

```bash
# 1. Install
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 2. (optional) LLM review — else a deterministic template is used
cp .env.example .env   # set DEEPSEEK_API_KEY

# 3. Run the API (deployable surface)
uvicorn api.main:app --reload        # http://localhost:8000/docs

# 4. Run the UI in a second terminal
streamlit run src/ui/app.py          # http://localhost:8501
```

## Example

```bash
curl -s http://localhost:8000/decide -X POST -H 'Content-Type: application/json' -d '{
  "purchase_request": {"item": "Laptop", "quantity": 10, "max_budget": 50000},
  "suppliers": [
    {"id": "S1", "price": 45000, "delivery_days": 5, "rating": 4.5, "preferred": true},
    {"id": "S2", "price": 42000, "delivery_days": 8, "rating": 4.8, "preferred": false},
    {"id": "S3", "price": 48000, "delivery_days": 3, "rating": 4.2, "preferred": true},
    {"id": "S4", "price": 51000, "delivery_days": 2, "rating": 4.9, "preferred": true}
  ]
}'
```

→ `selected_supplier: "S3"`, `score: 45.54`, with S2/S4 rejected for explainable reasons.

## Tests

```bash
pytest
```

## Configuration

Rules (thresholds) and criteria (weights) live in SQLite and take effect on the next decision — no
redeploy. Edit them in the UI's **Rules & Criteria** tab, or via `PUT /rules/{name}` and
`PUT /criteria`. Enabled criterion weights must sum to 1.0.

## Docker

```bash
docker build -t procurement-agent .
docker run -p 8000:8000 procurement-agent
```

## Environment

| Variable | Default | Purpose |
|---|---|---|
| `DEEPSEEK_API_KEY` | — | Enables the LLM review node (DeepSeek) |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | DeepSeek endpoint |
| `DEEPSEEK_MODEL` | `deepseek-chat` | DeepSeek model |
| `PROCUREMENT_DB` | `./data/procurement.db` | SQLite file path |
