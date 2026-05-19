from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.cite_agent import cite_agent
from orchestrator.app.tools.context import ToolContext

AGENT_NAME = "data_agent"
AGENT_OUTPUT = "rows=0 for bookings_fact"
MATCHING_CLAIM = "rows=0"
UNCITED_CLAIM = "tables were deleted"
EXPECTED_ERROR = "uncited"


def test_returns_ok_when_claim_is_present_in_agent_output():
    """
    Given a run where data_agent produced output containing "rows=0"
    When cite_agent is invoked with that claim
    Then ok=True — citation validation confirms the summarizer's claim is grounded
    in actual agent output
    """
    registry = ToolRegistry()
    registry.register(cite_agent)
    ctx = ToolContext(agent_outputs={AGENT_NAME: AGENT_OUTPUT})

    result = invoke_tool(
        "cite_agent",
        {"agent": AGENT_NAME, "claim": MATCHING_CLAIM},
        registry,
        ctx=ctx,
    )

    assert result.ok is True


def test_returns_error_when_claim_is_absent_from_all_agent_outputs():
    """
    Given agent output that does not contain the claim
    When cite_agent is invoked
    Then ok=False with error "uncited" — the summarizer must not fabricate
    claims; this check is the first line of output guardrail defence
    """
    registry = ToolRegistry()
    registry.register(cite_agent)
    ctx = ToolContext(agent_outputs={AGENT_NAME: AGENT_OUTPUT})

    result = invoke_tool(
        "cite_agent",
        {"agent": AGENT_NAME, "claim": UNCITED_CLAIM},
        registry,
        ctx=ctx,
    )

    assert result.ok is False
    assert EXPECTED_ERROR in result.error
