"""Streamlit UI: modern agentic procurement copilot.

Layout: a slim sidebar for connection settings, then a tabbed main area —
Copilot (chat), Suppliers, Rules & criteria, and History. Each assistant turn
shows a visible thinking process and, for decisions, clear supplier cards.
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

STATUS_META = {
    "selected": ("🏆 Selected", "#16a34a"),
    "eligible": ("Eligible", "#2563eb"),
    "rejected": ("Rejected", "#dc2626"),
}

SUGGESTIONS = [
    "Best laptop for 10 units under 50,000",
    "Why was S2 rejected?",
    "Show the supplier catalog",
    "What are the rules and weights?",
]

WELCOME = (
    "Hi! I'm your **procurement copilot**. Ask me to find the best supplier "
    "(e.g. *“best laptop for 10 units under 50k”*), explain a rejection, or show "
    "the catalog and rules. I'll show every step I take."
)

st.set_page_config(page_title="Procurement Copilot", page_icon="📦", layout="wide")


# --------------------------------------------------------------------------
# API helpers
# --------------------------------------------------------------------------

def _get(base_url: str, path: str):
    try:
        response = httpx.get(f"{base_url}{path}", timeout=15)
        response.raise_for_status()
        return response.json()
    except Exception:
        return None


def _post(base_url: str, path: str, payload: dict, timeout: float = 120):
    try:
        response = httpx.post(f"{base_url}{path}", json=payload, timeout=timeout)
        if response.status_code >= 400:
            detail = response.json().get("detail", response.text)
            st.error(f"{response.status_code}: {detail}")
            return None
        return response.json()
    except Exception as exc:
        st.error(f"API unreachable: {exc}")
        return None


def _put(base_url: str, path: str, payload: dict):
    try:
        response = httpx.put(f"{base_url}{path}", json=payload, timeout=15)
        if response.status_code >= 400:
            st.error(f"{response.status_code}: {response.text}")
            return None
        return response.json()
    except Exception as exc:
        st.error(f"API unreachable: {exc}")
        return None


@st.cache_data(ttl=10, show_spinner=False)
def _api_online(base_url: str) -> bool:
    try:
        return httpx.get(f"{base_url}/health", timeout=1.5).status_code == 200
    except Exception:
        return False


# --------------------------------------------------------------------------
# Rendering helpers
# --------------------------------------------------------------------------

def render_graph(executed_nodes: list[str]) -> None:
    """Render the fixed seven-node pipeline, highlighting executed nodes."""
    boxes = []
    for name in NODE_NAMES:
        color = "#16a34a" if name in executed_nodes else "#64748b"
        boxes.append(
            f'<div style="background:{color};color:#fff;border-radius:8px;'
            f'padding:6px 10px;font-size:11px;white-space:nowrap;">{name}</div>'
        )
    arrow = '<div style="color:#94a3b8;font-size:14px;padding:0 3px;">\u2192</div>'
    st.markdown(
        '<div style="display:flex;align-items:center;flex-wrap:wrap;gap:2px;">'
        + arrow.join(boxes)
        + "</div>",
        unsafe_allow_html=True,
    )


def _summarize(value) -> str:
    if isinstance(value, list):
        return f"{len(value)} item(s)"
    if isinstance(value, dict):
        if "error" in value:
            return str(value["error"])
        if "selected_supplier" in value:
            return f"selected {value.get('selected_supplier')} · score {value.get('score')}"
        parts = []
        for key, item in list(value.items())[:4]:
            parts.append(f"{key}: {len(item) if isinstance(item, (list, dict)) else item}")
        return ", ".join(parts)
    if value is None:
        return "—"
    return str(value)[:160]


def _render_steps(steps: list[dict], expanded: bool = False) -> None:
    """Render the agent's tool calls (and node trace) as a timeline."""
    if not steps:
        return
    count = len(steps)
    with st.expander(f"🧠 Thinking process · {count} step{'s' if count != 1 else ''}", expanded=expanded):
        for index, step in enumerate(steps, 1):
            tool = step.get("tool", "step")
            if tool == "thought":
                st.markdown(f"**{index}. 💭 Reasoning**")
                st.caption(step.get("result") or "")
                continue
            st.markdown(f"**{index}. 🛠️ `{tool}`**")
            if step.get("args"):
                st.caption("Input: " + json.dumps(step["args"]))
            trace = step.get("trace")
            if trace:
                render_graph([event["node"] for event in trace])
                for event in trace:
                    st.markdown(f"- **{event['step']}. {event['node']}** — {_summarize(event.get('outputs'))}")
            else:
                st.caption("Result: " + _summarize(step.get("result")))


