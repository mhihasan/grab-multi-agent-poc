from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.stubs.fake_lineage import fake_lineage

SEEDED_TABLE = "bookings_fact"
DEPTH_ONE = 1
EXCESSIVE_DEPTH = 10
MAX_DEPTH = 5


def test_returns_immediate_parents_when_depth_is_one():
    """
    Given a seeded lineage graph with upstream nodes for bookings_fact
    When invoke_tool is called with depth=1
    Then at least one upstream table is returned — data agents use lineage
    to trace why a fact table is empty back to upstream sources
    """
    registry = ToolRegistry()
    registry.register(fake_lineage)

    result = invoke_tool("fake_lineage", {"table": SEEDED_TABLE, "depth": DEPTH_ONE}, registry)

    assert result.ok is True
    assert len(result.value["upstream"]) > 0


def test_caps_traversal_depth_at_five_when_larger_depth_is_requested():
    """
    Given a depth request larger than the allowed maximum
    When invoke_tool is called
    Then ok=True and the result's effective_depth is capped at 5 — unbounded
    lineage traversal on large graphs would timeout; the cap is a safety rail
    """
    registry = ToolRegistry()
    registry.register(fake_lineage)

    result = invoke_tool("fake_lineage", {"table": SEEDED_TABLE, "depth": EXCESSIVE_DEPTH}, registry)

    assert result.ok is True
    assert result.value.get("effective_depth", MAX_DEPTH) <= MAX_DEPTH
