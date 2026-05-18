# TASK-03 — Tool protocol + stub tools

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-04, TASK-05, TASK-06
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

The `Tool` protocol plus six deterministic stub tools the AgentLoop (TASK-07) will dispatch. Tools have typed inputs (Pydantic), declared risk levels, and return validated `ToolResult`s.

---

## TDD cycles

### Cycle 1
```
tests/tools/test_protocol.py::test_raises_when_tool_missing_required_protocol_fields
```
```python
import pytest
from orchestrator.app.tools import ToolRegistry

def test_raises_when_tool_missing_required_protocol_fields():
    """
    Given an object that does not implement all required Tool protocol fields
    When it is registered
    Then TypeError or ValueError is raised — partial implementations
    would silently produce runtime errors inside the agent loop
    """
    # Arrange
    class IncompleteToolImpl:
        name = "bad"
        # missing: description, input_schema, output_schema, risk, execute

    # Act / Assert
    registry = ToolRegistry()
    with pytest.raises((TypeError, ValueError)):
        registry.register(IncompleteToolImpl())
```

---

### Cycle 2
```
tests/tools/test_protocol.py::test_raises_when_duplicate_tool_name_is_registered
```
```python
import pytest
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query

def test_raises_when_duplicate_tool_name_is_registered():
    """
    Given a ToolRegistry with fake_trino_query already registered
    When fake_trino_query is registered a second time
    Then ValueError is raised — duplicate names would silently shadow one
    tool with another, making allowlists unreliable
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    # Act / Assert
    with pytest.raises(ValueError, match="already registered"):
        registry.register(fake_trino_query)
```

---

### Cycle 3
```
tests/tools/test_protocol.py::test_returns_error_tool_result_when_input_fails_schema_validation
```
```python
from orchestrator.app.tools import invoke_tool, ToolRegistry
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query

INVALID_ARGS = {"sql": 123}  # must be a string

def test_returns_error_tool_result_when_input_fails_schema_validation():
    """
    Given a tool invocation with args that violate the input schema
    When invoke_tool is called
    Then ToolResult(ok=False, error=...) is returned and no exception escapes —
    the agent loop must receive an error observation and self-correct, not crash
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    # Act
    result = invoke_tool("fake_trino_query", INVALID_ARGS, registry)

    # Assert
    assert result.ok is False
    assert result.error is not None
```

---

### Cycle 4
```
tests/tools/test_protocol.py::test_returns_error_tool_result_when_execute_output_fails_schema_validation
```
```python
from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.contracts import ToolResult
from pydantic import BaseModel
from typing import Any

def test_returns_error_tool_result_when_execute_output_fails_schema_validation():
    """
    Given a tool whose execute() returns data violating its output schema
    When invoke_tool is called
    Then ToolResult(ok=False, error=...) is returned — the loop cannot
    trust unvalidated tool output; errors here surface prompt or tool bugs early
    """
    from orchestrator.app.tools import Tool

    class InputSchema(BaseModel):
        query: str

    class OutputSchema(BaseModel):
        count: int  # expects int, tool will return a string

    class BrokenTool:
        name = "broken"
        description = "breaks"
        input_schema = InputSchema
        output_schema = OutputSchema
        risk = "safe"

        async def execute(self, args: InputSchema, ctx: Any) -> dict:
            return {"count": "not_an_int"}  # deliberately wrong type

    registry = ToolRegistry()
    registry.register(BrokenTool())

    # Act
    result = invoke_tool("broken", {"query": "x"}, registry)

    # Assert
    assert result.ok is False
    assert result.error is not None
```

---

### Cycle 5
```
tests/tools/test_fake_trino.py::test_returns_same_rows_when_same_sql_is_executed_twice
```
```python
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query
from orchestrator.app.tools import invoke_tool, ToolRegistry

SQL = "SELECT count(*) FROM bookings_fact"

def test_returns_same_rows_when_same_sql_is_executed_twice():
    """
    Given the same SQL executed twice
    When invoke_tool is called for each
    Then both ToolResults contain identical rows — determinism is required
    for reproducible agent traces
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    # Act
    result_a = invoke_tool("fake_trino_query", {"sql": SQL}, registry)
    result_b = invoke_tool("fake_trino_query", {"sql": SQL}, registry)

    # Assert
    assert result_a.ok is True
    assert result_a.value == result_b.value
```

