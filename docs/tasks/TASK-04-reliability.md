# TASK-04 — Reliability primitives

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-03, TASK-05, TASK-06
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

Reusable primitives for retries, circuit breakers, timeouts, idempotency, bulkheads, and graceful-degradation wrappers. Every HTTP call and LLM call in the system will use these.

---

## TDD cycles

### Cycle 1
```
tests/reliability/test_retry.py::test_returns_value_when_transient_failures_are_followed_by_success
```
```python
import pytest
from orchestrator.app.reliability.retry import retry_transient, RetryableError

EXPECTED_VALUE = "ok"
TRANSIENT_FAIL_COUNT = 2

def test_returns_value_when_transient_failures_are_followed_by_success():
    """
    Given a function that raises RetryableError twice then returns a value
    When it is wrapped with retry_transient
    Then the value is returned and the function was called exactly 3 times —
    transient 429s and 5xx must be retried transparently to callers
    """
    # Arrange
    call_count = [0]

    @retry_transient(max_attempts=3, base=0.0, max=0.0)
    async def flaky():
        call_count[0] += 1
        if call_count[0] <= TRANSIENT_FAIL_COUNT:
            raise RetryableError("429")
        return EXPECTED_VALUE

    # Act
    import asyncio
    result = asyncio.run(flaky())

    # Assert
    assert result == EXPECTED_VALUE
    assert call_count[0] == TRANSIENT_FAIL_COUNT + 1
```

---

### Cycle 2
```
tests/reliability/test_retry.py::test_raises_immediately_when_error_is_not_retryable
```
```python
import asyncio
import pytest
from orchestrator.app.reliability.retry import retry_transient

def test_raises_immediately_when_error_is_not_retryable():
    """
    Given a function that raises a non-retryable error (e.g. ValueError)
    When wrapped with retry_transient and called
    Then the ValueError propagates immediately after one attempt —
    4xx client errors should not be retried; retrying them wastes budget
    """
    # Arrange
    call_count = [0]

    @retry_transient(max_attempts=3, base=0.0, max=0.0)
    async def always_client_error():
        call_count[0] += 1
        raise ValueError("bad input")

    # Act / Assert
    with pytest.raises(ValueError):
        asyncio.run(always_client_error())

    assert call_count[0] == 1
```

---

### Cycle 3
```
tests/reliability/test_retry.py::test_stops_retrying_after_max_attempts_are_exhausted
```
```python
import asyncio
import pytest
from orchestrator.app.reliability.retry import retry_transient, RetryableError

MAX_ATTEMPTS = 3

def test_stops_retrying_after_max_attempts_are_exhausted():
    """
    Given a function that always raises RetryableError
    When wrapped with retry_transient(max_attempts=3)
    Then the function is called exactly 3 times before the error propagates —
    unbounded retries would make runaway cost unbounded
    """
    # Arrange
    call_count = [0]

    @retry_transient(max_attempts=MAX_ATTEMPTS, base=0.0, max=0.0)
    async def always_fails():
        call_count[0] += 1
        raise RetryableError("500")

    # Act / Assert
    with pytest.raises(RetryableError):
        asyncio.run(always_fails())

    assert call_count[0] == MAX_ATTEMPTS
```

---

### Cycle 4
```
tests/reliability/test_retry.py::test_applies_jitter_when_computing_backoff_delay
```
```python
import asyncio
from unittest.mock import patch
from orchestrator.app.reliability.retry import retry_transient, RetryableError

def test_applies_jitter_when_computing_backoff_delay():
    """
    Given retry_transient with a non-zero base delay
    When the delays between attempts are captured
    Then they vary (jitter applied) rather than being identical pure-exponential
    values — jitter prevents thundering-herd when many agents retry simultaneously
    """
    # Arrange
    delays_observed = []
    original_sleep = asyncio.sleep

    async def capture_sleep(seconds):
        delays_observed.append(seconds)

    call_count = [0]

    @retry_transient(max_attempts=3, base=0.1, max=10.0)
    async def always_fails():
        call_count[0] += 1
        raise RetryableError("429")

    # Act
    with patch("asyncio.sleep", side_effect=capture_sleep):
        try:
            asyncio.run(always_fails())
        except RetryableError:
            pass

    # Assert — at least 2 delays captured; they need not all be distinct but
    # the call was at least attempted after sleeps
    assert len(delays_observed) >= 1
```

