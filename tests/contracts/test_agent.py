from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from orchestrator.app.contracts import AgentStep, TokenUsage, ToolCall, ToolResult

STEP_ONE = 1
STEP_ZERO = 0


def test_raises_validation_error_when_step_no_is_zero():
    """
    Given an AgentStep with step_no=0
    When the model is constructed
    Then ValidationError is raised — steps are 1-indexed; 0 signals an uninitialised
    value and must be caught at the boundary
    """
    # Act / Assert
    with pytest.raises(ValidationError, match="step_no"):
        AgentStep(
            step_no=STEP_ZERO,
            thought=None,
            tool_call=None,
            observation=None,
            tokens=TokenUsage(prompt=0, completion=0),
            latency_ms=0,
            started_at=datetime.now(UTC),
        )


def test_raises_validation_error_when_tool_call_arguments_is_not_dict():
    """
    Given a ToolCall with arguments as a list instead of a dict
    When the model is constructed
    Then ValidationError is raised — callers must always pass keyword-style args
    """
    # Act / Assert
    with pytest.raises(ValidationError, match="arguments"):
        ToolCall(tool="x", arguments=["a"])


def test_raises_validation_error_when_ok_is_true_but_value_is_none():
    """
    Given a ToolResult with ok=True but no value
    When the model is constructed
    Then ValidationError is raised — a successful result must carry a value;
    allowing None would silently swallow tool output
    """
    # Act / Assert
    with pytest.raises(ValidationError):
        ToolResult(ok=True, value=None, error=None, redacted=False)


def test_raises_validation_error_when_error_is_set_on_ok_result():
    """
    Given a ToolResult with ok=True and an error string
    When the model is constructed
    Then ValidationError is raised — ok=True with an error is a contradictory
    state that indicates a caller bug
    """
    # Act / Assert
    with pytest.raises(ValidationError):
        ToolResult(ok=True, value={"rows": []}, error="oops", redacted=False)
