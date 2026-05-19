from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup

KNOWN_TABLE = "bookings_fact"
UNKNOWN_TABLE = "does_not_exist"
EXPECTED_ERROR = "table not found"


def test_returns_seeded_columns_when_known_table_is_looked_up():
    """
    Given the known table "bookings_fact" from seeds/schemas.json
    When invoke_tool is called with that table name
    Then the result contains a non-empty columns list — agents need schema
    info to form valid SQL
    """
    registry = ToolRegistry()
    registry.register(fake_schema_lookup)

    result = invoke_tool("fake_schema_lookup", {"table": KNOWN_TABLE}, registry)

    assert result.ok is True
    assert len(result.value["columns"]) > 0


def test_returns_error_result_when_table_is_unknown():
    """
    Given an unrecognised table name
    When invoke_tool is called
    Then ok=False with an error message — agents must handle missing tables
    gracefully rather than receiving empty-but-ok results that hide the problem
    """
    registry = ToolRegistry()
    registry.register(fake_schema_lookup)

    result = invoke_tool("fake_schema_lookup", {"table": UNKNOWN_TABLE}, registry)

    assert result.ok is False
    assert EXPECTED_ERROR in result.error
