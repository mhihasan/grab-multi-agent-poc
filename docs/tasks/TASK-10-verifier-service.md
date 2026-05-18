# TASK-10 — Verifier service

**Status:** pending
**Depends on:** TASK-02, TASK-04, TASK-05
**Parallel-safe with:** TASK-07, TASK-08, TASK-09
**Estimated effort:** S
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

LLM-as-judge that scores summarizer output against agent traces. Catches hallucinated claims that slipped past structural `cite_agent` checks.

---

## TDD cycles

### Cycle 1
```
tests/services/verifier/test_scoring.py::test_passes_through_high_score_when_summary_is_well_cited
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_OK = 200
HIGH_SCORE_THRESHOLD = 0.7

@pytest.mark.asyncio
async def test_passes_through_high_score_when_summary_is_well_cited(high_score_stub_app):
    """
    Given a stub LLM returning score=0.9 with no issues
    When POST /verify is called
    Then 200 is returned with verifier_score >= 0.7 and an empty issues list —
    well-cited summaries must pass through without rejection
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=high_score_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={
                "question": "why empty?",
                "agent_traces": {"data_agent": "rows=0"},
                "summarizer_output": "The table has 0 rows.",
            },
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_OK
    body = response.json()
    assert body["score"] >= HIGH_SCORE_THRESHOLD
    assert body["issues"] == []
```

---

### Cycle 2
```
tests/services/verifier/test_scoring.py::test_carries_issues_list_when_judge_returns_low_score
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
LOW_SCORE = 0.3
EXPECTED_ISSUE = "claim X not supported"

@pytest.mark.asyncio
async def test_carries_issues_list_when_judge_returns_low_score(low_score_stub_app):
    """
    Given a stub LLM returning score=0.3 with a named issue
    When POST /verify is called
    Then the response carries that score and the issue in the issues list —
    coordinators use the issues list to attach a warning to low-scoring responses
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=low_score_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={
                "question": "test",
                "agent_traces": {},
                "summarizer_output": "fabricated claim",
            },
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body["score"] == pytest.approx(LOW_SCORE, rel=1e-2)
    assert EXPECTED_ISSUE in body["issues"]
```

---

### Cycle 3
```
tests/services/verifier/test_scoring.py::test_clamps_score_to_one_when_judge_returns_value_above_unit_interval
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
SCORE_ABOVE_ONE = 1.5
EXPECTED_CLAMPED = 1.0

@pytest.mark.asyncio
async def test_clamps_score_to_one_when_judge_returns_value_above_unit_interval(above_one_stub_app):
    """
    Given a stub LLM returning score=1.5 (outside valid range)
    When POST /verify is called
    Then the response score is exactly 1.0 — scores outside [0,1] would break
    any downstream comparison; clamping ensures a safe invariant
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=above_one_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={"question": "x", "agent_traces": {}, "summarizer_output": "y"},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    assert response.json()["score"] == pytest.approx(EXPECTED_CLAMPED)
```

---

### Cycle 4
```
tests/services/verifier/test_scoring.py::test_returns_500_with_bad_json_error_code_when_judge_output_is_not_json
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_SERVER_ERROR = 500
EXPECTED_ERROR_CODE = "VERIFIER_BAD_JSON"

@pytest.mark.asyncio
async def test_returns_500_with_bad_json_error_code_when_judge_output_is_not_json(prose_stub_app):
    """
    Given a stub LLM returning prose instead of JSON
    When POST /verify is called
    Then 500 with error_code=VERIFIER_BAD_JSON is returned — the coordinator
    must be able to distinguish a verifier parse failure from a verifier
    low-score result
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=prose_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={"question": "x", "agent_traces": {}, "summarizer_output": "y"},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_SERVER_ERROR
    assert response.json()["error_code"] == EXPECTED_ERROR_CODE
```

---

### Cycle 5
```
tests/services/verifier/test_contract.py::test_returns_422_when_required_verify_request_fields_are_missing
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_UNPROCESSABLE = 422

@pytest.mark.asyncio
async def test_returns_422_when_required_verify_request_fields_are_missing(high_score_stub_app):
    """
    Given a request body missing the required summarizer_output field
    When POST /verify is called
    Then 422 is returned — FastAPI validation must enforce the contract before
    the handler runs
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=high_score_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={"question": "x"},  # missing agent_traces and summarizer_output
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_UNPROCESSABLE
```