---

### Cycle 6
```
tests/tools/test_fake_trino.py::test_returns_empty_rows_when_table_is_unknown
```
```python
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query
from orchestrator.app.tools import invoke_tool, ToolRegistry

UNKNOWN_TABLE_SQL = "SELECT * FROM does_not_exist"

def test_returns_empty_rows_when_table_is_unknown():
    """
    Given a SQL query targeting an unrecognised table
    When invoke_tool is called
    Then ok=True with empty rows — stub tools should not raise on unknown
    input; the agent can read the empty result and infer the table is missing
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    # Act
    result = invoke_tool("fake_trino_query", {"sql": UNKNOWN_TABLE_SQL}, registry)

    # Assert
    assert result.ok is True
    assert result.value["rows"] == []
```

---

### Cycle 7
```
tests/tools/test_fake_trino.py::test_has_safe_risk_level
```
```python
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query

EXPECTED_RISK = "safe"

def test_has_safe_risk_level():
    """
    Given the fake_trino_query tool
    When its risk attribute is read
    Then it is "safe" — query tools do not modify state; elevating them to
    elevated/dangerous would trigger unnecessary approval gates
    """
    assert fake_trino_query.risk == EXPECTED_RISK
```

---

### Cycle 8
```
tests/tools/test_fake_schema_lookup.py::test_returns_seeded_columns_when_known_table_is_looked_up
```
```python
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.tools import invoke_tool, ToolRegistry

KNOWN_TABLE = "bookings_fact"

def test_returns_seeded_columns_when_known_table_is_looked_up():
    """
    Given the known table "bookings_fact" from seeds/schemas.json
    When invoke_tool is called with that table name
    Then the result contains a non-empty columns list — agents need schema
    info to form valid SQL
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_schema_lookup)

    # Act
    result = invoke_tool("fake_schema_lookup", {"table": KNOWN_TABLE}, registry)

    # Assert
    assert result.ok is True
    assert len(result.value["columns"]) > 0
```

---

### Cycle 9
```
tests/tools/test_fake_schema_lookup.py::test_returns_error_result_when_table_is_unknown
```
```python
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.tools import invoke_tool, ToolRegistry

UNKNOWN_TABLE = "does_not_exist"
EXPECTED_ERROR = "table not found"

def test_returns_error_result_when_table_is_unknown():
    """
    Given an unrecognised table name
    When invoke_tool is called
    Then ok=False with an error message — agents must handle missing tables
    gracefully rather than receiving empty-but-ok results that hide the problem
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_schema_lookup)

    # Act
    result = invoke_tool("fake_schema_lookup", {"table": UNKNOWN_TABLE}, registry)

    # Assert
    assert result.ok is False
    assert EXPECTED_ERROR in result.error
```

---

### Cycle 10
```
tests/tools/test_fake_lineage.py::test_returns_immediate_parents_when_depth_is_one
```
```python
from orchestrator.app.tools.stubs.fake_lineage import fake_lineage
from orchestrator.app.tools import invoke_tool, ToolRegistry

SEEDED_TABLE = "bookings_fact"
DEPTH_ONE = 1

def test_returns_immediate_parents_when_depth_is_one():
    """
    Given a seeded lineage graph with upstream nodes for bookings_fact
    When invoke_tool is called with depth=1
    Then at least one upstream table is returned — data agents use lineage
    to trace why a fact table is empty back to upstream sources
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_lineage)

    # Act
    result = invoke_tool("fake_lineage", {"table": SEEDED_TABLE, "depth": DEPTH_ONE}, registry)

    # Assert
    assert result.ok is True
    assert len(result.value["upstream"]) > 0
```

---

### Cycle 11
```
tests/tools/test_fake_lineage.py::test_caps_traversal_depth_at_five_when_larger_depth_is_requested
```
```python
from orchestrator.app.tools.stubs.fake_lineage import fake_lineage
from orchestrator.app.tools import invoke_tool, ToolRegistry

SEEDED_TABLE = "bookings_fact"
EXCESSIVE_DEPTH = 10
MAX_DEPTH = 5

def test_caps_traversal_depth_at_five_when_larger_depth_is_requested():
    """
    Given a depth request larger than the allowed maximum
    When invoke_tool is called
    Then ok=True and the result's effective_depth is capped at 5 — unbounded
    lineage traversal on large graphs would timeout; the cap is a safety rail
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_lineage)

    # Act
    result = invoke_tool("fake_lineage", {"table": SEEDED_TABLE, "depth": EXCESSIVE_DEPTH}, registry)

    # Assert
    assert result.ok is True
    assert result.value.get("effective_depth", MAX_DEPTH) <= MAX_DEPTH
```

