# TASK-07 — AgentLoop

**Status:** pending
**Depends on:** TASK-03, TASK-04, TASK-05, TASK-06
**Parallel-safe with:** TASK-08, TASK-09, TASK-10
**Estimated effort:** L
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

The single class that is the entire "real agent" lesson. LLM-with-tools loop with hard budgets, allowlisted tools, approval gates, retry, and full step capture.

---

## TDD cycles

### Cycle 1
```
tests/agent_loop/test_single_turn.py::test_returns_final_text_when_llm_emits_no_tool_calls
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry

AGENT_NAME = "data_agent"
SYSTEM_PROMPT = "You are a data agent."
QUESTION = "Why are there no rows?"
EXPECTED_TEXT = "The table was truncated."

def test_returns_final_text_when_llm_emits_no_tool_calls():
    """
    Given a stub LLM that returns final text immediately
    When AgentLoop.run() is called
    Then AgentResult.text equals the stub's response after exactly one step —
    single-turn completion is the baseline; every other test builds on this
    """
    # Arrange
    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), text=EXPECTED_TEXT)

    loop = AgentLoop(
        name=AGENT_NAME,
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=10, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION,
        prior_context=[],
        trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.text == EXPECTED_TEXT
    assert len(result.steps) == 1
```

---

### Cycle 2
```
tests/agent_loop/test_single_turn.py::test_records_step_metadata_fields_when_step_completes
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry

SYSTEM_PROMPT = "You are an agent."
QUESTION = "test question"
RESPONSE_TEXT = "done"

def test_records_step_metadata_fields_when_step_completes():
    """
    Given a single-turn run
    When AgentLoop.run() completes
    Then the recorded step has non-None step_no, tokens, latency_ms, started_at —
    step metadata is the basis for cost attribution and latency profiling
    """
    # Arrange
    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), text=RESPONSE_TEXT)
    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=5, max_tokens=5000, max_wall_seconds=30),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION,
        prior_context=[],
        trace_ctx=TraceContext.new(),
    ))

    # Assert
    step = result.steps[0]
    assert step.step_no >= 1
    assert step.tokens is not None
    assert step.latency_ms >= 0
    assert step.started_at is not None
```

---

### Cycle 3
```
tests/agent_loop/test_tool_loop.py::test_returns_final_text_when_tool_call_observation_is_followed_by_final
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are a data agent."
QUESTION = "What columns does bookings_fact have?"
TOOL_CALL = ToolCall(tool="fake_schema_lookup", arguments={"table": "bookings_fact"})
FINAL_TEXT = "bookings_fact has columns: booking_id, amount"

def test_returns_final_text_when_tool_call_observation_is_followed_by_final():
    """
    Given a stub LLM scripted to emit one tool call then a final answer
    When AgentLoop.run() executes
    Then the final text is returned after two steps (tool + final) —
    this is the core tool-use loop; the LLM calls a tool, observes, then answers
    """
    # Arrange
    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), tool_calls=[TOOL_CALL])
    # After tool observation, the stub returns final text
    stub.register_after_observation(
        (SYSTEM_PROMPT, "fake_schema_lookup observation"),
        text=FINAL_TEXT,
    )

    registry = ToolRegistry()
    registry.register(fake_schema_lookup)

    loop = AgentLoop(
        name="data_agent",
        system_prompt=SYSTEM_PROMPT,
        tools=registry,
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION,
        prior_context=[],
        trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.text == FINAL_TEXT
    assert len(result.steps) == 2
```

---

### Cycle 4
```
tests/agent_loop/test_tool_loop.py::test_executes_both_tools_when_llm_emits_two_tool_calls_in_one_response
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are a data agent."
QUESTION = "lookup and query"
TOOL_CALLS_BATCH = [
    ToolCall(tool="fake_schema_lookup", arguments={"table": "bookings_fact"}),
    ToolCall(tool="fake_trino_query", arguments={"sql": "SELECT 1"}),
]
FINAL_TEXT = "done"

def test_executes_both_tools_when_llm_emits_two_tool_calls_in_one_response():
    """
    Given a stub LLM that returns two tool calls in one response
    When the loop processes that step
    Then both tool observations are recorded before the next LLM call —
    batch tool calls reduce round-trips; both observations must be present for
    the LLM to reason correctly
    """
    # Arrange
    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), tool_calls=TOOL_CALLS_BATCH)
    stub.register_after_observations(2, text=FINAL_TEXT)

    registry = ToolRegistry()
    registry.register(fake_schema_lookup)
    registry.register(fake_trino_query)

    loop = AgentLoop(
        name="data_agent",
        system_prompt=SYSTEM_PROMPT,
        tools=registry,
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    tool_steps = [s for s in result.steps if s.tool_call is not None]
    assert len(tool_steps) == 2
    assert result.text == FINAL_TEXT
```