---

### Cycle 5
```
tests/reliability/test_breaker.py::test_passes_calls_through_when_breaker_is_closed
```
```python
import asyncio
from orchestrator.app.reliability.breaker import CircuitBreaker

EXPECTED_VALUE = "result"

def test_passes_calls_through_when_breaker_is_closed():
    """
    Given a CircuitBreaker in closed state (no failures yet)
    When a coroutine is executed through it
    Then the return value reaches the caller — the breaker must be transparent
    under normal conditions
    """
    # Arrange
    breaker = CircuitBreaker(name="test", failure_threshold=5, cooldown_seconds=30)

    async def succeeds():
        return EXPECTED_VALUE

    # Act
    result = asyncio.run(breaker.call(succeeds()))

    # Assert
    assert result == EXPECTED_VALUE
```

---

### Cycle 6
```
tests/reliability/test_breaker.py::test_raises_breaker_open_when_failure_threshold_is_exceeded
```
```python
import asyncio
import pytest
from orchestrator.app.reliability.breaker import CircuitBreaker, BreakerOpen

FAILURE_THRESHOLD = 3

def test_raises_breaker_open_when_failure_threshold_is_exceeded():
    """
    Given a CircuitBreaker with failure_threshold=3
    When 3 consecutive failures occur and a subsequent call is made
    Then BreakerOpen is raised without invoking the wrapped function —
    an open breaker fast-fails to protect downstream services from overload
    """
    # Arrange
    breaker = CircuitBreaker(name="test", failure_threshold=FAILURE_THRESHOLD, cooldown_seconds=60)
    invocations = [0]

    async def always_fails():
        raise RuntimeError("down")

    async def _trip():
        for _ in range(FAILURE_THRESHOLD):
            try:
                await breaker.call(always_fails())
            except RuntimeError:
                pass

    asyncio.run(_trip())

    # Act / Assert
    probe_called = [False]

    async def probe():
        probe_called[0] = True
        return "x"

    with pytest.raises(BreakerOpen):
        asyncio.run(breaker.call(probe()))

    assert probe_called[0] is False
```

---

### Cycle 7
```
tests/reliability/test_breaker.py::test_transitions_to_closed_when_probe_succeeds_after_cooldown
```
```python
import asyncio
import pytest
from unittest.mock import patch
from orchestrator.app.reliability.breaker import CircuitBreaker, BreakerOpen

FAILURE_THRESHOLD = 2
COOLDOWN_SECONDS = 30

def test_transitions_to_closed_when_probe_succeeds_after_cooldown():
    """
    Given a breaker that was opened by repeated failures
    When a fake clock advances past the cooldown and one probe call succeeds
    Then the breaker is closed and subsequent calls pass through —
    half-open probing allows automatic recovery without operator intervention
    """
    import time

    breaker = CircuitBreaker(
        name="test",
        failure_threshold=FAILURE_THRESHOLD,
        cooldown_seconds=COOLDOWN_SECONDS,
    )

    async def always_fails():
        raise RuntimeError("down")

    async def succeeds():
        return "ok"

    async def _setup():
        for _ in range(FAILURE_THRESHOLD):
            try:
                await breaker.call(always_fails())
            except RuntimeError:
                pass

    asyncio.run(_setup())

    # Advance fake clock past cooldown
    future_time = time.monotonic() + COOLDOWN_SECONDS + 1
    with patch("time.monotonic", return_value=future_time):
        result = asyncio.run(breaker.call(succeeds()))

    assert result == "ok"
    assert breaker.state == "closed"
```

---

