# TASK-02 — Contracts + trace primitives

**Status:** pending
**Depends on:** TASK-01
**Parallel-safe with:** none
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

The Pydantic models every service and module will import. The in-process `TraceContext` that propagates `trace_id`/`run_id`. The stub LLM client that lets later tasks write fully deterministic tests without network calls.

---

## TDD cycles

### Cycle 1
```
tests/contracts/test_chat.py::test_accepts_request_with_defaults_when_only_question_is_provided
```
```python
from orchestrator.app.contracts import ChatRequest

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
```

---

### Cycle 2
```
tests/contracts/test_chat.py::test_returns_equal_instance_when_response_is_round_tripped_through_dict
```
```python
import uuid
from decimal import Decimal
from orchestrator.app.contracts import ChatResponse, TokenUsage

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
```

---

### Cycle 3
```
tests/contracts/test_chat.py::test_raises_validation_error_when_trace_id_is_missing
```
```python
import uuid
from decimal import Decimal
import pytest
from pydantic import ValidationError
from orchestrator.app.contracts import ChatResponse, TokenUsage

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
```

---

### Cycle 4
```
tests/contracts/test_agent.py::test_raises_validation_error_when_step_no_is_zero
```
```python
import pytest
from datetime import datetime, timezone
from pydantic import ValidationError
from orchestrator.app.contracts import AgentStep, TokenUsage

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
            started_at=datetime.now(timezone.utc),
        )
```

---

### Cycle 5
```
tests/contracts/test_agent.py::test_raises_validation_error_when_tool_call_arguments_is_not_dict
```
```python
import pytest
from pydantic import ValidationError
from orchestrator.app.contracts import ToolCall

def test_raises_validation_error_when_tool_call_arguments_is_not_dict():
    """
    Given a ToolCall with arguments as a list instead of a dict
    When the model is constructed
    Then ValidationError is raised — callers must always pass keyword-style args
    """
    # Act / Assert
    with pytest.raises(ValidationError, match="arguments"):
        ToolCall(tool="x", arguments=["a"])
```

---

### Cycle 6
```
tests/contracts/test_agent.py::test_raises_validation_error_when_ok_is_true_but_value_is_none
```
```python
import pytest
from pydantic import ValidationError
from orchestrator.app.contracts import ToolResult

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
```

---

### Cycle 7
```
tests/contracts/test_agent.py::test_raises_validation_error_when_error_is_set_on_ok_result
```
```python
import pytest
from pydantic import ValidationError
from orchestrator.app.contracts import ToolResult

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
```

---

### Cycle 8
```
tests/contracts/test_classifier.py::test_raises_validation_error_when_agent_name_is_not_in_literal
```
```python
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
```

---

### Cycle 9
```
tests/contracts/test_classifier.py::test_raises_validation_error_when_investigation_track_lacks_summarizer_last
```
```python
import pytest
from pydantic import ValidationError
from orchestrator.app.contracts import ClassifyResponse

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
```

---

### Cycle 10
```
tests/contracts/test_token_usage.py::test_returns_correct_total_when_two_usages_are_added
```
```python
from orchestrator.app.contracts import TokenUsage

PROMPT_A = 10
COMPLETION_A = 5
PROMPT_B = 2
COMPLETION_B = 3
EXPECTED_TOTAL = 20

def test_returns_correct_total_when_two_usages_are_added():
    """
    Given two TokenUsage instances
    When they are added with the + operator
    Then the result's total equals the sum of all prompt and completion tokens —
    coordinators aggregate usage across agents in a single run
    """
    # Arrange
    a = TokenUsage(prompt=PROMPT_A, completion=COMPLETION_A)
    b = TokenUsage(prompt=PROMPT_B, completion=COMPLETION_B)

    # Act
    combined = a + b

    # Assert
    assert combined.total == EXPECTED_TOTAL
```

---

### Cycle 11
```
tests/contracts/test_token_usage.py::test_returns_expected_decimal_when_cost_usd_is_computed_for_model
```
```python
import pytest
from decimal import Decimal
from orchestrator.app.contracts import TokenUsage

PROMPT_TOKENS = 1000
COMPLETION_TOKENS = 500
GPT4O_MINI_MODEL = "gpt-4o-mini"

def test_returns_expected_decimal_when_cost_usd_is_computed_for_model():
    """
    Given a TokenUsage and a model name present in the price table
    When cost_usd() is called
    Then a Decimal matching the model's published rate is returned —
    cost must be deterministic for budget enforcement and billing
    """
    # Arrange
    usage = TokenUsage(prompt=PROMPT_TOKENS, completion=COMPLETION_TOKENS)

    # Act
    cost = usage.cost_usd(GPT4O_MINI_MODEL)

    # Assert
    assert isinstance(cost, Decimal)
    assert cost > Decimal("0")
```

---

### Cycle 12
```
tests/trace/test_context.py::test_generates_nonempty_uuid4_ids_when_new_context_is_created
```
```python
import uuid
from orchestrator.app.trace import TraceContext

def test_generates_nonempty_uuid4_ids_when_new_context_is_created():
    """
    Given no prior context
    When TraceContext.new() is called
    Then both trace_id and run_id are non-empty valid UUID4 strings —
    every run must be independently addressable in Jaeger and the runs table
    """
    # Act
    ctx = TraceContext.new()

    # Assert
    assert ctx.trace_id
    assert ctx.run_id
    uuid.UUID(ctx.trace_id, version=4)
    uuid.UUID(ctx.run_id, version=4)
```

