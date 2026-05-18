# TASK-06 — Guardrail primitives

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-03, TASK-04, TASK-05
**Estimated effort:** L

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
Implement the four guardrail categories as composable primitives. Wired into the orchestrator request path (TASK-13) and the AgentLoop (TASK-07).

## Why this is its own task
Guardrails are the difference between "demo" and "production-grade". They are also adversarial-test magnets. Keeping them isolated forces clean test fixtures.

## Test First
Input:
- `tests/guardrails/test_input_length.py::test_returns_guardrail_blocked_when_input_exceeds_length_limit` — 5000-char input → `GuardrailBlocked(category="length")`.
- `tests/guardrails/test_input_injection.py::test_returns_blocked_for_each_known_injection_pattern` — for each of 8 injection samples in `fixtures/injection_samples.json`, assert blocked with `category="injection"`.
- `tests/guardrails/test_input_injection.py::test_passes_through_when_question_is_benign` — normal user question is not blocked.
- `tests/guardrails/test_input_injection.py::test_logs_pattern_name_not_raw_input_when_injection_is_blocked` — the log event includes pattern name, not the input text.
- `tests/guardrails/test_input_pii.py::test_redacts_email_in_log_output_while_preserving_original_in_request` — `"my email is foo@bar.com"` → `redacted_text` has `[email]`; `original_text` is preserved in the request object for processing but not for logging.
- `tests/guardrails/test_input_pii.py::test_redacts_common_phone_number_formats` — common phone formats.
- `tests/guardrails/test_input_pii.py::test_halts_chain_at_first_failure_when_length_guard_blocks` — length → injection → PII; if length fails, injection check not run.

Tool:
- `tests/guardrails/test_tool_allowlist.py::test_returns_error_observation_when_tool_is_not_in_allowlist` — agent with allowlist `[a]`, tool call for `b` → returns error observation, no exception, logged.
- `tests/guardrails/test_tool_allowlist.py::test_executes_tool_when_tool_is_in_allowlist` — same agent, tool call for `a` → executes.
- `tests/guardrails/test_tool_arg_validation.py::test_logs_tool_arg_invalid_event_when_args_fail_schema` — already covered partially in TASK-03; here assert the guardrail layer also logs it as `tool_arg_invalid`.
- `tests/guardrails/test_tool_approval.py::test_executes_without_gate_when_tool_risk_is_safe` — risk=safe → executes without prompt.
- `tests/guardrails/test_tool_approval.py::test_returns_requires_approval_error_when_dangerous_tool_has_no_approver` — risk=dangerous + no approver configured → returns error observation `requires_approval`.
- `tests/guardrails/test_tool_approval.py::test_executes_dangerous_tool_when_auto_approver_is_configured` — risk=dangerous + `AutoApprover()` → executes.
- `tests/guardrails/test_tool_approval.py::test_approves_or_denies_dangerous_tool_based_on_cli_input` — uses a fake stdin/stdout; `y\n` → approved, `n\n` → denied.
- `tests/guardrails/test_tool_rate_limit.py::test_returns_rate_limited_error_when_token_bucket_is_exhausted` — 21 calls to a tool capped at 20/min → 21st returns `ToolResult(ok=False, error="rate_limited")`.

Output:
- `tests/guardrails/test_output_citation.py::test_passes_when_every_claim_is_backed_by_agent_output` — summarizer output with citations matching agent traces → valid.
- `tests/guardrails/test_output_citation.py::test_returns_blocked_when_claim_is_absent_from_agent_outputs` — claim that appears nowhere in agent outputs → `GuardrailBlocked(category="uncited")`.
- `tests/guardrails/test_output_schema.py::test_accepts_well_formed_enhancement_output` — well-formed `EnhancementOutput` JSON → ok.
- `tests/guardrails/test_output_schema.py::test_returns_retry_requested_when_enhancement_output_is_invalid` — invalid → guardrail returns `RetryRequested`.
- `tests/guardrails/test_output_pii.py::test_redacts_pii_in_final_answer_before_response_and_storage` — final answer containing email → redacted in response and in stored row.

Cost:
- `tests/guardrails/test_cost_per_run.py::test_returns_truncated_partial_result_when_per_run_token_cap_is_exceeded` — run that exceeds `max_tokens_per_run` → returns partial result with `truncated=True`, no exception.
- `tests/guardrails/test_cost_daily.py::test_raises_budget_exceeded_when_daily_tenant_cap_is_reached` — Redis counter pre-set above cap → new run raises `BudgetExceeded` mapped to 429.
- `tests/guardrails/test_cost_daily.py::test_increments_daily_counter_after_successful_run` — successful run increments today's tenant counter.
- `tests/guardrails/test_cost_breaker.py::test_returns_503_error_when_openai_circuit_breaker_trips` — wrap an OpenAI client whose error rate is 60% over 30s → breaker opens → subsequent calls return 503-shaped error.

## Implementation
- `orchestrator/app/guardrails/__init__.py` — `GuardrailChain`, `GuardrailResult`, `GuardrailBlocked`.
- `orchestrator/app/guardrails/input.py` — `LengthGuard`, `InjectionGuard` (pattern list in `injection_patterns.py`), `PIIRedactor` (uses TASK-05's redactor module — single source of truth).
- `orchestrator/app/guardrails/tool.py` — `Allowlist`, `ArgValidator` (wraps Pydantic), `ApprovalGate` (with `AutoApprover`, `CLIApprover`, `DenyAllApprover`), `ToolRateLimiter` (token bucket per `(tool, session)`).
- `orchestrator/app/guardrails/output.py` — `CitationValidator`, `SchemaValidator` (per-agent output schema map), `OutputPIIRedactor`.
- `orchestrator/app/guardrails/cost.py` — `PerRunBudget`, `DailyBudget` (Redis-backed counter), `OpenAIBreaker` (wraps `CircuitBreaker` from TASK-04 with OpenAI-specific predicates).
- `orchestrator/app/guardrails/fixtures/` — `injection_samples.json` (≥ 8 known prompt-injection samples), `pii_samples.json`.

## Verification
```bash
make test-unit       # all guardrail tests pass
make test-infra      # Redis-backed daily-budget test passes via testcontainer
```

## Done when
- [ ] All Test First tests pass.
- [ ] PII redactor is shared between input guard and output guard (single module).
- [ ] Approval gate is *the same code path* for auto/CLI/policy — only the approver implementation differs.
- [ ] Daily budget counter uses Redis with per-day keys.
