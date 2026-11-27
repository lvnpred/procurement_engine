"""Pluggable review node: deterministic template or DeepSeek LLM.

The review node runs *after* selection and only writes a detailed explanation.
It never changes the decision, so determinism of the engine is preserved
regardless of which reviewer is active. The reviewer receives grounded,
structured facts (per-supplier "why" lines) and must not invent numbers.
"""

from __future__ import annotations

import os
from typing import Any, Protocol

import httpx

from decision_engine.models import PurchaseRequest

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"


class Reviewer(Protocol):
    def review(self, request: PurchaseRequest, context: dict[str, Any]) -> str:
        """Return a detailed explanation of the decision.

        ``context`` carries ``selected_supplier``, ``score``, and an ordered
        list of per-supplier explanation lines (``suppliers``).
        """


class TemplateReviewer:
    """Deterministic fallback: renders the structured facts as plain text."""

    def review(self, request: PurchaseRequest, context: dict[str, Any]) -> str:
        lines = [
            f"Decision summary for {request.quantity}x {request.item} "
            f"(budget {request.max_budget:.2f}):"
        ]
        for line in context.get("suppliers", []):
            lines.append(f"- {line}")
        if not context.get("suppliers"):
            lines.append("- No suppliers were evaluated.")
        return "\n".join(lines)


class DeepSeekReviewer:
    """Calls the DeepSeek OpenAI-compatible chat completions endpoint.

    Fails soft: on any error it falls back to the deterministic template so a
    missing key or network outage never breaks a decision.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = DEEPSEEK_BASE_URL,
        model: str = DEEPSEEK_MODEL,
        timeout: float = 30.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def review(self, request: PurchaseRequest, context: dict[str, Any]) -> str:
        supplier_lines = "\n".join(f"- {line}" for line in context.get("suppliers", []))
        prompt = (
            "You are a procurement analyst explaining a supplier decision to a "
            "non-technical buyer.\n"
            "Use ONLY the facts provided below; do not invent, omit, or change any number.\n"
            "For each supplier, state clearly whether it was SELECTED, ELIGIBLE, or "
            "REJECTED and why.\n"
            "For rejections, quote the exact failing value and the threshold.\n"
            "Write 5-8 concise sentences.\n\n"
            f"Request: {request.quantity}x {request.item}, budget {request.max_budget:.2f}\n"
            f"Suppliers:\n{supplier_lines}\n"
        )
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": "You are a precise procurement analyst."},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0,
                    "stream": False,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"].strip()
            return content or TemplateReviewer().review(request, context)
        except Exception as exc:  # noqa: BLE001 - fail soft, never break a decision
            return TemplateReviewer().review(request, context) + f"\n[LLM review unavailable: {exc}]"


def build_reviewer() -> Reviewer:
    """Return a DeepSeek reviewer when a key is present, else the template."""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        return TemplateReviewer()
    base_url = os.getenv("DEEPSEEK_BASE_URL", DEEPSEEK_BASE_URL)
    model = os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL)
    return DeepSeekReviewer(api_key=api_key, base_url=base_url, model=model)
