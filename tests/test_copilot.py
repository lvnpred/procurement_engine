"""Tests for the agentic copilot loop (with a fake LLM client)."""

from __future__ import annotations

import os

from agent.copilot import chat
from agent.graph import build_graph
from agent.reviewers import TemplateReviewer
from db.seed import seed_if_empty


class FakeClient:
    """Returns queued OpenAI-style assistant messages, recording conversations."""

    def __init__(self, responses: list[dict]):
        self.responses = list(responses)
        self.seen: list[list[dict]] = []

    def complete(self, messages, tools):
        self.seen.append(messages)
        return self.responses.pop(0)


def _setup(tmp_path):
    db_path = str(tmp_path / "procurement.db")
    seed_if_empty(db_path)
    graph = build_graph(db_path, reviewer=TemplateReviewer())
    return db_path, graph


def test_chat_runs_decision_tool(tmp_path):
    db_path, graph = _setup(tmp_path)
    client = FakeClient(
        [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "run_decision",
                            "arguments": '{"item": "Laptop", "quantity": 10, "max_budget": 50000}',
                        },
                    }
                ],
            },
            {"role": "assistant", "content": "S3 wins with 45.54."},
        ]
    )

    result = chat([{"role": "user", "content": "best laptop under 50k"}], db_path, graph, client=client)

    assert result["reply"] == "S3 wins with 45.54."
    assert result["decision"]["selected_supplier"] == "S3"
    assert result["decision"]["score"] == 45.54
    tool_steps = [step for step in result["steps"] if step["tool"] == "run_decision"]
    assert tool_steps and len(tool_steps[0]["trace"]) == 7


def test_chat_direct_answer(tmp_path):
    db_path, graph = _setup(tmp_path)
    client = FakeClient([{"role": "assistant", "content": "Hello! How can I help?"}])
    result = chat([{"role": "user", "content": "hi"}], db_path, graph, client=client)
    assert result["reply"] == "Hello! How can I help?"
    assert result["decision"] is None


def test_chat_records_reasoning_step(tmp_path):
    db_path, graph = _setup(tmp_path)
    client = FakeClient(
        [
            {
                "role": "assistant",
                "content": "Let me check the catalog.",
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "list_suppliers", "arguments": "{}"}}
                ],
            },
            {"role": "assistant", "content": "There are 5 suppliers."},
        ]
    )
    result = chat([{"role": "user", "content": "list suppliers"}], db_path, graph, client=client)
    assert any(step["tool"] == "thought" for step in result["steps"])
    assert any(step["tool"] == "list_suppliers" for step in result["steps"])


def test_chat_without_key_returns_message(tmp_path):
    db_path, graph = _setup(tmp_path)
    original = os.environ.pop("DEEPSEEK_API_KEY", None)
    try:
        result = chat([{"role": "user", "content": "hi"}], db_path, graph)
    finally:
        if original is not None:
            os.environ["DEEPSEEK_API_KEY"] = original
    assert "DEEPSEEK_API_KEY" in result["reply"]


def test_chat_execute_tool_unknown(tmp_path):
    from agent.copilot import execute_tool

    db_path, graph = _setup(tmp_path)
    outcome = execute_tool("nonexistent", {}, db_path, graph)
    assert "error" in outcome["summary"]
