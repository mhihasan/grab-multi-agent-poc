# TASK-12 — Run Coordinator

**Status:** pending
**Depends on:** TASK-08, TASK-10, TASK-11
**Parallel-safe with:** none
**Estimated effort:** L

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
The in-process orchestration logic. Wires: cost gate → classifier → dispatch agents → verifier → persist. Owns the LangGraph-equivalent state machine. Captures full run record.

## Why this is its own task
Splitting Coordinator from the FastAPI app (TASK-13) keeps the business logic free of HTTP concerns, makes it unit-testable without uvicorn, and makes the FastAPI handler trivial.

## Test First
Happy path (stub LLM, stub services):
- `tests/coordinator/test_enhancement_flow.py::test_returns_enhancement_track_response_when_classifier_routes_to_enhancement` — classifier stub returns enhancement track → enhancement_agent runs → verifier runs → run persisted → response has `track="enhancement"`, single agent in `agents_used`.
- `tests/coordinator/test_investigation_flow.py::test_returns_response_with_citations_when_investigation_chain_completes` — classifier returns investigation chain → each agent runs in order → summarizer runs → verifier runs → response includes citations.

Persistence:
- `tests/coordinator/test_persistence.py::test_persists_run_record_with_all_required_fields_after_run` — after a run, sqlite row exists with `trace_id`, `usage`, `cost_usd`, `prompt_hashes`, `verifier_score`.
- `tests/coordinator/test_persistence.py::test_writes_trace_jsonl_with_events_for_all_phases` — `traces/<trace_id>.jsonl` exists with events for classify/agents/verify/persist.

Cost gate (uses TASK-06 primitives):
- `tests/coordinator/test_cost_gate.py::test_raises_budget_exceeded_without_calling_llm_when_daily_cap_is_reached` — Redis counter above cap → coordinator raises `BudgetExceeded`, no LLM calls made.
- `tests/coordinator/test_cost_gate.py::test_skips_remaining_agents_and_returns_truncated_when_per_run_budget_is_exhausted_mid_chain` — running budget exhausted mid-chain → remaining agents skipped → response has `truncated=True`, summarizer still runs with whatever it has.

Verifier integration:
- `tests/coordinator/test_verifier.py::test_sets_verifier_score_field_and_optionally_refuses_when_score_is_low` — verifier returns 0.3 → response has `verifier_score=0.3`; if `STRICT_VERIFIER=true`, response is replaced with a refusal.
- `tests/coordinator/test_verifier.py::test_continues_with_degraded_flag_when_verifier_service_is_down` — verifier service down → coordinator continues with `verifier_score=null` and `verifier_degraded=true` flag.

Failure modes:
- `tests/coordinator/test_failures.py::test_raises_upstream_unavailable_when_classifier_breaker_is_open` — classifier breaker open → coordinator raises `UpstreamUnavailable("classifier")`.
- `tests/coordinator/test_failures.py::test_returns_truncated_partial_result_when_agent_raises_run_error` — first agent raises `AgentRunError` → chain terminates, partial result returned with `truncated=true`, error logged.

Idempotency:
- `tests/coordinator/test_idempotency.py::test_returns_cached_response_without_redispatching_when_same_key_is_replayed` — first call records run; second call with same `idempotency_key` returns cached `ChatResponse` without re-dispatching agents.

Tracing:
- `tests/coordinator/test_tracing.py::test_propagates_trace_id_header_on_all_outbound_service_calls` — using a recording HTTP transport, `X-Trace-Id` header present on all outbound calls and equals the response `trace_id`.

## Implementation
- `orchestrator/app/coordinator.py` — `RunCoordinator`.
  - `async def run(req: ChatRequest) -> ChatResponse`.
  - Owns the sequence; uses dependency-injected clients for classifier/memory/verifier (so tests can stub).
- `orchestrator/app/clients/` — typed HTTP clients for classifier/memory/verifier, each wrapping `httpx.AsyncClient` with retry + breaker + bulkhead from TASK-04. Each propagates `X-Trace-Id`, `X-Run-Id`, `Authorization`.
- `orchestrator/app/store.py` — sqlite/Postgres adapter. Schema:
  ```sql
  runs(run_id, session_id, tenant_id, question, track, agents_used, final_answer,
       citations_json, verifier_score, truncated, usage_json, cost_usd,
       prompt_hashes_json, trace_id, is_reviewed, created_at)
  annotations(annotation_id, run_id, author, body, created_at)
  idempotency(key, response_json, expires_at)
  ```
  DSN-configurable; defaults to `sqlite:///./runs.db`.
- `orchestrator/app/trace_sink.py` — writes per-run `.jsonl` files under `traces/`.

New deps added to `pyproject.toml` and synced with `uv sync`: `aiosqlite>=0.20`, `sqlalchemy>=2.0`, `httpx>=0.28`.

## Verification
```bash
make test-unit
```

## Done when
- [ ] All Test First tests pass.
- [ ] Coordinator does not import FastAPI; pure logic.
- [ ] Every outbound HTTP call uses the same client base class (retry/breaker/bulkhead/trace-header injection are not re-implemented per client).
- [ ] sqlite schema migration runs idempotently at startup.
