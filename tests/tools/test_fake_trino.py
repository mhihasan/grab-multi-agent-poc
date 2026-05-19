from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query

SQL = "SELECT count(*) FROM bookings_fact"
UNKNOWN_TABLE_SQL = "SELECT * FROM does_not_exist"
EXPECTED_RISK = "safe"


def test_returns_same_rows_when_same_sql_is_executed_twice():
    """
    Given the same SQL executed twice
    When invoke_tool is called for each
    Then both ToolResults contain identical rows — determinism is required
    for reproducible agent traces
    """
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    result_a = invoke_tool("fake_trino_query", {"sql": SQL}, registry)
    result_b = invoke_tool("fake_trino_query", {"sql": SQL}, registry)

    assert result_a.ok is True
    assert result_a.value == result_b.value


def test_returns_empty_rows_when_table_is_unknown():
    """
    Given a SQL query targeting an unrecognised table
    When invoke_tool is called
    Then ok=True with empty rows — stub tools should not raise on unknown
    input; the agent can read the empty result and infer the table is missing
    """
    registry = ToolRegistry()
    registry.register(fake_trino_query)

    result = invoke_tool("fake_trino_query", {"sql": UNKNOWN_TABLE_SQL}, registry)

    assert result.ok is True
    assert result.value["rows"] == []


def test_has_safe_risk_level():
    """
    Given the fake_trino_query tool
    When its risk attribute is read
    Then it is "safe" — query tools do not modify state; elevating them to
    elevated/dangerous would trigger unnecessary approval gates
    """
    assert fake_trino_query.risk == EXPECTED_RISK
