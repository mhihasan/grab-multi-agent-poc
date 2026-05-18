# TASK-04 — Reliability primitives

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-03, TASK-05, TASK-06
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
Reusable primitives for retries, circuit breakers, timeouts, idempotency, bulkheads, and graceful-degradation wrappers. Every HTTP call and LLM call in the system will use these.

## Why this is its own task
These are pure infra — testable with fake clocks and fake clients, no external deps beyond Redis (for idempotency). Building them in isolation prevents the temptation to inline retry/breaker logic at call sites later.

## Test First
Retry:
- `tests/reliability/test_retry.py::test_returns_value_when_transient_failures_are_followed_by_success` — function that fails twice with 429 then returns; assert called 3x and returns the value.
- `tests/reliability/test_retry.py::test_raises_immediately_when_error_is_not_retryable` — function raising 400; assert called once, raises.
- `tests/reliability/test_retry.py::test_stops_retrying_after_max_attempts_are_exhausted` — always-failing function; assert called exactly `max_attempts` times.
- `tests/reliability/test_retry.py::test_applies_jitter_when_computing_backoff_delay` — with seeded RNG, observed delays differ from pure exponential by jitter factor.

Circuit breaker:
- `tests/reliability/test_breaker.py::test_passes_calls_through_when_breaker_is_closed` — under threshold, all calls reach the wrapped fn.
- `tests/reliability/test_breaker.py::test_raises_breaker_open_when_failure_threshold_is_exceeded` — N consecutive failures → breaker open; next call raises `BreakerOpen` without invoking fn.
- `tests/reliability/test_breaker.py::test_transitions_to_closed_when_probe_succeeds_after_cooldown` — fake clock past cooldown; first call attempted; success → closed, failure → open again.

Timeouts:
- `tests/reliability/test_timeouts.py::test_raises_timeout_error_when_deadline_is_exceeded` — wrap an `asyncio.sleep(10)` with 0.1s timeout → `TimeoutError`.
- `tests/reliability/test_timeouts.py::test_includes_trace_id_in_log_event_when_timeout_fires` — when timeout fires, the emitted log event includes `trace_id` from the active TraceContext.

Idempotency:
- `tests/reliability/test_idempotency.py::test_executes_handler_when_key_is_seen_for_first_time` — key not seen → handler runs, response cached.
- `tests/reliability/test_idempotency.py::test_returns_cached_response_when_same_key_is_replayed_within_ttl` — same key within TTL → handler NOT called, cached response returned.
- `tests/reliability/test_idempotency.py::test_returns_separate_responses_when_different_keys_are_used` — two keys, two separate cached responses.
- `tests/reliability/test_idempotency.py::test_re_executes_handler_when_ttl_has_expired` — fake-clock past TTL → handler called again.
- `tests/reliability/test_idempotency.py::test_executes_handler_once_when_concurrent_calls_share_key` — two concurrent calls, same key → second waits; both get same response; handler runs once.

Bulkhead:
- `tests/reliability/test_bulkhead.py::test_limits_concurrent_calls_to_semaphore_size` — semaphore size 2; 5 concurrent calls; assert at most 2 in flight at any time.
- `tests/reliability/test_bulkhead.py::test_raises_bulkhead_full_when_pending_queue_is_exhausted` — with `max_pending=0`, third concurrent call raises `BulkheadFull`.

Graceful degradation:
- `tests/reliability/test_degrade.py::test_returns_fallback_and_logs_degraded_flag_when_inner_raises` — wrapped function raises → returns provided fallback, sets `degraded=True` on emitted log.

## Implementation
- `orchestrator/app/reliability/retry.py` — uses `tenacity`. Decorator `@retry_transient(max_attempts=3, base=0.2, max=2.0)`. Retry only on `RetryableError` (a marker class) or HTTP 429/5xx.
- `orchestrator/app/reliability/breaker.py` — `CircuitBreaker(name, failure_threshold=5, cooldown_seconds=30, half_open_probes=1)`. Async-friendly. Emits state-change spans to TraceBus.
- `orchestrator/app/reliability/timeouts.py` — `with_deadline(coro, seconds)`; on timeout emits a log event including current `trace_id`.
- `orchestrator/app/reliability/idempotency.py` — `IdempotencyCache(backend)`. Backend protocol with two impls: `InMemoryBackend` (for tests) and `RedisBackend` (real). `RedisBackend` uses `SET NX EX` for the lock and a second key for the cached response.
- `orchestrator/app/reliability/bulkhead.py` — `Bulkhead(name, max_concurrent, max_pending=0)`. `async with bulkhead: ...`.
- `orchestrator/app/reliability/degrade.py` — `degraded_call(coro, fallback, *, on_error=Exception)`.

New deps added to `pyproject.toml` and synced with `uv sync`: `tenacity>=9.0`, `redis>=5.1`. Dev/test group adds `testcontainers[redis]>=4.8`.

The `RedisBackend` test uses `testcontainers[redis]` and is marked `@pytest.mark.infra`.

## Verification
```bash
uv run pytest tests/reliability/ -m "not infra" -v   # in-memory backend tests pass
uv run pytest tests/reliability/ -m infra -v          # RedisBackend test (testcontainer)
# or via make:
make test-unit
make test-infra
```

## Done when
- [ ] All Test First tests pass.
- [ ] Every primitive emits at least one structured event on the TraceBus.
- [ ] No primitive imports a real downstream client; all are generic wrappers.
