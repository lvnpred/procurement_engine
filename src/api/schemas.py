"""Pydantic request/response schemas for the API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PurchaseRequestIn(BaseModel):
    item: str
    quantity: int
    max_budget: float


class SupplierIn(BaseModel):
    id: str
    price: float
    delivery_days: int
    rating: float
    preferred: bool


class DecideRequest(BaseModel):
    purchase_request: PurchaseRequestIn
    suppliers: list[SupplierIn] | None = None


class RejectedSupplierOut(BaseModel):
    id: str
    reasons: list[str]


class SupplierOutcome(BaseModel):
    id: str
    status: str
    score: float | None
    component_scores: dict[str, float] | None
    reasons: list[str]
    explanation: str
    price: float
    delivery_days: int
    rating: float
    preferred: bool


class DecideResponse(BaseModel):
    run_id: str
    selected_supplier: str | None
    score: float | None
    eligible_ids: list[str]
    rejected_suppliers: list[RejectedSupplierOut]
    review_summary: str
    suppliers: list[SupplierOutcome]


class RuleOut(BaseModel):
    name: str
    enabled: bool
    threshold: float | None
    description: str | None


class RuleUpdate(BaseModel):
    threshold: float
    enabled: bool = True


class CriterionOut(BaseModel):
    name: str
    weight: float
    enabled: bool
    description: str | None


class CriterionUpdateIn(BaseModel):
    name: str
    weight: float
    enabled: bool = True


class CriteriaBatchUpdate(BaseModel):
    criteria: list[CriterionUpdateIn]


class SupplierCatalogIn(BaseModel):
    id: str
    name: str | None = None
    category: str | None = None
    price: float
    delivery_days: int
    rating: float
    preferred: bool
    active: bool = True


class TraceEvent(BaseModel):
    step: int
    node: str
    status: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatStep(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: Any = None
    trace: list[dict[str, Any]] | None = None


class ChatRequest(BaseModel):
    messages: list[ChatMessage]


class ChatResponse(BaseModel):
    reply: str
    steps: list[ChatStep] = Field(default_factory=list)
    decision: dict[str, Any] | None = None