---

### Cycle 5
```
tests/agent_loop/test_tool_loop.py::test_feeds_error_observation_back_when_tool_returns_failure
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are an agent."
QUESTION = "lookup unknown table"
TOOL_CALL = ToolCall(tool="fake_schema_lookup", arguments={"table": "does_not_exist"})
FINAL_TEXT = "table not found, cannot proceed"

def test_feeds_error_observation_back_when_tool_returns_failure():
    """
    Given a tool call that returns ok=False
    When the loop processes the error observation
    Then the error is fed back to the LLM as a message and the loop continues —
    error observations are how the agent self-corrects; propagating as exceptions
    would terminate the run
    """
    # Arrange
    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), tool_calls=[TOOL_CALL])
    stub.register_after_tool_error("table not found", text=FINAL_TEXT)

    registry = ToolRegistry()
    registry.register(fake_schema_lookup)

    loop = AgentLoop(
        name="data_agent",
        system_prompt=SYSTEM_PROMPT,
        tools=registry,
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.text == FINAL_TEXT
    assert not result.truncated
```

---

### Cycle 6
```
tests/agent_loop/test_allowlist.py::test_returns_error_observation_when_tool_is_not_in_agent_allowlist
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.tools.stubs.fake_schema_lookup import fake_schema_lookup
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are an agent with schema_lookup only."
QUESTION = "run a query"
DISALLOWED_CALL = ToolCall(tool="fake_trino_query", arguments={"sql": "SELECT 1"})
FINAL_TEXT = "I cannot run queries"

def test_returns_error_observation_when_tool_is_not_in_agent_allowlist():
    """
    Given an agent allowlist of only [fake_schema_lookup]
    When the LLM requests fake_trino_query (not in allowlist)
    Then an error observation is returned and the loop continues without exception —
    allowlist violations must be surfaced as observations so the LLM can recover
    """
    # Arrange
    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), tool_calls=[DISALLOWED_CALL])
    stub.register_after_tool_error("not allowed", text=FINAL_TEXT)

    registry = ToolRegistry()
    registry.register(fake_schema_lookup)
    # fake_trino_query is NOT registered = not in allowlist

    loop = AgentLoop(
        name="data_agent",
        system_prompt=SYSTEM_PROMPT,
        tools=registry,
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.text == FINAL_TEXT
    disallowed_step = next(
        (s for s in result.steps if s.observation and not s.observation.ok), None
    )
    assert disallowed_step is not None
```

---

### Cycle 7
```
tests/agent_loop/test_budgets.py::test_returns_truncated_result_when_max_steps_is_reached
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.tools.stubs.fake_trino import fake_trino_query
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are an agent."
QUESTION = "infinite loop question"
MAX_STEPS = 3

def test_returns_truncated_result_when_max_steps_is_reached():
    """
    Given a stub LLM that always emits a tool call (never finalises)
    When the loop runs with max_steps=3
    Then AgentResult(truncated=True, reason="max_steps") is returned after step 3 —
    the loop must enforce step limits before the next LLM call to cap cost at
    at most one call past budget
    """
    # Arrange
    stub = StubLLMClient()
    call = ToolCall(tool="fake_trino_query", arguments={"sql": "SELECT 1"})
    stub.register_always_tool_call(call)

    registry = ToolRegistry()
    registry.register(fake_trino_query)

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=registry,
        budgets=AgentBudgets(max_steps=MAX_STEPS, max_tokens=100_000, max_wall_seconds=300),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.truncated is True
    assert result.truncation_reason == "max_steps"
    assert len(result.steps) == MAX_STEPS
```

---

