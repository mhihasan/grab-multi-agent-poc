# TASK-07 — AgentLoop

**Status:** pending
**Depends on:** TASK-03, TASK-04, TASK-05, TASK-06
**Parallel-safe with:** TASK-08, TASK-09, TASK-10
**Estimated effort:** L

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
The single class that is the entire "real agent" lesson. LLM-with-tools loop with hard budgets, allowlisted tools, approval gates, retry, and full step capture.

## Why this is its own task
This is the architecturally load-bearing piece. It must be implementable in isolation, testable without OpenAI (stub LLM), and reusable for every specialist agent.

## Test First
Happy path:
- `tests/agent_loop/test_single_turn.py::test_returns_final_text_when_llm_emits_no_tool_calls` — stub LLM returns final text on first call; loop returns it after 1 step.
- `tests/agent_loop/test_single_turn.py::test_records_step_metadata_fields_when_step_completes` — step has `step_no`, `tokens`, `latency_ms`, `started_at`.

Tool loop:
- `tests/agent_loop/test_tool_loop.py::test_returns_final_text_when_tool_call_observation_is_followed_by_final` — stub LLM emits tool call → observation appended → stub LLM emits final → returns.
- `tests/agent_loop/test_tool_loop.py::test_executes_both_tools_when_llm_emits_two_tool_calls_in_one_response` — single LLM response with 2 tool calls → both executed in order, both observations appended.
- `tests/agent_loop/test_tool_loop.py::test_feeds_error_observation_back_when_tool_returns_failure` — tool returns `ok=False` → next LLM call receives the error as an observation message.

Allowlist:
- `tests/agent_loop/test_allowlist.py::test_returns_error_observation_when_tool_is_not_in_agent_allowlist` — agent allowlist `[a]`, LLM calls `b` → observation `tool b not allowed`; loop continues.
- `tests/agent_loop/test_allowlist.py::test_completes_without_exception_when_disallowed_tool_is_requested` — same scenario, eventually final text.

Approval:
- `tests/agent_loop/test_approval.py::test_returns_error_observation_when_dangerous_tool_has_no_approver` — risk=dangerous + no approver → error observation.
- `tests/agent_loop/test_approval.py::test_executes_dangerous_tool_when_auto_approver_is_configured` — `AutoApprover()` → executes.

Budgets:
- `tests/agent_loop/test_budgets.py::test_returns_truncated_result_when_max_steps_is_reached` — stub LLM that always emits a tool call → after `max_steps=3`, returns `AgentResult(truncated=True, reason="max_steps")`.
- `tests/agent_loop/test_budgets.py::test_returns_truncated_result_when_max_tokens_is_exceeded` — stub returns large `usage` per step; truncation at `max_tokens`.
- `tests/agent_loop/test_budgets.py::test_returns_truncated_result_when_wall_time_deadline_is_exceeded` — fake clock; truncation at `max_wall_seconds`.
- `tests/agent_loop/test_budgets.py::test_returns_partial_text_in_truncated_result` — truncation produces a best-effort final ("Stopped after 3 steps; partial findings: ...").
- `tests/agent_loop/test_budgets.py::test_performs_budget_check_before_next_llm_call` — at most one LLM call past the budget.

LLM resilience:
- `tests/agent_loop/test_llm_retry.py::test_completes_loop_when_llm_429_is_followed_by_success` — LLM client raises 429 once, succeeds on second call; loop completes; one step recorded.
- `tests/agent_loop/test_llm_retry.py::test_returns_truncated_result_when_llm_always_returns_429` — LLM client always 429s → loop emits `AgentResult(truncated=True, reason="llm_unavailable")`.

Observability:
- `tests/agent_loop/test_tracing.py::test_emits_parent_and_child_spans_for_each_step` — using in-memory OTel exporter, one parent span `agent.<name>` with one child `agent.step` per step.
- `tests/agent_loop/test_tracing.py::test_includes_token_and_cost_attributes_on_step_spans` — each step span has `llm.tokens.prompt`, `llm.tokens.completion`, `llm.cost_usd`.

Context handoff:
- `tests/agent_loop/test_prior_context.py::test_includes_prior_messages_in_deterministic_format_when_context_is_provided` — given 2 `AgentMessage`s in `prior_context`, the LLM prompt includes them in a deterministic format.

## Implementation
- `orchestrator/app/agent_loop.py` — `AgentLoop`, `AgentBudgets`, `AgentResult`, `AgentRunError`.
- Tool invocation uses the registry + guardrails wiring from TASK-06 — `AgentLoop` does not itself implement allowlist/approval; it delegates.
- LLM client is injected (protocol from TASK-02). In tests, the stub. In production, an `OpenAILLMClient` wrapping `openai` with TASK-04's retry + breaker. The OpenAI implementation lands in this task because the agent loop is the only consumer.
- `orchestrator/app/openai_client.py` — implements `LLMClient` over the `openai` SDK. Supports function-calling (tool schemas from `Tool.input_schema.model_json_schema()`).

New deps added to `pyproject.toml` and synced with `uv sync`: `openai>=1.58`.

## Verification
```bash
uv run pytest tests/agent_loop/ -v
# all agent_loop tests pass with stub LLM, no network
OPENAI_API_KEY=$YOUR_KEY uv run pytest tests/agent_loop/ -m integration -v
# or via make:
make test-unit
OPENAI_API_KEY=$YOUR_KEY make test-integration
```

## Done when
- [ ] All Test First tests pass.
- [ ] Loop has no `time.sleep`; uses async timeouts.
- [ ] Loop never raises on a tool error — only on `AgentRunError(reason)` from infrastructure failure.
- [ ] Real-OpenAI integration test runs green when key is set; skipped otherwise.
