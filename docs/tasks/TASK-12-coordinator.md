# TASK-12 — Run Coordinator

**Status:** pending
**Depends on:** TASK-08, TASK-10, TASK-11
**Parallel-safe with:** none
**Estimated effort:** L
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

The in-process orchestration logic. Wires: cost gate → classifier → dispatch agents → verifier → persist. Pure Python — no FastAPI imports.

---

## TDD cycles

### Cycle 1
```
tests/coordinator/test_enhancement_flow.py::test_returns_enhancement_track_response_when_classifier_routes_to_enhancement
```
```python
import asyncio
import pytest
from orchestrator.app.coordinator import RunCoordinator
from orchestrator.app.contracts import ChatRequest, ChatResponse
from unittest.mock import AsyncMock

QUESTION = "How can we improve the bookings pipeline?"

def test_returns_enhancement_track_response_when_classifier_routes_to_enhancement(
    stub_coordinator,
):
    """
    Given a stub classifier returning track=enhancement
    When RunCoordinator.run() is called
    Then ChatResponse.track="enhancement" with one agent in agents_used —
    the enhancement path is the simpler of the two tracks; it must complete
    end-to-end before the investigation path is attempted
    """
    # Arrange
    req = ChatRequest(question=QUESTION)

    # Act
    result = asyncio.run(stub_coordinator.run(req))

    # Assert
    assert isinstance(result, ChatResponse)
    assert result.track == "enhancement"
    assert len(result.agents_used) == 1
    assert "enhancement_agent" in result.agents_used
```

---

### Cycle 2
```
tests/coordinator/test_investigation_flow.py::test_returns_response_with_citations_when_investigation_chain_completes
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

QUESTION = "Why are there no rows in bookings_fact?"

def test_returns_response_with_citations_when_investigation_chain_completes(
    investigation_stub_coordinator,
):
    """
    Given a stub classifier returning investigation track [data_agent, oncall_agent, summarizer]
    When RunCoordinator.run() completes
    Then ChatResponse includes at least one citation — the investigation chain must
    produce a grounded answer with citations; an empty citations list indicates the
    summarizer did not receive agent context
    """
    # Arrange
    req = ChatRequest(question=QUESTION)

    # Act
    result = asyncio.run(investigation_stub_coordinator.run(req))

    # Assert
    assert result.track == "investigation"
    assert len(result.citations) >= 1
    assert "summarizer" in result.agents_used
    assert result.agents_used[-1] == "summarizer"
```

---

### Cycle 3
```
tests/coordinator/test_persistence.py::test_persists_run_record_with_all_required_fields_after_run
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

REQUIRED_COLUMNS = {
    "trace_id", "usage", "cost_usd", "prompt_hashes", "verifier_score"
}

def test_persists_run_record_with_all_required_fields_after_run(
    stub_coordinator_with_db,
    db_session,
):
    """
    Given a completed run
    When the sqlite runs table is queried
    Then a row exists containing trace_id, usage, cost_usd, prompt_hashes, verifier_score —
    these fields are the minimum audit record; missing any one breaks cost reporting
    or prompt regression tracking
    """
    # Arrange
    req = ChatRequest(question="test run")

    # Act
    asyncio.run(stub_coordinator_with_db.run(req))

    # Assert
    row = db_session.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT 1").fetchone()
    assert row is not None
    row_dict = dict(row)
    for col in REQUIRED_COLUMNS:
        assert col in row_dict, f"Missing column: {col}"
        assert row_dict[col] is not None
```

---

### Cycle 4
```
tests/coordinator/test_persistence.py::test_writes_trace_jsonl_with_events_for_all_phases
```
```python
import asyncio
import json
from pathlib import Path
from orchestrator.app.contracts import ChatRequest

EXPECTED_PHASES = {"classify", "agent", "verify", "persist"}

def test_writes_trace_jsonl_with_events_for_all_phases(
    stub_coordinator_with_db,
    tmp_traces_dir,
):
    """
    Given a completed run
    When the per-run .jsonl trace file is inspected
    Then it contains events for classify, agent execution, verify, and persist —
    the .jsonl files are the source of truth for offline debugging when Jaeger
    has aged out the spans
    """
    # Arrange
    req = ChatRequest(question="trace phases test")

    # Act
    result = asyncio.run(stub_coordinator_with_db.run(req))
    trace_file = tmp_traces_dir / f"{result.trace_id}.jsonl"

    # Assert
    assert trace_file.exists()
    events = [json.loads(line) for line in trace_file.read_text().splitlines()]
    phases_found = {e.get("phase") for e in events}
    assert EXPECTED_PHASES <= phases_found
```

