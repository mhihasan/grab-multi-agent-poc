from orchestrator.app.tools.cite_agent import cite_agent
from orchestrator.app.tools.stubs.fake_gitlab_grep import fake_gitlab_grep
from orchestrator.app.tools.stubs.fake_incidents import fake_incidents
from orchestrator.app.tools.stubs.fake_lineage import fake_lineage
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query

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
        assert tool.risk in ALLOWED_RISK_LEVELS, f"{tool.name}.risk={tool.risk!r} is not in {ALLOWED_RISK_LEVELS}"