---

### Cycle 6
```
tests/services/verifier/test_contract.py::test_returns_score_issues_and_trace_id_in_verify_response
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"

@pytest.mark.asyncio
async def test_returns_score_issues_and_trace_id_in_verify_response(high_score_stub_app):
    """
    Given a valid verify request
    When POST /verify is called
    Then the response contains score, issues, and trace_id fields —
    the coordinator propagates trace_id from the verifier response to correlate
    verification spans with the parent run trace
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=high_score_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={"question": "x", "agent_traces": {}, "summarizer_output": "y"},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert "score" in body
    assert "issues" in body
    assert "trace_id" in body
```

---

### Cycle 7
```
tests/services/verifier/test_auth.py::test_returns_401_when_bearer_token_is_absent
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_UNAUTHORIZED = 401

@pytest.mark.asyncio
async def test_returns_401_when_bearer_token_is_absent(high_score_stub_app):
    """
    Given a request with no Authorization header
    When POST /verify is called
    Then 401 is returned — the verifier must not process requests from
    unauthenticated callers
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=high_score_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/verify",
            json={"question": "x", "agent_traces": {}, "summarizer_output": "y"},
        )

    # Assert
    assert response.status_code == HTTP_UNAUTHORIZED
```

---

### Cycle 8
```
tests/services/verifier/test_health.py::test_returns_ok_status_when_health_is_checked
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_OK = 200

@pytest.mark.asyncio
async def test_returns_ok_status_when_health_is_checked(high_score_stub_app):
    """
    Given a running verifier service
    When GET /health is called
    Then status="ok" is returned — the orchestrator polls /health to surface
    verifier availability in its own health endpoint
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=high_score_stub_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.get("/health")

    # Assert
    assert response.status_code == HTTP_OK
    assert response.json()["status"] == "ok"
```

---

### Cycle 9
```
tests/services/verifier/test_reliability.py::test_retries_openai_call_and_opens_breaker_on_repeated_failure
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_SERVICE_UNAVAILABLE = 503

@pytest.mark.asyncio
async def test_retries_openai_call_and_opens_breaker_on_repeated_failure(
    always_failing_llm_app,
    openai_call_counter,
):
    """
    Given a stub LLM that always raises a retryable error
    When POST /verify is called and retries are exhausted
    Then the breaker trips and subsequent calls return 503 without calling OpenAI —
    the verifier must not amplify failures into a cascade of LLM calls
    """
    # Arrange
    FAILURE_THRESHOLD = 3
    for _ in range(FAILURE_THRESHOLD):
        async with AsyncClient(
            transport=ASGITransport(app=always_failing_llm_app),
            base_url="http://test",
        ) as client:
            await client.post(
                "/verify",
                json={"question": "x", "agent_traces": {}, "summarizer_output": "y"},
                headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
            )

    call_count_before = openai_call_counter.count

    # Act — breaker should now be open
    async with AsyncClient(
        transport=ASGITransport(app=always_failing_llm_app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/verify",
            json={"question": "x", "agent_traces": {}, "summarizer_output": "y"},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_SERVICE_UNAVAILABLE
    assert openai_call_counter.count == call_count_before  # no new calls
```

---

## Files to create

```
services/verifier/__init__.py
services/verifier/app/__init__.py
services/verifier/app/main.py
services/verifier/app/prompt.py
services/verifier/pyproject.toml
services/verifier/Dockerfile
tests/services/verifier/__init__.py
tests/services/verifier/conftest.py
tests/services/verifier/test_scoring.py
tests/services/verifier/test_contract.py
tests/services/verifier/test_auth.py
tests/services/verifier/test_health.py
tests/services/verifier/test_reliability.py
```

---

## Verification
```bash
make test-unit
docker compose up verifier
curl -X POST http://localhost:8003/verify -H "Authorization: Bearer dev" \
  -d '{"question":"x","agent_traces":{},"summarizer_output":"y"}'
```

## Done when
- [ ] All 9 TDD cycles pass.
- [ ] Default judge model is `gpt-4o`, env-overridable via `VERIFIER_MODEL`.
- [ ] Score is always in `[0,1]` after clamping.