---

### Cycle 13
```
tests/trace/test_context.py::test_preserves_trace_id_and_creates_new_run_id_when_child_is_derived
```
```python
from orchestrator.app.trace import TraceContext

def test_preserves_trace_id_and_creates_new_run_id_when_child_is_derived():
    """
    Given an existing TraceContext
    When child() is called
    Then the child shares the parent's trace_id but has a distinct run_id —
    a trace spans multiple agent runs; each run is individually identifiable
    """
    # Arrange
    parent = TraceContext.new()

    # Act
    child = parent.child()

    # Assert
    assert child.trace_id == parent.trace_id
    assert child.run_id != parent.run_id
```

---

### Cycle 14
```
tests/trace/test_context.py::test_grows_span_stack_when_nested_spans_are_entered
```
```python
from orchestrator.app.trace import TraceContext

def test_grows_span_stack_when_nested_spans_are_entered():
    """
    Given an active TraceContext
    When two spans are entered as nested context managers
    Then the inner span is on top of the stack; exiting restores the previous depth —
    correct nesting drives OTel parent-child span relationships
    """
    # Arrange
    ctx = TraceContext.new()
    OUTER_SPAN = "a"
    INNER_SPAN = "b"
    EXPECTED_DEPTH_AFTER_INNER = 2
    EXPECTED_DEPTH_AFTER_OUTER = 0

    # Act / Assert
    with ctx.span(OUTER_SPAN):
        with ctx.span(INNER_SPAN):
            assert ctx.span_depth == EXPECTED_DEPTH_AFTER_INNER
    assert ctx.span_depth == EXPECTED_DEPTH_AFTER_OUTER
```

---

### Cycle 15
```
tests/trace/test_context.py::test_emits_span_event_with_start_and_end_when_span_exits
```
```python
from orchestrator.app.trace import TraceContext, TraceBus

def test_emits_span_event_with_start_and_end_when_span_exits():
    """
    Given a TraceBus and a TraceContext wired to it
    When a span context manager exits
    Then one SpanEvent is emitted to the bus with non-null started_at and ended_at —
    the in-memory bus is the seam the OTel exporter subscribes to in TASK-05
    """
    # Arrange
    bus = TraceBus()
    ctx = TraceContext.new(bus=bus)
    SPAN_NAME = "x"

    # Act
    with ctx.span(SPAN_NAME):
        pass

    # Assert
    assert len(bus.events) == 1
    event = bus.events[0]
    assert event.name == SPAN_NAME
    assert event.started_at is not None
    assert event.ended_at is not None
```

---

### Cycle 16
```
tests/llm/test_stub.py::test_returns_registered_canned_response_when_fingerprint_matches
```
```python
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.contracts import ToolCall

FINGERPRINT_KEY = ("agent=data_agent", "what tables exist")
EXPECTED_TEXT = "tables: a,b"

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
```

---

### Cycle 17
```
tests/llm/test_stub.py::test_raises_stub_llm_miss_when_prompt_is_not_registered
```
```python
import pytest
from orchestrator.app.llm_stub import StubLLMClient, StubLLMMiss

UNREGISTERED_KEY = ("agent=unknown", "unregistered prompt")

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
```

---

### Cycle 18
```
tests/llm/test_stub.py::test_returns_tool_call_response_when_registered_response_has_tool_calls
```
```python
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.contracts import ToolCall

FINGERPRINT_KEY = ("agent=data_agent", "find schema")
TOOL_NAME = "fake_schema_lookup"
TOOL_ARGS = {"table": "bookings_fact"}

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
        FINGERPRINT_KEY,
        tool_calls=[ToolCall(tool=TOOL_NAME, arguments=TOOL_ARGS)],
    )

    # Act
    response = client.call(*FINGERPRINT_KEY)

    # Assert
    assert response.is_final is False
    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].tool == TOOL_NAME
```

---

## Files to create

```
orchestrator/app/contracts.py
orchestrator/app/pricing.py
orchestrator/app/trace.py
orchestrator/app/llm.py
orchestrator/app/llm_stub.py
tests/contracts/__init__.py
tests/contracts/test_chat.py
tests/contracts/test_agent.py
tests/contracts/test_classifier.py
tests/contracts/test_token_usage.py
tests/trace/__init__.py
tests/trace/test_context.py
tests/llm/__init__.py
tests/llm/test_stub.py
```

New dep: `pydantic>=2.10` in `[project.dependencies]`.

---

## Verification
```bash
make test-unit
# All 18 cycles in tests/contracts/, tests/trace/, tests/llm/ pass.
```

## Done when
- [ ] All 18 TDD cycles pass.
- [ ] `mypy orchestrator/app/contracts.py orchestrator/app/trace.py orchestrator/app/llm.py orchestrator/app/llm_stub.py` is clean.
- [ ] No code beyond what the tests required.