def _status_pill(status: str) -> str:
    label, color = STATUS_META.get(status, (status, "#64748b"))
    return (
        f"<span style='background:{color};color:#fff;border-radius:999px;"
        f"padding:1px 8px;font-size:0.7rem;white-space:nowrap'>{label}</span>"
    )


def _render_decision(decision: dict) -> None:
    """Compact one-row-per-supplier table with every fact visible."""
    suppliers = decision.get("suppliers", [])
    selected = decision.get("selected_supplier")
    if selected:
        st.markdown(
            f"<div style='margin:2px 0 6px 0'>🏆 <b>Selected {selected}</b> · score {decision.get('score')}</div>",
            unsafe_allow_html=True,
        )
    else:
        st.warning("No eligible supplier matched the rules.")

    order = {"selected": 0, "eligible": 1, "rejected": 2}
    ranked = sorted(suppliers, key=lambda item: order.get(item["status"], 3))
    winner_score = ranked[0]["score"] if ranked else None

    rows = []
    for supplier in ranked:
        score = supplier["score"] if supplier["score"] is not None else "—"
        price = f"{supplier['price']:.0f}" if supplier.get("price") is not None else "—"
        delivery = f"{supplier['delivery_days']}d" if supplier.get("delivery_days") is not None else "—"
        rating = supplier["rating"] if supplier.get("rating") is not None else "—"
        preferred = "✓" if supplier.get("preferred") else "—"

        detail = []
        if supplier.get("component_scores"):
            detail.append(
                "<span style='color:#475569'>"
                + " · ".join(f"{name} {value:.2f}" for name, value in supplier["component_scores"].items())
                + "</span>"
            )
        if supplier["status"] == "selected" and len(ranked) > 1 and winner_score is not None:
            margin = winner_score - ranked[1]["score"]
            detail.append(f"<span style='color:#16a34a'>won by {margin:.2f}</span>")
        for reason in supplier.get("reasons") or []:
            detail.append(f"<span style='color:#b91c1c'>• {reason}</span>")

        rows.append(
            "<tr style='border-bottom:1px solid #f1f5f9;vertical-align:top'>"
            f"<td style='padding:5px 8px;white-space:nowrap'><b>{supplier['id']}</b></td>"
            f"<td style='padding:5px 8px'>{_status_pill(supplier['status'])}</td>"
            f"<td style='padding:5px 8px'><b>{score}</b></td>"
            f"<td style='padding:5px 8px'>{price}</td>"
            f"<td style='padding:5px 8px'>{delivery}</td>"
            f"<td style='padding:5px 8px'>{rating}</td>"
            f"<td style='padding:5px 8px'>{preferred}</td>"
            f"<td style='padding:5px 8px;font-size:0.74rem;line-height:1.35'>" + "<br>".join(detail) + "</td>"
            "</tr>"
        )

    header = (
        "<tr style='text-align:left;color:#64748b;font-size:0.72rem;border-bottom:1px solid #e2e8f0'>"
        "<th style='padding:3px 8px'>Supplier</th><th style='padding:3px 8px'>Status</th>"
        "<th style='padding:3px 8px'>Score</th><th style='padding:3px 8px'>Price</th>"
        "<th style='padding:3px 8px'>Delivery</th><th style='padding:3px 8px'>Rating</th>"
        "<th style='padding:3px 8px'>Pref</th><th style='padding:3px 8px'>Breakdown / Why</th></tr>"
    )
    st.markdown(
        "<table style='width:100%;border-collapse:collapse;font-size:0.82rem'>"
        + header + "".join(rows) + "</table>",
        unsafe_allow_html=True,
    )

    if decision.get("review_summary"):
        with st.expander("📝 Narrative summary", expanded=False):
            st.write(decision["review_summary"])


def _render_catalog(suppliers: list[dict]) -> None:
    """Compact one-row-per-supplier catalog table."""
    rows = []
    for supplier in suppliers:
        active = "✅" if supplier.get("active") else "⏸"
        rows.append(
            "<tr style='border-bottom:1px solid #f1f5f9'>"
            f"<td style='padding:5px 8px;white-space:nowrap'><b>{supplier['id']}</b></td>"
            f"<td style='padding:5px 8px'>{supplier.get('name') or ''}</td>"
            f"<td style='padding:5px 8px'>{supplier.get('category') or '—'}</td>"
            f"<td style='padding:5px 8px'>{supplier['price']:.0f}</td>"
            f"<td style='padding:5px 8px'>{supplier['delivery_days']}d</td>"
            f"<td style='padding:5px 8px'>{supplier['rating']}</td>"
            f"<td style='padding:5px 8px'>{'✓' if supplier['preferred'] else '—'}</td>"
            f"<td style='padding:5px 8px'>{active}</td>"
            "</tr>"
        )
    header = (
        "<tr style='text-align:left;color:#64748b;font-size:0.72rem;border-bottom:1px solid #e2e8f0'>"
        "<th style='padding:3px 8px'>ID</th><th style='padding:3px 8px'>Name</th>"
        "<th style='padding:3px 8px'>Category</th><th style='padding:3px 8px'>Price</th>"
        "<th style='padding:3px 8px'>Delivery</th><th style='padding:3px 8px'>Rating</th>"
        "<th style='padding:3px 8px'>Pref</th><th style='padding:3px 8px'>Active</th></tr>"
    )
    st.markdown(
        "<table style='width:100%;border-collapse:collapse;font-size:0.82rem'>"
        + header + "".join(rows) + "</table>",
        unsafe_allow_html=True,
    )


