"""Streamlit UI: run decisions, inspect the node trace, and edit rules/criteria.

Talks to the FastAPI over HTTP so the "deployable API" story is exercised from
the UI itself. Run with: streamlit run src/ui/app.py
"""

from __future__ import annotations

import json

import httpx
import streamlit as st

NODE_NAMES = [
    "validate_input",
    "identify_suppliers",
    "apply_eligibility",
    "score_suppliers",
    "rank_and_select",
    "review",
    "persist",
]

st.set_page_config(page_title="Procurement Decision Agent", layout="wide")


# --------------------------------------------------------------------------
# API helpers
# --------------------------------------------------------------------------

def _get(base_url: str, path: str):
    response = httpx.get(f"{base_url}{path}", timeout=15)
    if response.status_code >= 400:
        st.error(f"GET {path} -> {response.status_code}: {response.text}")
        st.stop()
    return response.json()


def _post(base_url: str, path: str, payload: dict):
    response = httpx.post(f"{base_url}{path}", json=payload, timeout=60)
    if response.status_code >= 400:
        st.error(f"POST {path} -> {response.status_code}: {response.text}")
        return None
    return response.json()


def _put(base_url: str, path: str, payload: dict):
    response = httpx.put(f"{base_url}{path}", json=payload, timeout=15)
    if response.status_code >= 400:
        st.error(f"PUT {path} -> {response.status_code}: {response.text}")
        return None
    return response.json()


# --------------------------------------------------------------------------
# Static graph rendering
# --------------------------------------------------------------------------