---

### Cycle 5
```
tests/coordinator/test_cost_gate.py::test_raises_budget_exceeded_without_calling_llm_when_daily_cap_is_reached
```
```python
import asyncio
import pytest
from orchestrator.app.contracts import ChatRequest
from orchestrator.app.guardrails.cost import BudgetExceeded

def test_raises_budget_exceeded_without_calling_llm_when_daily_cap_is_reached(
    over_budget_coordinator,
    llm_call_counter,
):
    """
    Given a coordinator with daily cap already reached
    When RunCoordinator.run() is called
    Then BudgetExceeded is raised before any LLM call is made —
    the cost gate must be the first check so over-budget tenants cannot
    consume additional tokens
    """
    # Arrange
    req = ChatRequest(question="any question")

    # Act / Assert
    with pytest.raises(BudgetExceeded):
        asyncio.run(over_budget_coordinator.run(req))

    assert llm_call_counter.count == 0
```

---

### Cycle 6
```
tests/coordinator/test_cost_gate.py::test_skips_remaining_agents_and_returns_truncated_when_per_run_budget_is_exhausted_mid_chain
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

def test_skips_remaining_agents_and_returns_truncated_when_per_run_budget_is_exhausted_mid_chain(
    mid_chain_budget_coordinator,
):
    """
    Given a per-run budget that is exhausted after the first agent
    When RunCoordinator.run() runs the investigation chain
    Then remaining agents are skipped, summarizer still runs on partial context,
    and ChatResponse.truncated=True — partial answers with a caveat are better
    than failing the entire run
    """
    # Arrange
    req = ChatRequest(question="investigation budget test")

    # Act
    result = asyncio.run(mid_chain_budget_coordinator.run(req))

    # Assert
    assert result.truncated is True
    assert "summarizer" in result.agents_used  # summarizer always runs
```

---

### Cycle 7
```
tests/coordinator/test_verifier.py::test_sets_verifier_score_field_and_optionally_refuses_when_score_is_low
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

LOW_SCORE = 0.3

def test_sets_verifier_score_field_and_optionally_refuses_when_score_is_low(
    low_verifier_score_coordinator,
):
    """
    Given a stub verifier returning score=0.3
    When RunCoordinator.run() completes
    Then ChatResponse.verifier_score == 0.3 — the score is always surfaced to
    the client so they can judge the reliability of the answer
    """
    # Arrange
    req = ChatRequest(question="verify me")

    # Act
    result = asyncio.run(low_verifier_score_coordinator.run(req))

    # Assert
    import pytest
    assert result.verifier_score == pytest.approx(LOW_SCORE, rel=1e-2)
```

---

### Cycle 8
```
tests/coordinator/test_verifier.py::test_continues_with_degraded_flag_when_verifier_service_is_down
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

def test_continues_with_degraded_flag_when_verifier_service_is_down(
    degraded_verifier_coordinator,
):
    """
    Given a verifier service that raises a connection error
    When RunCoordinator.run() completes
    Then the run succeeds with verifier_score=None and verifier_degraded=True
    in the trace — verifier failures must not abort a run; the user still
    gets an answer
    """
    # Arrange
    req = ChatRequest(question="verifier down test")

    # Act
    result = asyncio.run(degraded_verifier_coordinator.run(req))

    # Assert
    assert result is not None
    assert result.verifier_score is None
```

---

### Cycle 9
```
tests/coordinator/test_failures.py::test_raises_upstream_unavailable_when_classifier_breaker_is_open
```
```python
import asyncio
import pytest
from orchestrator.app.contracts import ChatRequest
from orchestrator.app.coordinator import UpstreamUnavailable

def test_raises_upstream_unavailable_when_classifier_breaker_is_open(
    open_classifier_breaker_coordinator,
):
    """
    Given a coordinator whose classifier client circuit breaker is open
    When RunCoordinator.run() is called
    Then UpstreamUnavailable("classifier") is raised — the orchestrator maps
    this to a 503 response; the client must receive a meaningful error
    """
    # Arrange
    req = ChatRequest(question="any")

    # Act / Assert
    with pytest.raises(UpstreamUnavailable) as exc_info:
        asyncio.run(open_classifier_breaker_coordinator.run(req))

    assert "classifier" in str(exc_info.value).lower()
```

