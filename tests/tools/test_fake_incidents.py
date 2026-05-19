from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.stubs.fake_incidents import fake_incidents

KEYWORD = "bookings"
WINDOW_HOURS = 48
NO_MATCH_KEYWORD = "xyzzy_no_match"


def test_returns_matching_incident_when_keyword_matches_within_window():
    """
    Given the seeded incident list with at least one bookings-related entry
    When invoke_tool is called with keyword "bookings" and a 48h window
    Then at least one incident with id matching INC-* format is returned —
    oncall agents use this to surface recent incidents as context
    """
    registry = ToolRegistry()
    registry.register(fake_incidents)

    result = invoke_tool(
        "fake_incidents",
        {"keywords": [KEYWORD], "window_hours": WINDOW_HOURS},
        registry,
    )

    assert result.ok is True
    assert len(result.value["incidents"]) > 0
    assert result.value["incidents"][0]["id"].startswith("INC-")


def test_returns_empty_list_when_no_incidents_match_keyword():
    """
    Given a keyword that matches no seeded incidents
    When invoke_tool is called
    Then ok=True with an empty incidents list — empty is a valid answer; the
    agent should not misinterpret a tool error as "no incidents"
    """
    registry = ToolRegistry()
    registry.register(fake_incidents)

    result = invoke_tool(
        "fake_incidents",
        {"keywords": [NO_MATCH_KEYWORD], "window_hours": WINDOW_HOURS},
        registry,
    )

    assert result.ok is True
    assert result.value["incidents"] == []
