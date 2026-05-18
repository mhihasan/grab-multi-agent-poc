# TASK-13 — Orchestrator FastAPI app

**Status:** pending
**Depends on:** TASK-12, TASK-06
**Parallel-safe with:** none
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
The HTTP front door. Middleware chain (auth → idempotency → trace → input guardrails → rate limit). Routes for `/chat`, `/chat/stream`, `/runs/{id}`, `/runs/{id}/annotate`, `/admin/costs`, `/health`, `/metrics`.

## Why this is its own task
HTTP, middleware, SSE, and admin endpoints don't belong in the coordinator's pure logic. Splitting them keeps both testable.

## Test First
Middleware chain order:
- `tests/orchestrator/test_middleware.py::test_returns_401_before_evaluating_injection_when_token_is_missing` — request with missing token + injection payload → 401 (auth fires first, injection never evaluated). Confirms order.
- `tests/orchestrator/test_middleware.py::test_includes_trace_id_header_on_every_response` — every response includes `X-Trace-Id` header.
- `tests/orchestrator/test_middleware.py::test_returns_cached_response_without_hitting_coordinator_when_idempotency_key_is_replayed` — same `Idempotency-Key` twice → second is cached response, second never hits coordinator.

Routes:
- `tests/orchestrator/test_chat.py::test_returns_valid_response_shape_when_chat_request_is_valid` — full ASGI test, stubbed coordinator, response shape valid.
- `tests/orchestrator/test_chat.py::test_returns_400_guardrail_blocked_when_input_contains_injection` — known injection sample → 400 `GUARDRAIL_BLOCKED`.
- `tests/orchestrator/test_chat.py::test_returns_400_when_question_exceeds_length_limit` — 5000-char question → 400.
- `tests/orchestrator/test_chat.py::test_returns_429_when_daily_budget_is_exhausted` — daily budget exhausted → 429.
- `tests/orchestrator/test_chat_stream.py::test_yields_sse_events_in_expected_order_for_full_run` — SSE response yields events in order: `started`, `classify_done`, `agent_started`, `agent_step`, `agent_done`, `verify_done`, `complete`.

Annotation API:
- `tests/orchestrator/test_annotations.py::test_persists_annotation_row_when_existing_run_is_annotated` — annotate an existing run → row in `annotations` table.
- `tests/orchestrator/test_annotations.py::test_flips_is_reviewed_flag_when_first_annotation_is_added` — first annotation flips `is_reviewed=true`.
- `tests/orchestrator/test_annotations.py::test_returns_404_when_annotated_run_does_not_exist`.

Admin:
- `tests/orchestrator/test_admin.py::test_returns_summed_cost_per_tenant_when_costs_endpoint_is_queried` — three runs persisted → `/admin/costs` returns summed `cost_usd` per tenant.
- `tests/orchestrator/test_admin.py::test_returns_403_when_admin_endpoint_is_called_with_non_admin_token` — non-admin token → 403.

Health:
- `tests/orchestrator/test_health.py::test_returns_per_downstream_breaker_states_when_health_is_checked` — health JSON includes per-downstream breaker state.

## Implementation
- `orchestrator/app/main.py` — FastAPI app.
- `orchestrator/app/middleware/` — `AuthMiddleware`, `IdempotencyMiddleware`, `TraceMiddleware`, `InputGuardrailMiddleware`, `RateLimitMiddleware`. Order pinned in `main.py`.
- `orchestrator/app/routes/`
  - `chat.py` — `POST /chat`, `POST /chat/stream` (SSE via `EventSourceResponse` from `sse-starlette`).
  - `runs.py` — `GET /runs/{id}`, `POST /runs/{id}/annotate`.
  - `admin.py` — `GET /admin/costs`.
  - `health.py` — `/health`, mounts Prometheus `/metrics`.
- `orchestrator/Dockerfile` — uses `ghcr.io/astral-sh/uv:python3.12-bookworm-slim`; copies entire `orchestrator/` package; runs `uv sync --no-dev`.
- `orchestrator/pyproject.toml` — `fastapi>=0.115`, `uvicorn>=0.34`, `sse-starlette>=2.1`, `httpx>=0.28`, `aiosqlite>=0.20`, `sqlalchemy>=2.0`, plus shared deps.

Auth: two roles via separate bearer tokens (`ORCHESTRATOR_API_KEY`, `ORCHESTRATOR_ADMIN_KEY`).

## Verification
```bash
make test-unit       # all middleware/route tests pass
docker compose up
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer dev" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"question":"why is bookings empty?"}'
```

## Done when
- [ ] All Test First tests pass.
- [ ] Middleware order is asserted by a test.
- [ ] SSE response is well-formed (each event has `event:`, `data:`, blank line).
- [ ] `/metrics` is reachable and contains all required series.
