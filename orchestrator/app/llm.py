from __future__ import annotations

from dataclasses import dataclass, field

from orchestrator.app.contracts import ToolCall


@dataclass
class LLMResponse:
    text: str
    is_final: bool
    tool_calls: list[ToolCall] = field(default_factory=list)