---

### Cycle 12
```
tests/tools/test_fake_incidents.py::test_returns_matching_incident_when_keyword_matches_within_window
```
```python
from orchestrator.app.tools.stubs.fake_incidents import fake_incidents
from orchestrator.app.tools import invoke_tool, ToolRegistry

KEYWORD = "bookings"
WINDOW_HOURS = 48

def test_returns_matching_incident_when_keyword_matches_within_window():
    """
    Given the seeded incident list with at least one bookings-related entry
    When invoke_tool is called with keyword "bookings" and a 48h window
    Then at least one incident with id matching INC-* format is returned —
    oncall agents use this to surface recent incidents as context
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_incidents)

    # Act
    result = invoke_tool(
        "fake_incidents",
        {"keywords": [KEYWORD], "window_hours": WINDOW_HOURS},
        registry,
    )

    # Assert
    assert result.ok is True
    assert len(result.value["incidents"]) > 0
    assert result.value["incidents"][0]["id"].startswith("INC-")
```

---

### Cycle 13
```
tests/tools/test_fake_incidents.py::test_returns_empty_list_when_no_incidents_match_keyword
```
```python
from orchestrator.app.tools.stubs.fake_incidents import fake_incidents
from orchestrator.app.tools import invoke_tool, ToolRegistry

NO_MATCH_KEYWORD = "xyzzy_no_match"
WINDOW_HOURS = 48

def test_returns_empty_list_when_no_incidents_match_keyword():
    """
    Given a keyword that matches no seeded incidents
    When invoke_tool is called
    Then ok=True with an empty incidents list — empty is a valid answer; the
    agent should not misinterpret a tool error as "no incidents"
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_incidents)

    # Act
    result = invoke_tool(
        "fake_incidents",
        {"keywords": [NO_MATCH_KEYWORD], "window_hours": WINDOW_HOURS},
        registry,
    )

    # Assert
    assert result.ok is True
    assert result.value["incidents"] == []
```

---

### Cycle 14
```
tests/tools/test_fake_gitlab_grep.py::test_returns_path_and_snippet_when_pattern_matches_seeded_code
```
```python
from orchestrator.app.tools.stubs.fake_gitlab_grep import fake_gitlab_grep
from orchestrator.app.tools import invoke_tool, ToolRegistry

SEEDED_PATTERN = "discount_pct"

def test_returns_path_and_snippet_when_pattern_matches_seeded_code():
    """
    Given a pattern matching seeded source code
    When invoke_tool is called
    Then at least one match with a path and snippet is returned —
    code-search agents use this to find the pipeline code that populates tables
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(fake_gitlab_grep)

    # Act
    result = invoke_tool("fake_gitlab_grep", {"pattern": SEEDED_PATTERN}, registry)

    # Assert
    assert result.ok is True
    assert len(result.value["matches"]) > 0
    match = result.value["matches"][0]
    assert "path" in match
    assert "snippet" in match
```

---

### Cycle 15
```
tests/tools/test_cite_agent.py::test_returns_ok_when_claim_is_present_in_agent_output
```
```python
from orchestrator.app.tools.cite_agent import cite_agent
from orchestrator.app.tools import invoke_tool, ToolRegistry
from orchestrator.app.tools.context import ToolContext

AGENT_NAME = "data_agent"
AGENT_OUTPUT = "rows=0 for bookings_fact"
MATCHING_CLAIM = "rows=0"

def test_returns_ok_when_claim_is_present_in_agent_output():
    """
    Given a run where data_agent produced output containing "rows=0"
    When cite_agent is invoked with that claim
    Then ok=True — citation validation confirms the summarizer's claim is grounded
    in actual agent output
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(cite_agent)
    ctx = ToolContext(agent_outputs={AGENT_NAME: AGENT_OUTPUT})

    # Act
    result = invoke_tool(
        "cite_agent",
        {"agent": AGENT_NAME, "claim": MATCHING_CLAIM},
        registry,
        ctx=ctx,
    )

    # Assert
    assert result.ok is True
```

