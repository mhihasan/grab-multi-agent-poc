import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from orchestrator.app.contracts import ChatRequest, ChatResponse, TokenUsage


def test_accepts_request_with_defaults_when_only_question_is_provided():
    """
    Given a minimal payload containing only a question string
    When ChatRequest is constructed
    Then it is valid and applies documented defaults — callers should not have to
    supply tenant_id or idempotency_key for simple single-tenant use
    """
    # Arrange / Act
    req = ChatRequest(question="x")

    # Assert
    assert req.tenant_id == "default"
    assert req.session_id is None
    assert req.idempotency_key is None


def test_returns_equal_instance_when_response_is_round_tripped_through_dict():
    """
    Given a fully populated ChatResponse
    When it is serialised to a dict and reconstructed
    Then the two instances are equal — required for idempotency cache round-trips
    """
    TRACE_ID = str(uuid.uuid4())
    RUN_ID = uuid.uuid4()
    SESSION_ID = "ses_abc"

    # Arrange
    original = ChatResponse(
        run_id=RUN_ID,
        session_id=SESSION_ID,
        trace_id=TRACE_ID,
        track="enhancement",
        agents_used=["enhancement_agent"],
        final_answer="ok",
        citations=[],
        verifier_score=0.9,
        truncated=False,
        usage=TokenUsage(prompt=10, completion=5),
        cost_usd=Decimal("0.001"),
        is_reviewed=False,
    )

    # Act
    reconstructed = ChatResponse(**original.model_dump())

    # Assert
    assert reconstructed == original


def test_raises_validation_error_when_trace_id_is_missing():
    """
    Given a ChatResponse payload without a trace_id
    When the model is constructed
    Then ValidationError is raised — trace_id is non-negotiable for support lookups
    """
    # Act / Assert
    with pytest.raises(ValidationError, match="trace_id"):
        ChatResponse(
            run_id=uuid.uuid4(),
            session_id="s",
            track="enhancement",
            agents_used=[],
            final_answer="",
            citations=[],
            verifier_score=0.0,
            truncated=False,
            usage=TokenUsage(prompt=0, completion=0),
            cost_usd=Decimal("0"),
            is_reviewed=False,
        )
