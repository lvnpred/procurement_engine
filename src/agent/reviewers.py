"""Pluggable review node: deterministic template or DeepSeek LLM.

The review node runs *after* selection and only writes a human-readable
summary/negotiation note. It never changes the decision, so determinism of the
engine is preserved regardless of which reviewer is active.
"""

from __future__ import annotations

import os
from typing import Any, Protocol

import httpx

from decision_engine.models import PurchaseRequest

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"


class Reviewer(Protocol):
    def review(self, request: PurchaseRequest, decision: dict[str, Any]) -> str:
        """Return a human-readable summary of the decision."""


class TemplateReviewer:
    """Deterministic fallback: builds the summary from structured data only."""

    def review(self, request: PurchaseRequest, decision: dict[str, Any]) -> str:
        selected = decision.get("selected_supplier")
        lines: list[str] = []
        if selected:
            lines.append(
                f"Selected {selected} for {request.quantity}x {request.item} "
                f"(budget {request.max_budget:.2f}) with score {decision.get('score')}."
            )
        else:
            lines.append(f"No eligible supplier found for {request.item}.")

        eligible_ids = decision.get("eligible_ids") or []
        lines.append("Eligible suppliers: " + (", ".join(eligible_ids) if eligible_ids else "none"))

        for rejected in decision.get("rejected_suppliers") or []:
            lines.append(f"{rejected['id']} rejected: " + "; ".join(rejected["reasons"]))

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

    def review(self, request: PurchaseRequest, decision: dict[str, Any]) -> str:
        prompt = (
            "You are a procurement analyst. Write a concise, factual summary of this "
            "supplier selection decision (3-6 sentences). State the winner and score, "
            "list eligible suppliers, and explain each rejection using its reasons. "
            "If no supplier was selected, recommend a next step (e.g. raise budget or "
            "relax a threshold). Do not invent facts.\n\n"
            f"Request: {request.quantity}x {request.item}, budget {request.max_budget:.2f}\n"
            f"Decision: {decision}\n"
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
            return content or TemplateReviewer().review(request, decision)
        except Exception as exc:  # noqa: BLE001 - fail soft, never break a decision
            return TemplateReviewer().review(request, decision) + f"\n[LLM review unavailable: {exc}]"


def build_reviewer() -> Reviewer:
    """Return a DeepSeek reviewer when a key is present, else the template."""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        return TemplateReviewer()
    base_url = os.getenv("DEEPSEEK_BASE_URL", DEEPSEEK_BASE_URL)
    model = os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL)
    return DeepSeekReviewer(api_key=api_key, base_url=base_url, model=model)
