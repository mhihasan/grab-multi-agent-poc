from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, field_validator, model_validator

from orchestrator.app.pricing import cost_usd as _cost_usd

AgentName = Literal[
    "enhancement_agent",
    "data_agent",
    "code_search_agent",
    "oncall_agent",
    "summarizer",
]

Track = Literal["enhancement", "investigation"]


class TokenUsage(BaseModel):
    prompt: int
    completion: int

    @property
    def total(self) -> int:
        return self.prompt + self.completion

    def __add__(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(prompt=self.prompt + other.prompt, completion=self.completion + other.completion)

    def cost_usd(self, model: str) -> Decimal:
        return _cost_usd(model, self.prompt, self.completion)


class ChatRequest(BaseModel):
    question: str
    tenant_id: str = "default"
    session_id: str | None = None
    idempotency_key: str | None = None


class ChatResponse(BaseModel):
    run_id: uuid.UUID
    session_id: str | None
    trace_id: str
    track: Track
    agents_used: list[AgentName]
    final_answer: str
    citations: list[str]
    verifier_score: float
    truncated: bool
    usage: TokenUsage
    cost_usd: Decimal
    is_reviewed: bool


class ToolCall(BaseModel):
    tool: str
    arguments: dict[str, Any]

    @field_validator("arguments", mode="before")
    @classmethod
    def arguments_must_be_dict(cls, v: Any) -> Any:
        if not isinstance(v, dict):
            raise ValueError("arguments must be a dict")
        return v


class ToolResult(BaseModel):
    ok: bool
    value: Any
    error: str | None
    redacted: bool

    @model_validator(mode="after")
    def check_consistency(self) -> ToolResult:
        if self.ok and self.value is None:
            raise ValueError("ok=True requires a non-None value")
        if self.ok and self.error is not None:
            raise ValueError("ok=True must not have an error")
        return self


class AgentStep(BaseModel):
    step_no: int
    thought: str | None
    tool_call: ToolCall | None
    observation: str | None
    tokens: TokenUsage
    latency_ms: int
    started_at: datetime

    @field_validator("step_no")
    @classmethod
    def step_no_must_be_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("step_no must be >= 1")
        return v


class ClassifyResponse(BaseModel):
    track: Track
    agents: list[AgentName]

    @model_validator(mode="after")
    def check_investigation_ends_with_summarizer(self) -> ClassifyResponse:
        if self.track == "investigation":
            if not self.agents or self.agents[-1] != "summarizer":
                raise ValueError("investigation track must end with summarizer")
        return self