def _render_trace(run: dict) -> None:
    events = run.get("events") or []
    if not events:
        return
    render_graph([event["node"] for event in events])
    with st.expander("Node details", expanded=False):
        for event in events:
            st.markdown(f"**{event['step']}. {event['node']}**")
            st.json(event["outputs"])


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------

with st.sidebar:
    st.markdown("### ⚙️ Settings")
    base_url = st.text_input("API base URL", value="http://localhost:8000")

    if st.button("🧹 New conversation", width="stretch"):
        st.session_state.chat = [{"role": "assistant", "content": WELCOME, "steps": [], "decision": None}]
        st.rerun()

    st.divider()
    st.caption("**Agent tools**")
    st.caption("run_decision · list_suppliers · get_config · list_runs · get_run")
    online = _api_online(base_url)
    st.caption(f"{'🟢' if online else '🔴'} API {'online' if online else 'offline'}")


# --------------------------------------------------------------------------
# Header
# --------------------------------------------------------------------------

online = _api_online(base_url)
st.markdown(
    f"""
    <div style="display:flex;justify-content:space-between;align-items:center;
                padding:2px 0 14px 0;border-bottom:1px solid #e2e8f0;margin-bottom:14px;">
      <div>
        <div style="font-size:1.55rem;font-weight:700;letter-spacing:-0.02em;">📦 Procurement Copilot</div>
        <div style="color:#64748b;font-size:0.85rem;">
          Agentic supplier decisions · deterministic engine · fully explained
        </div>
      </div>
      <span style="background:{'#16a34a' if online else '#dc2626'};color:#fff;border-radius:999px;
                   padding:4px 12px;font-size:0.75rem;">● API {'online' if online else 'offline'}</span>
    </div>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------
# Tabs
# --------------------------------------------------------------------------

tab_copilot, tab_suppliers, tab_rules, tab_history = st.tabs(
    ["💬 Copilot", "🏷️ Suppliers", "⚙️ Rules & criteria", "🕘 History"]
)

# --- Copilot --------------------------------------------------------------

with tab_copilot:
    if "chat" not in st.session_state:
        st.session_state.chat = [{"role": "assistant", "content": WELCOME, "steps": [], "decision": None}]

    if len(st.session_state.chat) <= 1:
        chips = st.columns(len(SUGGESTIONS))
        for column, suggestion in zip(chips, SUGGESTIONS):
            if column.button(suggestion, width="stretch", key=f"sugg_{suggestion}"):
                st.session_state.pending = suggestion
                st.rerun()

    for index, message in enumerate(st.session_state.chat):
        with st.chat_message(message["role"], avatar="🧑‍💼" if message["role"] == "assistant" else "🧑"):
            st.markdown(message["content"])
            if message.get("steps"):
                _render_steps(message["steps"], expanded=(index == len(st.session_state.chat) - 1))
            if message.get("decision"):
                _render_decision(message["decision"])

    typed = st.chat_input("Ask about suppliers, rules, or request a decision…")
    pending = st.session_state.pop("pending", None)
    prompt = typed or pending

    if prompt:
        st.session_state.chat.append({"role": "user", "content": prompt})
        with st.chat_message("user", avatar="🧑"):
            st.markdown(prompt)

        api_messages = [
            {"role": message["role"], "content": message["content"]}
            for message in st.session_state.chat
        ]
        with st.chat_message("assistant", avatar="🧑‍💼"):
            with st.spinner("Thinking…"):
                response = _post(base_url, "/chat", {"messages": api_messages}, timeout=180)
            if response:
                st.markdown(response["reply"])
                if response.get("steps"):
                    _render_steps(response["steps"], expanded=True)
                if response.get("decision"):
                    _render_decision(response["decision"])
                st.session_state.chat.append(
                    {
                        "role": "assistant",
                        "content": response["reply"],
                        "steps": response.get("steps", []),
                        "decision": response.get("decision"),
                    }
                )
            else:
                st.error("No response from the API. Is it running?")

# --- Suppliers ------------------------------------------------------------

with tab_suppliers:
    catalog = _get(base_url, "/suppliers") or []
    if catalog:
        _render_catalog(catalog)
    else:
        st.info("No suppliers in the catalog yet.")

    with st.form("supplier_form"):
        st.markdown("**Add / update supplier**")
        supplier_id = st.text_input("id", value="S6")
        col_price, col_delivery = st.columns(2)
        supplier_price = col_price.number_input("price", min_value=0.0, value=40000.0)
        supplier_delivery = col_delivery.number_input("delivery_days", min_value=0, value=5)
        col_rating, col_preferred = st.columns(2)
        supplier_rating = col_rating.number_input("rating", min_value=0.0, max_value=5.0, value=4.5)
        supplier_preferred = col_preferred.checkbox("preferred", value=False)
        if st.form_submit_button("Save supplier"):
            _post(
                base_url,
                "/suppliers",
                {
                    "id": supplier_id,
                    "name": supplier_id,
                    "category": "laptop",
                    "price": supplier_price,
                    "delivery_days": int(supplier_delivery),
                    "rating": supplier_rating,
                    "preferred": supplier_preferred,
                    "active": True,
                },
            )
            st.rerun()

# --- Rules & criteria -----------------------------------------------------

with tab_rules:
    st.markdown("#### Mandatory rules")
    st.caption("Thresholds take effect on the next decision — no redeploy.")
    rules = _get(base_url, "/rules") or []
    for rule in rules:
        name = rule["name"]
        st.markdown(f"**{name}** — {rule.get('description') or ''}")
        if name == "max_budget":
            st.caption("Threshold comes from the purchase request.")
        else:
            col_value, col_enabled, col_save = st.columns([3, 1, 1])
            new_threshold = col_value.number_input(
                f"{name} threshold", value=float(rule["threshold"]), key=f"rule_{name}"
            )
            new_enabled = col_enabled.checkbox("enabled", value=bool(rule["enabled"]), key=f"rule_en_{name}")
            if col_save.button("Save", key=f"rule_save_{name}"):
                _put(base_url, f"/rules/{name}", {"threshold": new_threshold, "enabled": new_enabled})
                st.rerun()

    st.divider()
    st.markdown("#### Scoring criteria")
    criteria = _get(base_url, "/criteria") or []
    updates = []
    for criterion in criteria:
        name = criterion["name"]
        col_name, col_weight, col_enabled = st.columns([2, 2, 1])
        col_name.markdown(f"**{name}**")
        weight = col_weight.number_input(
            f"{name} weight", min_value=0.0, max_value=1.0,
            value=float(criterion["weight"]), step=0.05, key=f"crit_{name}",
        )
        enabled = col_enabled.checkbox("enabled", value=bool(criterion["enabled"]), key=f"crit_en_{name}")
        updates.append({"name": name, "weight": weight, "enabled": enabled})

    enabled_sum = sum(item["weight"] for item in updates if item["enabled"])
    if abs(enabled_sum - 1.0) < 1e-9:
        st.success(f"Enabled weights sum to {enabled_sum:.2f} ✓")
    else:
        st.warning(f"Enabled weights sum to {enabled_sum:.2f} — must be 1.00")

    if st.button("Save criteria", width="stretch"):
        _put(base_url, "/criteria", {"criteria": updates})
        st.rerun()

# --- History --------------------------------------------------------------

with tab_history:
    runs = _get(base_url, "/runs") or []
    if not runs:
        st.info("No decisions yet. Ask the copilot to run one.")
    else:
        st.dataframe(
            [
                {
                    "Run": run["id"][:8],
                    "Selected": run["selected_supplier"] or "—",
                    "Score": f"{run['score']}" if run["score"] is not None else "—",
                    "When": run["created_at"],
                }
                for run in runs
            ],
            width="stretch",
            hide_index=True,
        )
        options = {
            f"{run['id'][:8]} · {run['selected_supplier'] or 'none'} · {run['score']}": run["id"]
            for run in runs
        }
        choice = st.selectbox("Inspect a run", list(options))
        run = _get(base_url, f"/runs/{options[choice]}")
        if run:
            _render_trace(run)
            if run.get("evaluations"):
                st.dataframe(
                    [
                        {
                            "Supplier": evaluation["supplier_id"],
                            "Eligible": evaluation["eligible"],
                            "Score": f"{evaluation['display_score']}" if evaluation["display_score"] is not None else "—",
                            "Rejections": "; ".join(evaluation["rejection_reasons"]),
                        }
                        for evaluation in run["evaluations"]
                    ],
                    width="stretch",
                    hide_index=True,
                )
