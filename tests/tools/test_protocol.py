from typing import Any

import pytest
from pydantic import BaseModel

from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query


def test_raises_when_tool_missing_required_protocol_fields():
    """
    Given an object that does not implement all required Tool protocol fields
    When it is registered
    Then TypeError or ValueError is raised — partial implementations
    would silently produce runtime errors inside the agent loop
    """

    class IncompleteToolImpl:
        name = "bad"
        # missing: description, input_schema, output_schema, risk, execute

    registry = ToolRegistry()
    with pytest.raises((TypeError, ValueError)):
        registry.register(IncompleteToolImpl())


def test_raises_when_duplicate_tool_name_is_registered():
    """
    Given a ToolRegistry with fake_trino_query already registered
    When fake_trino_query is registered a second time
    Then ValueError is raised — duplicate names would silently shadow one
    tool with another, making allowlists unreliable
    """
    registry = ToolRegistry()
    registry.register(fake_trino_query)
    with pytest.raises(ValueError, match="already registered"):
        registry.register(fake_trino_query)


INVALID_ARGS = {"sql": 123}  # must be a string


def test_returns_error_tool_result_when_input_fails_schema_validation():
    """
    Given a tool invocation with args that violate the input schema
    When invoke_tool is called
    Then ToolResult(ok=False, error=...) is returned and no exception escapes —
    the agent loop must receive an error observation and self-correct, not crash
    """
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    result = invoke_tool("fake_trino_query", INVALID_ARGS, registry)

    assert result.ok is False
    assert result.error is not None


def test_returns_error_tool_result_when_execute_output_fails_schema_validation():
    """
    Given a tool whose execute() returns data violating its output schema
    When invoke_tool is called
    Then ToolResult(ok=False, error=...) is returned — the loop cannot
    trust unvalidated tool output; errors here surface prompt or tool bugs early
    """

    class InputSchema(BaseModel):
        query: str

    class OutputSchema(BaseModel):
        count: int

    class BrokenTool:
        name = "broken"
        description = "breaks"
        input_schema = InputSchema
        output_schema = OutputSchema
        risk = "safe"

        async def execute(self, args: InputSchema, ctx: Any) -> dict[str, Any]:
            return {"count": "not_an_int"}

    registry = ToolRegistry()
    registry.register(BrokenTool())

    result = invoke_tool("broken", {"query": "x"}, registry)

    assert result.ok is False
    assert result.error is not None