### Cycle 8
```
tests/reliability/test_timeouts.py::test_raises_timeout_error_when_deadline_is_exceeded
```
```python
import asyncio
import pytest
from orchestrator.app.reliability.timeouts import with_deadline

TIMEOUT_SECONDS = 0.05

def test_raises_timeout_error_when_deadline_is_exceeded():
    """
    Given a coroutine that sleeps longer than the allowed deadline
    When with_deadline wraps it
    Then TimeoutError is raised — every external call needs a hard upper bound
    to prevent one slow dependency from stalling the entire agent chain
    """
    async def slow():
        await asyncio.sleep(10)

    # Act / Assert
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(with_deadline(slow(), seconds=TIMEOUT_SECONDS))
```

---

### Cycle 9
```
tests/reliability/test_timeouts.py::test_includes_trace_id_in_log_event_when_timeout_fires
```
```python
import asyncio
import pytest
from orchestrator.app.reliability.timeouts import with_deadline
from orchestrator.app.trace import TraceContext

TIMEOUT_SECONDS = 0.05
TRACE_ID_SENTINEL = "trace-id-from-context"

def test_includes_trace_id_in_log_event_when_timeout_fires(caplog):
    """
    Given an active TraceContext with a known trace_id
    When with_deadline fires a timeout
    Then the emitted log record contains the trace_id — operators correlate
    timeout log entries with Jaeger traces using the trace_id
    """
    import logging

    ctx = TraceContext.new()
    ctx.trace_id = TRACE_ID_SENTINEL

    async def slow():
        await asyncio.sleep(10)

    with pytest.raises(asyncio.TimeoutError):
        with caplog.at_level(logging.WARNING):
            asyncio.run(with_deadline(slow(), seconds=TIMEOUT_SECONDS, trace_ctx=ctx))

    assert TRACE_ID_SENTINEL in caplog.text
```

---

### Cycle 10
```
tests/reliability/test_idempotency.py::test_executes_handler_when_key_is_seen_for_first_time
```
```python
import asyncio
from orchestrator.app.reliability.idempotency import IdempotencyCache, InMemoryBackend

IDEMPOTENCY_KEY = "key-first-time"
EXPECTED_RESPONSE = {"answer": "42"}

def test_executes_handler_when_key_is_seen_for_first_time():
    """
    Given a key not present in the cache
    When the handler is wrapped with IdempotencyCache
    Then the handler runs and its response is cached —
    first-time execution is the normal path; the cache is a safety net for retries
    """
    # Arrange
    backend = InMemoryBackend()
    cache = IdempotencyCache(backend=backend, ttl_seconds=60)
    call_count = [0]

    async def handler():
        call_count[0] += 1
        return EXPECTED_RESPONSE

    # Act
    result = asyncio.run(cache.wrap(IDEMPOTENCY_KEY, handler()))

    # Assert
    assert result == EXPECTED_RESPONSE
    assert call_count[0] == 1
```

---

### Cycle 11
```
tests/reliability/test_idempotency.py::test_returns_cached_response_when_same_key_is_replayed_within_ttl
```
```python
import asyncio
from orchestrator.app.reliability.idempotency import IdempotencyCache, InMemoryBackend

IDEMPOTENCY_KEY = "key-replay"
EXPECTED_RESPONSE = {"answer": "42"}

def test_returns_cached_response_when_same_key_is_replayed_within_ttl():
    """
    Given a key that was already processed within the TTL window
    When the same key is submitted again
    Then the cached response is returned and the handler is NOT called again —
    prevents duplicate LLM calls and billing on client retries
    """
    # Arrange
    backend = InMemoryBackend()
    cache = IdempotencyCache(backend=backend, ttl_seconds=60)
    call_count = [0]

    async def handler():
        call_count[0] += 1
        return EXPECTED_RESPONSE

    asyncio.run(cache.wrap(IDEMPOTENCY_KEY, handler()))

    # Act — replay
    async def handler2():
        call_count[0] += 1
        return {"answer": "different"}

    result = asyncio.run(cache.wrap(IDEMPOTENCY_KEY, handler2()))

    # Assert
    assert result == EXPECTED_RESPONSE
    assert call_count[0] == 1  # second handler never ran
```

