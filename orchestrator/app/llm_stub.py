from __future__ import annotations

from orchestrator.app.contracts import ToolCall
from orchestrator.app.llm import LLMResponse

Fingerprint = tuple[str, ...]


class StubLLMMiss(Exception):
    pass


class StubLLMClient:
    def __init__(self) -> None:
        self._registry: dict[Fingerprint, LLMResponse] = {}

    def register(
        self,
        fingerprint: Fingerprint,
        *,
        text: str = "",
        tool_calls: list[ToolCall] | None = None,
    ) -> None:
        calls = tool_calls or []
        self._registry[fingerprint] = LLMResponse(
            text=text,
            is_final=len(calls) == 0,
            tool_calls=calls,
        )

    def call(self, *fingerprint_parts: str) -> LLMResponse:
        key: Fingerprint = fingerprint_parts
        if key not in self._registry:
            raise StubLLMMiss(f"No stub registered for fingerprint: {key}")
        return self._registry[key]
