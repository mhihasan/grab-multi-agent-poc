import pytest

from orchestrator.app.contracts import ToolCall
from orchestrator.app.llm_stub import StubLLMClient, StubLLMMiss

FINGERPRINT_KEY = ("agent=data_agent", "what tables exist")
EXPECTED_TEXT = "tables: a,b"

UNREGISTERED_KEY = ("agent=unknown", "unregistered prompt")

TOOL_FINGERPRINT_KEY = ("agent=data_agent", "find schema")
TOOL_NAME = "fake_schema_lookup"
TOOL_ARGS = {"table": "bookings_fact"}


def test_returns_registered_canned_response_when_fingerprint_matches():
    """
    Given a StubLLMClient with a canned response registered under a fingerprint
    When that fingerprint is used in a call
    Then the canned response is returned deterministically — enables repeatable
    unit tests without network calls
    """
    # Arrange
    client = StubLLMClient()
    client.register(FINGERPRINT_KEY, text=EXPECTED_TEXT)

    # Act
    response = client.call(*FINGERPRINT_KEY)

    # Assert
    assert response.text == EXPECTED_TEXT
    assert response.is_final is True


def test_raises_stub_llm_miss_when_prompt_is_not_registered():
    """
    Given a StubLLMClient with no matching registration
    When call() is invoked with an unknown fingerprint
    Then StubLLMMiss is raised with the fingerprint — test authors can copy the
    printed fingerprint to register the correct canned response
    """
    # Arrange
    client = StubLLMClient()

    # Act / Assert
    with pytest.raises(StubLLMMiss, match="unregistered prompt"):
        client.call(*UNREGISTERED_KEY)


def test_returns_tool_call_response_when_registered_response_has_tool_calls():
    """
    Given a registration with tool_calls
    When the matching fingerprint is called
    Then the response has is_final=False and the tool_calls list is populated —
    agent loop tests need to script multi-turn interactions via the stub
    """
    # Arrange
    client = StubLLMClient()
    client.register(
        TOOL_FINGERPRINT_KEY,
        tool_calls=[ToolCall(tool=TOOL_NAME, arguments=TOOL_ARGS)],
    )

    # Act
    response = client.call(*TOOL_FINGERPRINT_KEY)

    # Assert
    assert response.is_final is False
    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].tool == TOOL_NAME