---

### Cycle 10
```
tests/coordinator/test_failures.py::test_returns_truncated_partial_result_when_agent_raises_run_error
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

def test_returns_truncated_partial_result_when_agent_raises_run_error(
    agent_error_coordinator,
):
    """
    Given a data_agent that raises AgentRunError
    When RunCoordinator.run() is called with an investigation question
    Then ChatResponse.truncated=True is returned — agent infrastructure failures
    must produce a partial result rather than propagating the exception to the client
    """
    # Arrange
    req = ChatRequest(question="trigger agent error")

    # Act
    result = asyncio.run(agent_error_coordinator.run(req))

    # Assert
    assert result.truncated is True
```

---

### Cycle 11
```
tests/coordinator/test_idempotency.py::test_returns_cached_response_without_redispatching_when_same_key_is_replayed
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

IDEMPOTENCY_KEY = "idem-key-001"

def test_returns_cached_response_without_redispatching_when_same_key_is_replayed(
    stub_coordinator_with_cache,
    llm_call_counter,
):
    """
    Given two ChatRequests sharing the same idempotency_key
    When both are submitted
    Then the second returns the cached ChatResponse without any LLM calls —
    idempotency prevents duplicate billing on client retries
    """
    # Arrange
    req = ChatRequest(question="test idempotency", idempotency_key=IDEMPOTENCY_KEY)

    # Act
    first_result = asyncio.run(stub_coordinator_with_cache.run(req))
    calls_after_first = llm_call_counter.count

    second_result = asyncio.run(stub_coordinator_with_cache.run(req))

    # Assert
    assert first_result.run_id == second_result.run_id
    assert llm_call_counter.count == calls_after_first  # no new calls
```

---

### Cycle 12
```
tests/coordinator/test_tracing.py::test_propagates_trace_id_header_on_all_outbound_service_calls
```
```python
import asyncio
from orchestrator.app.contracts import ChatRequest

def test_propagates_trace_id_header_on_all_outbound_service_calls(
    tracing_stub_coordinator,
    outbound_request_recorder,
):
    """
    Given a coordinator with a recording HTTP transport
    When RunCoordinator.run() makes calls to classifier and verifier
    Then every outbound HTTP call carries X-Trace-Id matching the response trace_id —
    trace propagation is how Jaeger links spans across service boundaries
    """
    # Arrange
    req = ChatRequest(question="trace propagation test")

    # Act
    result = asyncio.run(tracing_stub_coordinator.run(req))

    # Assert
    for recorded_request in outbound_request_recorder.requests:
        assert "X-Trace-Id" in recorded_request.headers
        assert recorded_request.headers["X-Trace-Id"] == result.trace_id
```

---

## Files to create

```
orchestrator/app/coordinator.py
orchestrator/app/clients/__init__.py
orchestrator/app/clients/classifier_client.py
orchestrator/app/clients/memory_client.py
orchestrator/app/clients/verifier_client.py
orchestrator/app/store.py
orchestrator/app/trace_sink.py
tests/coordinator/__init__.py
tests/coordinator/conftest.py
tests/coordinator/test_enhancement_flow.py
tests/coordinator/test_investigation_flow.py
tests/coordinator/test_persistence.py
tests/coordinator/test_cost_gate.py
tests/coordinator/test_verifier.py
tests/coordinator/test_failures.py
tests/coordinator/test_idempotency.py
tests/coordinator/test_tracing.py
```

New deps: `aiosqlite>=0.20`, `sqlalchemy>=2.0`, `httpx>=0.28`.

---

## Verification
```bash
make test-unit
```

## Done when
- [ ] All 12 TDD cycles pass.
- [ ] Coordinator does not import FastAPI; pure logic.
- [ ] Every outbound HTTP call uses the same client base class.
- [ ] sqlite schema migration runs idempotently at startup.