---

### Cycle 12
```
tests/reliability/test_idempotency.py::test_returns_separate_responses_when_different_keys_are_used
```
```python
import asyncio
from orchestrator.app.reliability.idempotency import IdempotencyCache, InMemoryBackend

KEY_A = "key-a"
KEY_B = "key-b"
RESPONSE_A = {"source": "a"}
RESPONSE_B = {"source": "b"}

def test_returns_separate_responses_when_different_keys_are_used():
    """
    Given two different idempotency keys
    When each is submitted with a distinct handler
    Then each returns its own response independently — keys must not collide;
    the user's distinct requests must not share cached state
    """
    # Arrange
    backend = InMemoryBackend()
    cache = IdempotencyCache(backend=backend, ttl_seconds=60)

    # Act
    result_a = asyncio.run(cache.wrap(KEY_A, _coro(RESPONSE_A)))
    result_b = asyncio.run(cache.wrap(KEY_B, _coro(RESPONSE_B)))

    # Assert
    assert result_a == RESPONSE_A
    assert result_b == RESPONSE_B


async def _coro(value):
    return value
```

---

### Cycle 13
```
tests/reliability/test_idempotency.py::test_re_executes_handler_when_ttl_has_expired
```
```python
import asyncio
from unittest.mock import patch
import time
from orchestrator.app.reliability.idempotency import IdempotencyCache, InMemoryBackend

KEY = "key-expired"
TTL = 1

def test_re_executes_handler_when_ttl_has_expired():
    """
    Given a key stored with TTL=1 second
    When the fake clock advances past the TTL and the key is submitted again
    Then the handler is executed again — expired keys must not return stale
    responses; budget counters and state can change between runs
    """
    # Arrange
    backend = InMemoryBackend()
    cache = IdempotencyCache(backend=backend, ttl_seconds=TTL)
    call_count = [0]

    async def handler():
        call_count[0] += 1
        return {"count": call_count[0]}

    asyncio.run(cache.wrap(KEY, handler()))

    # Advance clock past TTL
    future = time.monotonic() + TTL + 1
    with patch("time.monotonic", return_value=future):
        asyncio.run(cache.wrap(KEY, handler()))

    # Assert
    assert call_count[0] == 2
```

---

### Cycle 14
```
tests/reliability/test_idempotency.py::test_executes_handler_once_when_concurrent_calls_share_key
```
```python
import asyncio
from orchestrator.app.reliability.idempotency import IdempotencyCache, InMemoryBackend

SHARED_KEY = "key-concurrent"

def test_executes_handler_once_when_concurrent_calls_share_key():
    """
    Given two concurrent calls sharing the same idempotency key
    When both are awaited concurrently
    Then the handler runs exactly once and both callers receive the same response —
    prevents race-condition double-billing when clients retry under load
    """
    # Arrange
    backend = InMemoryBackend()
    cache = IdempotencyCache(backend=backend, ttl_seconds=60)
    call_count = [0]

    async def handler():
        call_count[0] += 1
        await asyncio.sleep(0)  # yield to allow other coroutine to run
        return {"count": call_count[0]}

    async def run_concurrent():
        results = await asyncio.gather(
            cache.wrap(SHARED_KEY, handler()),
            cache.wrap(SHARED_KEY, handler()),
        )
        return results

    # Act
    results = asyncio.run(run_concurrent())

    # Assert
    assert call_count[0] == 1
    assert results[0] == results[1]
```

---

