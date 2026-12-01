"""Agentic procurement copilot.

The LLM (DeepSeek) acts as a router over deterministic tools: it decides whether
to run a decision, inspect the catalog, read config, or fetch a past run. The
selection itself is always made by the deterministic engine; the LLM only picks
tools and explains the result. Every tool call is returned as a "step" so the
UI can show the thinking process.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

import httpx

from db.database import get_criteria, get_rules, get_run, list_runs, list_suppliers_full

from .service import execute_decision

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"

SYSTEM_PROMPT = (
    "You are a procurement copilot backed by a deterministic supplier decision engine.\n"
    "- When the user asks for a recommendation, comparison, or selection for a purchase "
    "request, call `run_decision` with item, quantity, and max_budget. Never invent "
    "supplier data.\n"
    "- Use `list_suppliers` for catalog questions, `get_config` for rules/weights, and "
    "`list_runs`/`get_run` for history.\n"
    "- Explain results using ONLY the data returned by tools. For rejections, quote the "
    "exact reasons. Be concise (3-6 sentences)."
)

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "run_decision",
            "description": (
                "Run the deterministic supplier decision for a purchase request. Returns the "
                "selected supplier, per-supplier scores, eligibility, rejection reasons, and "
                "the workflow trace."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "description": "What is being purchased."},
                    "quantity": {"type": "integer", "description": "Number of units."},
                    "max_budget": {"type": "number", "description": "Total budget for all units."},
                },
                "required": ["item", "quantity", "max_budget"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_suppliers",
            "description": "List the supplier catalog with prices, delivery days, and ratings.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_config",
            "description": "Return the mandatory rules and weighted scoring criteria.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_runs",
            "description": "List recent decision runs.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_run",
            "description": "Fetch one past run by id, including its trace.",
            "parameters": {
                "type": "object",
                "properties": {"run_id": {"type": "string"}},
                "required": ["run_id"],
            },
        },
    },
]


class LLMClient(Protocol):
    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Return an OpenAI-style assistant message dictionary."""


class DeepSeekClient:
    """Minimal OpenAI-compatible client supporting function calling."""

    def __init__(
        self,
        api_key: str,
        base_url: str = DEEPSEEK_BASE_URL,
        model: str = DEEPSEEK_MODEL,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "messages": messages,
                "tools": tools,
                "temperature": 0,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]


def execute_tool(name: str, args: dict[str, Any], db_path: str, graph: Any) -> dict[str, Any]:
    """Dispatch a tool call to the deterministic layer."""
    if name == "run_decision":
        result = execute_decision(
            db_path,
            graph,
            {
                "item": args.get("item", ""),
                "quantity": args.get("quantity", 1),
                "max_budget": args.get("max_budget", 0),
            },
        )
        decision = {
            key: result[key]
            for key in (
                "run_id",
                "selected_supplier",
                "score",
                "eligible_ids",
                "rejected_suppliers",
                "review_summary",
                "suppliers",
            )
        }
        return {
            "summary": {
                "run_id": decision["run_id"],
                "selected_supplier": decision["selected_supplier"],
                "score": decision["score"],
                "eligible_ids": decision["eligible_ids"],
                "rejected_suppliers": decision["rejected_suppliers"],
            },
            "decision": decision,
            "trace": result["trace"],
        }
    if name == "list_suppliers":
        return {"summary": list_suppliers_full(db_path)}
    if name == "get_config":
        return {"summary": {"rules": get_rules(db_path), "criteria": get_criteria(db_path)}}
    if name == "list_runs":
        return {"summary": list_runs(db_path)}
    if name == "get_run":
        return {"summary": get_run(db_path, str(args.get("run_id", "")))}
    return {"summary": {"error": f"Unknown tool: {name}"}}


def chat(
    messages: list[dict[str, Any]],
    db_path: str,
    graph: Any,
    client: LLMClient | None = None,
    max_steps: int = 6,
) -> dict[str, Any]:
    """Run the agentic loop: the LLM picks tools until it produces a final answer."""
    if client is None:
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            return {
                "reply": "The conversational copilot needs `DEEPSEEK_API_KEY` set on the server.",
                "steps": [],
                "decision": None,
            }
        client = DeepSeekClient(
            api_key,
            base_url=os.getenv("DEEPSEEK_BASE_URL", DEEPSEEK_BASE_URL),
            model=os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
        )

    conversation: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}] + messages
    steps: list[dict[str, Any]] = []
    decision: dict[str, Any] | None = None

    for _ in range(max_steps):
        try:
            message = client.complete(conversation, TOOLS)
        except Exception as exc:  # noqa: BLE001 - safe message, never leak internals
            return {
                "reply": f"⚠️ The agent could not reach the model ({type(exc).__name__}).",
                "steps": steps,
                "decision": decision,
            }

        conversation.append(message)
        content = message.get("content")
        tool_calls = message.get("tool_calls") or []

        if content and tool_calls:
            steps.append({"tool": "thought", "args": {}, "result": content, "trace": None})

        if not tool_calls:
            return {"reply": content or "", "steps": steps, "decision": decision}

        for call in tool_calls:
            function = call.get("function", {})
            name = function.get("name", "")
            try:
                args = json.loads(function.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            outcome = execute_tool(name, args, db_path, graph)
            steps.append(
                {
                    "tool": name,
                    "args": args,
                    "result": outcome["summary"],
                    "trace": outcome.get("trace"),
                }
            )
            if name == "run_decision":
                decision = outcome.get("decision")
            conversation.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": json.dumps(outcome["summary"], default=str),
                }
            )

    return {
        "reply": "I reached my step limit before finishing. Please rephrase or narrow the question.",
        "steps": steps,
        "decision": decision,
    }