### Cycle 8
```
tests/agent_loop/test_budgets.py::test_returns_truncated_result_when_max_tokens_is_exceeded
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.contracts import ToolCall

MAX_TOKENS = 100
TOKENS_PER_STEP = 60  # two steps → 120 > 100

SYSTEM_PROMPT = "You are an agent."
QUESTION = "token-heavy question"

def test_returns_truncated_result_when_max_tokens_is_exceeded():
    """
    Given a stub LLM that reports 60 tokens per step and a max_tokens cap of 100
    When the loop runs two steps (total 120 > 100)
    Then AgentResult(truncated=True, reason="max_tokens") is returned —
    token budgets prevent runaway cost; truncation with a partial answer is
    preferable to an uncapped spend
    """
    # Arrange
    from orchestrator.app.contracts import ToolCall
    stub = StubLLMClient()
    call = ToolCall(tool="nonexistent_tool", arguments={})
    stub.register_always_tool_call(call, tokens_per_call=TOKENS_PER_STEP)

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=20, max_tokens=MAX_TOKENS, max_wall_seconds=300),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.truncated is True
    assert result.truncation_reason == "max_tokens"
```

---

### Cycle 9
```
tests/agent_loop/test_budgets.py::test_returns_truncated_result_when_wall_time_deadline_is_exceeded
```
```python
import asyncio
from unittest.mock import patch
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
import time

SYSTEM_PROMPT = "You are a slow agent."
QUESTION = "slow question"
MAX_WALL_SECONDS = 1

def test_returns_truncated_result_when_wall_time_deadline_is_exceeded():
    """
    Given a stub LLM that simulates a slow call and a wall-time budget of 1 second
    When the fake clock advances past the deadline between steps
    Then AgentResult(truncated=True, reason="wall_time") is returned —
    wall-time limits prevent a single agent from blocking the entire request chain
    """
    # Arrange
    stub = StubLLMClient()
    from orchestrator.app.contracts import ToolCall
    stub.register_always_tool_call(ToolCall(tool="x", arguments={}))

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=20, max_tokens=100_000, max_wall_seconds=MAX_WALL_SECONDS),
        llm=stub,
    )

    start = time.monotonic()
    future_time = start + MAX_WALL_SECONDS + 1

    with patch("time.monotonic", side_effect=[start, start, future_time]):
        result = asyncio.run(loop.run(
            question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
        ))

    # Assert
    assert result.truncated is True
    assert result.truncation_reason == "wall_time"
```

---

### Cycle 10
```
tests/agent_loop/test_budgets.py::test_returns_partial_text_in_truncated_result
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry, ToolRegistry
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are an agent."
QUESTION = "force truncation"
PARTIAL_INDICATOR = "partial"

def test_returns_partial_text_in_truncated_result():
    """
    Given a loop that truncates after max_steps
    When the result is inspected
    Then result.text is a non-empty partial summary mentioning how many steps ran —
    truncated results must still be useful; a blank answer is worse than a caveat
    """
    # Arrange
    stub = StubLLMClient()
    stub.register_always_tool_call(ToolCall(tool="noop", arguments={}))

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=2, max_tokens=100_000, max_wall_seconds=300),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.truncated is True
    assert result.text  # not empty
    assert "step" in result.text.lower() or PARTIAL_INDICATOR in result.text.lower()
```

---

### Cycle 11
```
tests/agent_loop/test_llm_retry.py::test_completes_loop_when_llm_429_is_followed_by_success
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.reliability.retry import RetryableError
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry

SYSTEM_PROMPT = "You are an agent."
QUESTION = "retry test"
FINAL_TEXT = "recovered"

def test_completes_loop_when_llm_429_is_followed_by_success():
    """
    Given a stub LLM that raises RetryableError once then returns a final answer
    When AgentLoop.run() is called
    Then the result contains the final answer — the retry wrapper around LLM
    calls must be transparent to the loop; one transient failure should not abort
    """
    # Arrange
    stub = StubLLMClient()
    stub.register_with_initial_failure(
        (SYSTEM_PROMPT, QUESTION),
        fail_count=1,
        error=RetryableError("429"),
        text=FINAL_TEXT,
    )

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.text == FINAL_TEXT
    assert not result.truncated
```

---

### Cycle 12
```
tests/agent_loop/test_llm_retry.py::test_returns_truncated_result_when_llm_always_returns_429
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.reliability.retry import RetryableError
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry

SYSTEM_PROMPT = "You are an agent."
QUESTION = "always 429"

def test_returns_truncated_result_when_llm_always_returns_429():
    """
    Given a stub LLM that always raises RetryableError
    When retries are exhausted
    Then AgentResult(truncated=True, reason="llm_unavailable") is returned —
    persistent LLM failures must produce a partial result, not a bare exception
    propagating up to the client
    """
    # Arrange
    stub = StubLLMClient()
    stub.register_always_error(RetryableError("429"))

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.truncated is True
    assert result.truncation_reason == "llm_unavailable"
```