def render_graph(executed_nodes: list[str]) -> None:
    """Render the fixed seven-node pipeline, highlighting executed nodes."""
    boxes = []
    for name in NODE_NAMES:
        color = "#16a34a" if name in executed_nodes else "#64748b"
        boxes.append(
            f'<div style="background:{color};color:#fff;border-radius:8px;'
            f'padding:10px 14px;font-size:12px;white-space:nowrap;">{name}</div>'
        )
    arrow = '<div style="color:#94a3b8;font-size:18px;padding:0 4px;">\u2192</div>'
    html = (
        '<div style="display:flex;align-items:center;flex-wrap:wrap;gap:2px;">'
        + arrow.join(boxes)
        + "</div>"
    )
    st.markdown(html, unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------

st.sidebar.title("Procurement Agent")
base_url = st.sidebar.text_input("API base URL", value="http://localhost:8000")
st.sidebar.caption("Start the API first: `uvicorn api.main:app --reload`")
st.sidebar.caption("LLM review uses DeepSeek when `DEEPSEEK_API_KEY` is set.")

tab_run, tab_trace, tab_config, tab_suppliers = st.tabs(
    ["Run Decision", "Workflow Trace", "Rules & Criteria", "Suppliers"]
)

# --------------------------------------------------------------------------
# Run Decision
# --------------------------------------------------------------------------

with tab_run:
    st.subheader("Run a decision")
    with st.form("decide_form"):
        col1, col2, col3 = st.columns(3)
        item = col1.text_input("Item", value="Laptop")
        quantity = col2.number_input("Quantity", min_value=1, value=10)
        max_budget = col3.number_input("Max budget", min_value=0.0, value=50000.0)

        use_catalog = st.checkbox("Use catalog suppliers (ignore pasted JSON)", value=True)
        raw_suppliers = st.text_area(
            "Suppliers JSON (optional)",
            placeholder='[{"id": "S1", "price": 45000, "delivery_days": 5, "rating": 4.5, "preferred": true}]',
            height=120,
        )
        submitted = st.form_submit_button("Run decision")

    if submitted:
        payload = {
            "purchase_request": {"item": item, "quantity": quantity, "max_budget": max_budget},
        }
        if not use_catalog and raw_suppliers.strip():
            try:
                payload["suppliers"] = json.loads(raw_suppliers)
            except json.JSONDecodeError as exc:
                st.error(f"Suppliers JSON is invalid: {exc}")
                st.stop()
        result = _post(base_url, "/decide", payload)
        if result:
            st.session_state["run_id"] = result["run_id"]
            st.session_state["last_result"] = result

    if "last_result" in st.session_state:
        result = st.session_state["last_result"]
        st.markdown("### Result")
        c1, c2, c3 = st.columns(3)
        c1.metric("Selected supplier", result["selected_supplier"] or "—")
        c2.metric("Score", result["score"] if result["score"] is not None else "—")
        c3.metric("Run ID", result["run_id"][:12])

        suppliers = result.get("suppliers", [])
        if suppliers:
            status_icons = {
                "selected": "✅ Selected",
                "eligible": "Eligible",
                "rejected": "❌ Rejected",
            }
            rows = []
            for supplier in suppliers:
                components = ", ".join(
                    f"{k}={v}" for k, v in (supplier.get("component_scores") or {}).items()
                ) or "—"
                rows.append(
                    {
                        "Supplier": supplier["id"],
                        "Status": status_icons.get(supplier["status"], supplier["status"]),
                        "Score": supplier["score"] if supplier["score"] is not None else "—",
                        "Components": components,
                        "Why": supplier["explanation"],
                    }
                )
            st.dataframe(rows, use_container_width=True, hide_index=True)

        st.markdown("**Decision explanation:**")
        st.info(result["review_summary"])

# --------------------------------------------------------------------------
# Workflow Trace
# --------------------------------------------------------------------------

with tab_trace:
    st.subheader("Workflow trace")
    run_id = st.text_input("Run ID", value=st.session_state.get("run_id", ""))
    if run_id:
        run = _get(base_url, f"/runs/{run_id}")
        if run:
            executed = [e["node"] for e in run["events"]]
            render_graph(executed)
            st.markdown("---")
            for event in run["events"]:
                with st.expander(f"{event['step']}. {event['node']} ({event['status']})", expanded=False):
                    st.write("**Outputs:**")
                    st.json(event["outputs"])
            if run.get("evaluations"):
                st.markdown("**Per-supplier evaluation:**")
                st.dataframe(
                    [
                        {
                            "supplier": e["supplier_id"],
                            "eligible": e["eligible"],
                            "score": e["display_score"],
                            "components": e["component_scores"],
                            "rejections": e["rejection_reasons"],
                        }
                        for e in run["evaluations"]
                    ],
                    use_container_width=True,
                )

# --------------------------------------------------------------------------
# Rules & Criteria (configuration)
# --------------------------------------------------------------------------

with tab_config:
    st.subheader("Mandatory rules")
    rules = _get(base_url, "/rules")
    st.caption("Thresholds take effect on the next decision — no redeploy needed.")
    for rule in rules:
        name = rule["name"]
        col1, col2, col3 = st.columns([3, 2, 1])
        col1.write(f"**{name}** — {rule.get('description') or ''}")
        if name == "max_budget":
            col2.caption("Threshold comes from the purchase request.")
            new_threshold = None
        else:
            new_threshold = col2.number_input(
                f"{name} threshold",
                value=float(rule["threshold"]),
                key=f"rule_{name}",
            )
        new_enabled = col3.checkbox("enabled", value=bool(rule["enabled"]), key=f"rule_en_{name}")
        if st.button("Save", key=f"rule_save_{name}"):
            if new_threshold is not None:
                _put(base_url, f"/rules/{name}", {"threshold": new_threshold, "enabled": new_enabled})
            st.rerun()

    st.markdown("---")
    st.subheader("Scoring criteria")
    st.caption("Weights of enabled criteria must sum to 1.0.")
    criteria = _get(base_url, "/criteria")
    updates = []
    for criterion in criteria:
        name = criterion["name"]
        col1, col2, col3 = st.columns([2, 2, 1])
        col1.write(f"**{name}**")
        weight = col2.number_input(
            f"{name} weight", min_value=0.0, max_value=1.0, value=float(criterion["weight"]), step=0.05, key=f"crit_{name}"
        )
        enabled = col3.checkbox("enabled", value=bool(criterion["enabled"]), key=f"crit_en_{name}")
        updates.append({"name": name, "weight": weight, "enabled": enabled})
    if st.button("Save criteria"):
        _put(base_url, "/criteria", {"criteria": updates})
        st.rerun()

# --------------------------------------------------------------------------
# Suppliers (catalog)
# --------------------------------------------------------------------------

with tab_suppliers:
    st.subheader("Supplier catalog")
    catalog = _get(base_url, "/suppliers")
    st.dataframe(catalog, use_container_width=True)
    with st.form("supplier_form"):
        st.markdown("**Add / update supplier**")
        c1, c2, c3, c4, c5 = st.columns(5)
        s_id = c1.text_input("id", value="S6")
        s_price = c2.number_input("price", min_value=0.0, value=40000.0)
        s_delivery = c3.number_input("delivery_days", min_value=0, value=5)
        s_rating = c4.number_input("rating", min_value=0.0, max_value=5.0, value=4.5)
        s_preferred = c5.checkbox("preferred", value=False)
        if st.form_submit_button("Save supplier"):
            _post(
                base_url,
                "/suppliers",
                {
                    "id": s_id,
                    "name": s_id,
                    "category": "laptop",
                    "price": s_price,
                    "delivery_days": int(s_delivery),
                    "rating": s_rating,
                    "preferred": s_preferred,
                    "active": True,
                },
            )
            st.rerun()
