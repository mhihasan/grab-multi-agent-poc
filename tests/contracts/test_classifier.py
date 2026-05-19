import pytest
from pydantic import ValidationError

from orchestrator.app.contracts import ClassifyResponse


def test_raises_validation_error_when_agent_name_is_not_in_literal():
    """
    Given a ClassifyResponse with an unrecognised agent name
    When the model is constructed
    Then ValidationError is raised — the orchestrator must never dispatch
    to an unknown agent name
    """
    # Act / Assert
    with pytest.raises(ValidationError, match="agents"):
        ClassifyResponse(track="investigation", agents=["bogus_agent"])


def test_raises_validation_error_when_investigation_track_lacks_summarizer_last():
    """
    Given a ClassifyResponse for the investigation track where summarizer is not last
    When the model is constructed
    Then ValidationError is raised — the summarizer consumes prior agent outputs;
    placing it earlier produces undefined behaviour
    """
    # Act / Assert
    with pytest.raises(ValidationError):
        ClassifyResponse(
            track="investigation",
            agents=["summarizer", "data_agent"],
        )