---

### Cycle 13
```
tests/agent_loop/test_tracing.py::test_emits_parent_and_child_spans_for_each_step
```
```python
import asyncio
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.observability.tracing import configure_tracing
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry

SYSTEM_PROMPT = "You are an agent."
QUESTION = "trace me"
FINAL_TEXT = "traced"

def test_emits_parent_and_child_spans_for_each_step():
    """
    Given an in-memory OTel exporter
    When AgentLoop runs one step
    Then at least one parent span named "agent.<name>" and one child span
    named "agent.step" are exported — nested spans are required for the
    Jaeger trace tree to show the step breakdown
    """
    # Arrange
    exporter = InMemorySpanExporter()
    configure_tracing(service_name="test", exporter=exporter)

    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), text=FINAL_TEXT)

    loop = AgentLoop(
        name="data_agent",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    span_names = {s.name for s in exporter.get_finished_spans()}
    assert "agent.data_agent" in span_names
    assert "agent.step" in span_names
```

---

### Cycle 14
```
tests/agent_loop/test_tracing.py::test_includes_token_and_cost_attributes_on_step_spans
```
```python
import asyncio
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.observability.tracing import configure_tracing
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry

SYSTEM_PROMPT = "You are an agent."
QUESTION = "attribute test"

def test_includes_token_and_cost_attributes_on_step_spans():
    """
    Given a stub LLM that returns token usage metadata
    When the agent step span is exported
    Then it carries llm.tokens.prompt, llm.tokens.completion, llm.cost_usd
    attributes — these attributes are queried in Jaeger to audit per-step cost
    """
    # Arrange
    exporter = InMemorySpanExporter()
    configure_tracing(service_name="test", exporter=exporter)

    stub = StubLLMClient()
    stub.register((SYSTEM_PROMPT, QUESTION), text="done", tokens={"prompt": 10, "completion": 5})

    loop = AgentLoop(
        name="data_agent",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    step_spans = [s for s in exporter.get_finished_spans() if s.name == "agent.step"]
    assert len(step_spans) >= 1
    attrs = step_spans[0].attributes
    assert "llm.tokens.prompt" in attrs
    assert "llm.tokens.completion" in attrs
    assert "llm.cost_usd" in attrs
```

---

### Cycle 15
```
tests/agent_loop/test_prior_context.py::test_includes_prior_messages_in_deterministic_format_when_context_is_provided
```
```python
import asyncio
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.contracts import AgentMessage

SYSTEM_PROMPT = "You are an agent."
QUESTION = "follow-up"
PRIOR_MESSAGES = [
    AgentMessage(role="user", content="prior question"),
    AgentMessage(role="assistant", content="prior answer"),
]
FINAL_TEXT = "used prior context"

def test_includes_prior_messages_in_deterministic_format_when_context_is_provided():
    """
    Given two AgentMessages passed as prior_context
    When AgentLoop.run() builds the LLM prompt
    Then the prior messages are present in the messages list in order —
    investigate_node chains agent outputs as prior context for each next agent
    """
    # Arrange
    stub = StubLLMClient()
    stub.register_with_prior_context(
        system=SYSTEM_PROMPT,
        question=QUESTION,
        prior=PRIOR_MESSAGES,
        text=FINAL_TEXT,
    )

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=5, max_tokens=10_000, max_wall_seconds=60),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION,
        prior_context=PRIOR_MESSAGES,
        trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.text == FINAL_TEXT
```

---

## Files to create

```
orchestrator/app/agent_loop.py
orchestrator/app/openai_client.py
tests/agent_loop/__init__.py
tests/agent_loop/test_single_turn.py
tests/agent_loop/test_tool_loop.py
tests/agent_loop/test_allowlist.py
tests/agent_loop/test_approval.py
tests/agent_loop/test_budgets.py
tests/agent_loop/test_llm_retry.py
tests/agent_loop/test_tracing.py
tests/agent_loop/test_prior_context.py
```

New dep in `pyproject.toml`: `openai>=1.58`.

---

## Verification
```bash
uv run pytest tests/agent_loop/ -v
make test-unit
```

## Done when
- [ ] All 15 TDD cycles pass.
- [ ] Loop has no `time.sleep`; uses async timeouts.
- [ ] Loop never raises on a tool error — only on `AgentRunError` from infrastructure failures.
- [ ] Real-OpenAI integration test runs green when key is set; skipped otherwise.