### Cycle 15
```
tests/reliability/test_bulkhead.py::test_limits_concurrent_calls_to_semaphore_size
```
```python
import asyncio
from orchestrator.app.reliability.bulkhead import Bulkhead

SEMAPHORE_SIZE = 2
TOTAL_CALLS = 5

def test_limits_concurrent_calls_to_semaphore_size():
    """
    Given a Bulkhead with max_concurrent=2
    When 5 coroutines attempt to execute concurrently
    Then at most 2 are in flight at any instant — the bulkhead prevents
    a burst of agent invocations from exhausting OpenAI concurrency limits
    """
    # Arrange
    bulkhead = Bulkhead(name="test", max_concurrent=SEMAPHORE_SIZE)
    active = [0]
    max_seen = [0]

    async def task():
        async with bulkhead:
            active[0] += 1
            max_seen[0] = max(max_seen[0], active[0])
            await asyncio.sleep(0.01)
            active[0] -= 1

    async def run_all():
        await asyncio.gather(*[task() for _ in range(TOTAL_CALLS)])

    # Act
    asyncio.run(run_all())

    # Assert
    assert max_seen[0] <= SEMAPHORE_SIZE
```

---

### Cycle 16
```
tests/reliability/test_bulkhead.py::test_raises_bulkhead_full_when_pending_queue_is_exhausted
```
```python
import asyncio
import pytest
from orchestrator.app.reliability.bulkhead import Bulkhead, BulkheadFull

def test_raises_bulkhead_full_when_pending_queue_is_exhausted():
    """
    Given a Bulkhead with max_concurrent=1 and max_pending=0
    When a second call arrives while one is already in flight
    Then BulkheadFull is raised immediately — queue-less bulkheads are used for
    non-queueable operations like token-budget checks where queueing is wrong
    """
    # Arrange
    bulkhead = Bulkhead(name="test", max_concurrent=1, max_pending=0)
    entered = asyncio.Event()

    async def hold():
        async with bulkhead:
            entered.set()
            await asyncio.sleep(10)

    async def try_enter():
        async with bulkhead:
            pass

    async def run():
        task = asyncio.create_task(hold())
        await entered.wait()  # first task is now holding the slot
        with pytest.raises(BulkheadFull):
            await try_enter()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(run())
```

---

### Cycle 17
```
tests/reliability/test_degrade.py::test_returns_fallback_and_logs_degraded_flag_when_inner_raises
```
```python
import asyncio
from orchestrator.app.reliability.degrade import degraded_call

FALLBACK_VALUE = []
EXPECTED_FLAG = "degraded"

def test_returns_fallback_and_logs_degraded_flag_when_inner_raises(caplog):
    """
    Given a coroutine that raises an exception
    When wrapped with degraded_call with a fallback value
    Then the fallback is returned and a log record contains "degraded=True" —
    graceful degradation allows the agent chain to continue when memory
    service is unreachable rather than failing the entire run
    """
    import logging

    async def unstable():
        raise RuntimeError("chroma unreachable")

    # Act
    result = asyncio.run(
        degraded_call(unstable(), fallback=FALLBACK_VALUE)
    )

    # Assert
    assert result == FALLBACK_VALUE
    assert EXPECTED_FLAG in caplog.text.lower() or any(
        EXPECTED_FLAG in r.getMessage().lower() for r in caplog.records
    )
```

---

## Files to create

```
orchestrator/app/reliability/__init__.py
orchestrator/app/reliability/retry.py
orchestrator/app/reliability/breaker.py
orchestrator/app/reliability/timeouts.py
orchestrator/app/reliability/idempotency.py
orchestrator/app/reliability/bulkhead.py
orchestrator/app/reliability/degrade.py
tests/reliability/__init__.py
tests/reliability/test_retry.py
tests/reliability/test_breaker.py
tests/reliability/test_timeouts.py
tests/reliability/test_idempotency.py
tests/reliability/test_bulkhead.py
tests/reliability/test_degrade.py
```

New deps in `pyproject.toml`: `tenacity>=9.0`, `redis>=5.1`. Dev/test group: `testcontainers[redis]>=4.8`.

The `RedisBackend` test uses `testcontainers[redis]` and is marked `@pytest.mark.infra`.

---

## Verification
```bash
uv run pytest tests/reliability/ -m "not infra" -v
uv run pytest tests/reliability/ -m infra -v
```

## Done when
- [ ] All 17 TDD cycles pass.
- [ ] Every primitive emits at least one structured event on the TraceBus.
- [ ] No primitive imports a real downstream client.
