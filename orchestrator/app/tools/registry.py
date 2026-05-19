from __future__ import annotations

import asyncio
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel

from orchestrator.app.contracts import ToolResult


@runtime_checkable
class Tool(Protocol):
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    risk: str

    async def execute(self, args: BaseModel, ctx: Any) -> dict[str, Any]: ...


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Any) -> None:
        required = ("name", "description", "input_schema", "output_schema", "risk", "execute")
        missing = [f for f in required if not hasattr(tool, f)]
        if missing:
            raise ValueError(f"Tool is missing required fields: {missing}")
        if not callable(getattr(tool, "execute", None)):
            raise ValueError("Tool.execute must be callable")
        name: str = tool.name
        if name in self._tools:
            raise ValueError(f"Tool '{name}' already registered")
        self._tools[name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)


def invoke_tool(name: str, args: dict[str, Any], registry: ToolRegistry, ctx: Any = None) -> ToolResult:
    tool = registry.get(name)
    if tool is None:
        return ToolResult(ok=False, value=None, error=f"tool '{name}' not found", redacted=False)

    try:
        validated_input = tool.input_schema.model_validate(args)
    except Exception as exc:
        return ToolResult(ok=False, value=None, error=str(exc), redacted=False)

    try:
        raw_output = asyncio.run(tool.execute(validated_input, ctx))
    except Exception as exc:
        return ToolResult(ok=False, value=None, error=str(exc), redacted=False)

    try:
        tool.output_schema.model_validate(raw_output)
    except Exception as exc:
        return ToolResult(ok=False, value=None, error=str(exc), redacted=False)

    return ToolResult(ok=True, value=raw_output, error=None, redacted=False)