---

### Cycle 16
```
tests/tools/test_cite_agent.py::test_returns_error_when_claim_is_absent_from_all_agent_outputs
```
```python
from orchestrator.app.tools.cite_agent import cite_agent
from orchestrator.app.tools import invoke_tool, ToolRegistry
from orchestrator.app.tools.context import ToolContext

AGENT_NAME = "data_agent"
AGENT_OUTPUT = "rows=0 for bookings_fact"
UNCITED_CLAIM = "tables were deleted"

EXPECTED_ERROR = "uncited"

def test_returns_error_when_claim_is_absent_from_all_agent_outputs():
    """
    Given agent output that does not contain the claim
    When cite_agent is invoked
    Then ok=False with error "uncited" — the summarizer must not fabricate
    claims; this check is the first line of output guardrail defence
    """
    # Arrange
    registry = ToolRegistry()
    registry.register(cite_agent)
    ctx = ToolContext(agent_outputs={AGENT_NAME: AGENT_OUTPUT})

    # Act
    result = invoke_tool(
        "cite_agent",
        {"agent": AGENT_NAME, "claim": UNCITED_CLAIM},
        registry,
        ctx=ctx,
    )

    # Assert
    assert result.ok is False
    assert EXPECTED_ERROR in result.error
```

---

### Cycle 17
```
tests/tools/test_risk.py::test_confirms_all_stub_tools_have_safe_or_elevated_risk
```
```python
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.tools.stubs.fake_lineage import fake_lineage
from orchestrator.app.tools.stubs.fake_incidents import fake_incidents
from orchestrator.app.tools.stubs.fake_gitlab_grep import fake_gitlab_grep
from orchestrator.app.tools.cite_agent import cite_agent

ALLOWED_RISK_LEVELS = {"safe", "elevated"}
ALL_STUB_TOOLS = [
    fake_trino_query,
    fake_schema_lookup,
    fake_lineage,
    fake_incidents,
    fake_gitlab_grep,
    cite_agent,
]

def test_confirms_all_stub_tools_have_safe_or_elevated_risk():
    """
    Given the six stub tools
    When their risk levels are inspected
    Then none is "dangerous" — write-capable dangerous tools are added later
    with explicit approval gate tests; prototype stubs must not trigger gates
    """
    for tool in ALL_STUB_TOOLS:
        assert tool.risk in ALLOWED_RISK_LEVELS, (
            f"{tool.name}.risk={tool.risk!r} is not in {ALLOWED_RISK_LEVELS}"
        )
```

---

## Files to create

```
orchestrator/app/tools/__init__.py          (Tool protocol, ToolRegistry, invoke_tool)
orchestrator/app/tools/context.py           (ToolContext)
orchestrator/app/tools/stubs/__init__.py
orchestrator/app/tools/stubs/fake_trino.py
orchestrator/app/tools/stubs/fake_schema_lookup.py
orchestrator/app/tools/stubs/fake_lineage.py
orchestrator/app/tools/stubs/fake_incidents.py
orchestrator/app/tools/stubs/fake_gitlab_grep.py
orchestrator/app/tools/cite_agent.py
orchestrator/app/tools/seeds/schemas.json
orchestrator/app/tools/seeds/lineage.json
orchestrator/app/tools/seeds/incidents.json
orchestrator/app/tools/seeds/gitlab_snippets.json
tests/tools/__init__.py
tests/tools/test_protocol.py
tests/tools/test_fake_trino.py
tests/tools/test_fake_schema_lookup.py
tests/tools/test_fake_lineage.py
tests/tools/test_fake_incidents.py
tests/tools/test_fake_gitlab_grep.py
tests/tools/test_cite_agent.py
tests/tools/test_risk.py
```

---

## Verification
```bash
make test-unit   # 17 cycles in tests/tools/ pass
```

## Done when
- [ ] All 17 TDD cycles pass.
- [ ] Seeds are JSON, not hardcoded in `.py` files.
- [ ] Every tool has typed `input_schema` and `output_schema`.
