# TASK-02 — Contracts + trace primitives

**Status:** pending
**Depends on:** TASK-01
**Parallel-safe with:** none
**Estimated effort:** M

## Goal
The Pydantic models that every service and module will import. Plus the in-process `TraceContext` primitive that propagates `trace_id`/`run_id` and acts as the parent for OTel spans (real OTel wiring lands in TASK-05; this task ships the *shape*).

Also ships the stub LLM client described in `TASK-CONVENTIONS.md` so later tasks can write deterministic tests.

## Why this is its own task
Contracts are the spine. Getting them wrong forces churn in every downstream task. Land them once, freeze them.

## Test First
Contracts:
- `tests/contracts/test_chat.py::test_accepts_request_with_defaults_when_only_question_is_provided` — `ChatRequest(question="x")` valid; defaults `tenant_id="default"`, `session_id` None, `idempotency_key` None.
- `tests/contracts/test_chat.py::test_returns_equal_instance_when_response_is_round_tripped_through_dict` — `ChatResponse(...).model_dump()` followed by `ChatResponse(**dump)` is equal.
- `tests/contracts/test_chat.py::test_raises_validation_error_when_trace_id_is_missing` — missing `trace_id` raises `ValidationError`.
- `tests/contracts/test_agent.py::test_raises_validation_error_when_step_no_is_zero` — `AgentStep(step_no=0, ...)` raises (steps are 1-indexed).
- `tests/contracts/test_agent.py::test_raises_validation_error_when_tool_call_arguments_is_not_dict` — `ToolCall(tool="x", arguments=["a"])` raises.
- `tests/contracts/test_agent.py::test_raises_validation_error_when_ok_is_true_but_value_is_none` — `ToolResult(ok=True, value=None, error=None)` raises ("ok requires value").
- `tests/contracts/test_agent.py::test_raises_validation_error_when_error_is_set_on_ok_result` — `ToolResult(ok=True, value=1, error="x")` raises.
- `tests/contracts/test_classifier.py::test_raises_validation_error_when_agent_name_is_not_in_literal` — `ClassifyResponse(track="investigation", agents=["bogus_agent"])` raises (agents constrained to a `Literal` of known names).
- `tests/contracts/test_classifier.py::test_raises_validation_error_when_investigation_track_lacks_summarizer_last` — investigation track without summarizer last raises.
- `tests/contracts/test_token_usage.py::test_returns_correct_total_when_two_usages_are_added` — `(TokenUsage(prompt=10, completion=5) + TokenUsage(prompt=2, completion=3)).total == 20`.
- `tests/contracts/test_token_usage.py::test_returns_expected_decimal_when_cost_usd_is_computed_for_model` — given a price table, `usage.cost_usd("gpt-4o-mini")` returns expected `Decimal`.

Trace:
- `tests/trace/test_context.py::test_generates_nonempty_uuid4_ids_when_new_context_is_created` — `TraceContext.new()` has non-empty `trace_id` and `run_id`, both UUID4 strings.
- `tests/trace/test_context.py::test_preserves_trace_id_and_creates_new_run_id_when_child_is_derived` — `parent.child()` yields same `trace_id` but new `run_id`.
- `tests/trace/test_context.py::test_grows_span_stack_when_nested_spans_are_entered` — entering `ctx.span("a")` then `ctx.span("b")` produces a 2-deep stack; on exit stack pops.
- `tests/trace/test_context.py::test_emits_span_event_with_start_and_end_when_span_exits` — `ctx.span("x")` records a span event with start + end on the in-memory `TraceBus`.

Stub LLM:
- `tests/llm/test_stub.py::test_returns_registered_canned_response_when_fingerprint_matches` — registering `("agent=data_agent", "what tables exist")` → `{text: "tables: a,b"}` and asking for that prompt returns it deterministically.
- `tests/llm/test_stub.py::test_raises_stub_llm_miss_when_prompt_is_not_registered` — unregistered prompt raises `StubLLMMiss` with the fingerprint that wasn't matched (so tests can register it).
- `tests/llm/test_stub.py::test_returns_tool_call_response_when_registered_response_has_tool_calls` — a registered response with `tool_calls=[ToolCall(...)]` is returned as a `LLMResponse` with `is_final=False`.

## Implementation
- `orchestrator/app/contracts.py` — all Pydantic v2 models per `v2/DESIGN.md` § Contracts.
  - `ChatRequest`, `ChatResponse`, `Citation`, `TokenUsage`, `AgentStep`, `ToolCall`, `ToolResult`, `AgentResult`, `AgentMessage`, `SessionState`, `ClassifyRequest`, `ClassifyResponse`, `VerifyRequest`, `VerifyResponse`.
  - `AgentName = Literal["data_agent","code_search_agent","oncall_agent","enhancement_agent","summarizer"]`.
- `orchestrator/app/pricing.py` — model→price dict, `cost_for(usage, model) -> Decimal`.
- `orchestrator/app/trace.py` — `TraceContext`, `TraceBus`, `SpanEvent`. In-memory bus that tests assert on; OTel wiring (TASK-05) will subscribe to the bus.
- `orchestrator/app/llm.py` — abstract `LLMClient` protocol + `LLMResponse` dataclass.
- `orchestrator/app/llm_stub.py` — `StubLLMClient` implementing the protocol; registry keyed by fingerprint (system+user hash); raises `StubLLMMiss` on unknown.

New deps added to `pyproject.toml` `[project.dependencies]` and synced with `uv sync`: `pydantic>=2.10`.

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code. One red→green cycle per test bullet.

## Verification
```bash
make test-unit
# All 16 tests in tests/contracts/, tests/trace/, tests/llm/ pass.
```

## Done when
- [ ] All Test First tests pass.
- [ ] `mypy orchestrator/app/contracts.py orchestrator/app/trace.py orchestrator/app/llm.py orchestrator/app/llm_stub.py` is clean.
- [ ] No code beyond what tests required.
