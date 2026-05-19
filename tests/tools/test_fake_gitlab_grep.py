from orchestrator.app.tools import ToolRegistry, invoke_tool
from orchestrator.app.tools.stubs.fake_gitlab_grep import fake_gitlab_grep

SEEDED_PATTERN = "discount_pct"


def test_returns_path_and_snippet_when_pattern_matches_seeded_code():
    """
    Given a pattern matching seeded source code
    When invoke_tool is called
    Then at least one match with a path and snippet is returned —
    code-search agents use this to find the pipeline code that populates tables
    """
    registry = ToolRegistry()
    registry.register(fake_gitlab_grep)

    result = invoke_tool("fake_gitlab_grep", {"pattern": SEEDED_PATTERN}, registry)

    assert result.ok is True
    assert len(result.value["matches"]) > 0
    match = result.value["matches"][0]
    assert "path" in match
    assert "snippet" in match
