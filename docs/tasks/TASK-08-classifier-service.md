# TASK-08 — Classifier service

**Status:** pending
**Depends on:** TASK-02, TASK-04, TASK-05
**Parallel-safe with:** TASK-07, TASK-09, TASK-10
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

A FastAPI service that receives a question and returns a routing decision (`track` + ordered `agents`). OpenAI JSON mode, `temperature=0`, two-shot prompt, strict validation, bearer-token auth.

---

## TDD cycles

### Cycle 1
```
tests/services/classifier/test_routing.py::test_returns_enhancement_track_when_question_matches_enhancement_intent
```
```python
import pytest
from httpx import AsyncClient, ASGITransport
from orchestrator.app.contracts import ClassifyRequest

BEARER_TOKEN = "dev"
ENHANCEMENT_QUESTION = "How can we improve the bookings pipeline performance?"

EXPECTED_TRACK = "enhancement"
EXPECTED_FIRST_AGENT = "enhancement_agent"

@pytest.mark.asyncio
async def test_returns_enhancement_track_when_question_matches_enhancement_intent(stub_llm_app):
    """
    Given a question with clear enhancement intent
    When POST /classify is called with the stub LLM returning enhancement routing
    Then track="enhancement" and agents=["enhancement_agent"] are returned —
    correct track routing is the single most important function of the classifier
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": ENHANCEMENT_QUESTION},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body["track"] == EXPECTED_TRACK
    assert body["agents"][0] == EXPECTED_FIRST_AGENT
```

---

### Cycle 2
```
tests/services/classifier/test_routing.py::test_returns_investigation_track_with_summarizer_last_when_question_matches_investigation_intent
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
INVESTIGATION_QUESTION = "Why are there no rows in bookings_fact for today?"
EXPECTED_TRACK = "investigation"
EXPECTED_LAST_AGENT = "summarizer"

@pytest.mark.asyncio
async def test_returns_investigation_track_with_summarizer_last_when_question_matches_investigation_intent(stub_llm_app):
    """
    Given a question with investigation intent
    When POST /classify is called
    Then track="investigation" and agents list ends with "summarizer" —
    the summarizer must always be last; it consumes all prior agent outputs
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": INVESTIGATION_QUESTION},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body["track"] == EXPECTED_TRACK
    assert body["agents"][-1] == EXPECTED_LAST_AGENT
```

---

### Cycle 3
```
tests/services/classifier/test_routing.py::test_returns_500_with_bad_json_error_code_when_llm_response_is_malformed
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
ANY_QUESTION = "test question"
EXPECTED_ERROR_CODE = "CLASSIFIER_BAD_JSON"

@pytest.mark.asyncio
async def test_returns_500_with_bad_json_error_code_when_llm_response_is_malformed(malformed_llm_app):
    """
    Given a stub LLM that returns prose instead of JSON
    When POST /classify is called
    Then 500 is returned with error_code=CLASSIFIER_BAD_JSON and no raw LLM
    text in the response — leaking LLM output exposes prompt structure
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=malformed_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": ANY_QUESTION},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    HTTP_INTERNAL_SERVER_ERROR = 500
    assert response.status_code == HTTP_INTERNAL_SERVER_ERROR
    body = response.json()
    assert body["error_code"] == EXPECTED_ERROR_CODE
    assert "gpt" not in body.get("detail", "").lower()
```

---

### Cycle 4
```
tests/services/classifier/test_contract.py::test_accepts_valid_request_and_returns_valid_response_shape
```
```python
import pytest
from httpx import AsyncClient, ASGITransport
from orchestrator.app.contracts import ClassifyResponse

BEARER_TOKEN = "dev"
VALID_QUESTION = "Why is bookings empty?"

@pytest.mark.asyncio
async def test_accepts_valid_request_and_returns_valid_response_shape(stub_llm_app):
    """
    Given a well-formed ClassifyRequest
    When POST /classify is called
    Then the response body validates against ClassifyResponse schema —
    contract conformance is required before any downstream service can safely
    deserialise the response
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": VALID_QUESTION},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    ClassifyResponse(**response.json())  # raises ValidationError on schema mismatch
```

---

### Cycle 5
```
tests/services/classifier/test_auth.py::test_returns_401_when_authorization_header_is_absent
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_UNAUTHORIZED = 401

@pytest.mark.asyncio
async def test_returns_401_when_authorization_header_is_absent(stub_llm_app):
    """
    Given a request with no Authorization header
    When POST /classify is called
    Then 401 is returned — unauthenticated callers must not receive routing decisions;
    the orchestrator's service token proves identity
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post("/classify", json={"question": "x"})

    # Assert
    assert response.status_code == HTTP_UNAUTHORIZED
```

---

### Cycle 6
```
tests/services/classifier/test_auth.py::test_returns_403_when_bearer_token_is_wrong
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_FORBIDDEN = 403

@pytest.mark.asyncio
async def test_returns_403_when_bearer_token_is_wrong(stub_llm_app):
    """
    Given a request with an incorrect bearer token
    When POST /classify is called
    Then 403 is returned — wrong tokens must be rejected to prevent
    unauthorised callers from consuming LLM credits
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": "x"},
            headers={"Authorization": "Bearer wrong-token"},
        )

    # Assert
    assert response.status_code == HTTP_FORBIDDEN
```

---

### Cycle 7
```
tests/services/classifier/test_auth.py::test_returns_200_when_bearer_token_is_correct
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

CORRECT_TOKEN = "dev"
HTTP_OK = 200

@pytest.mark.asyncio
async def test_returns_200_when_bearer_token_is_correct(stub_llm_app):
    """
    Given a request with the correct bearer token
    When POST /classify is called
    Then 200 is returned — valid tokens must not be blocked
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": "test"},
            headers={"Authorization": f"Bearer {CORRECT_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_OK
```

---

### Cycle 8
```
tests/services/classifier/test_reliability.py::test_retries_openai_call_when_429_is_received
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
QUESTION = "retry me"
HTTP_OK = 200

@pytest.mark.asyncio
async def test_retries_openai_call_when_429_is_received(retry_stub_llm_app, openai_call_counter):
    """
    Given a stub OpenAI client that returns 429 once then succeeds
    When POST /classify is called
    Then 200 is returned and the OpenAI call was made exactly 2 times —
    retrying 429s is mandatory; otherwise one rate-limit burst would block
    all routing decisions
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=retry_stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": QUESTION},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_OK
    assert openai_call_counter.count == 2
```

---

### Cycle 9
```
tests/services/classifier/test_reliability.py::test_returns_503_without_calling_openai_when_breaker_is_open
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
QUESTION = "blocked by breaker"
HTTP_SERVICE_UNAVAILABLE = 503

@pytest.mark.asyncio
async def test_returns_503_without_calling_openai_when_breaker_is_open(open_breaker_app, openai_call_counter):
    """
    Given a classifier app whose circuit breaker is already open
    When POST /classify is called
    Then 503 is returned and OpenAI is never called — an open breaker fast-fails
    to prevent hammering a failing downstream
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=open_breaker_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/classify",
            json={"question": QUESTION},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_SERVICE_UNAVAILABLE
    assert openai_call_counter.count == 0
```

---

### Cycle 10
```
tests/services/classifier/test_health.py::test_returns_ok_status_and_breaker_state_when_health_is_checked
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_OK = 200
EXPECTED_BREAKER_STATE = "closed"

@pytest.mark.asyncio
async def test_returns_ok_status_and_breaker_state_when_health_is_checked(stub_llm_app):
    """
    Given a classifier service in normal operating state
    When GET /health is called
    Then status="ok" and openai_breaker="closed" are returned —
    the orchestrator polls /health; it must be able to determine breaker
    state to surface it in its own health response
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=stub_llm_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.get("/health")

    # Assert
    assert response.status_code == HTTP_OK
    body = response.json()
    assert body["status"] == "ok"
    assert body["openai_breaker"] == EXPECTED_BREAKER_STATE
```

---

## conftest.py fixtures required

```python
# tests/services/classifier/conftest.py
import pytest
from services.classifier.app.main import create_app
from orchestrator.app.llm_stub import StubLLMClient

@pytest.fixture
def stub_llm_app():
    stub = StubLLMClient()
    # register canned responses for both tracks
    stub.register(...)
    return create_app(llm_client=stub, api_key="dev")

@pytest.fixture
def malformed_llm_app():
    stub = StubLLMClient()
    stub.register_raw_text("not json")
    return create_app(llm_client=stub, api_key="dev")
```

---

## Files to create

```
services/classifier/__init__.py
services/classifier/app/__init__.py
services/classifier/app/main.py
services/classifier/app/prompt.py
services/classifier/app/examples.json
services/classifier/pyproject.toml
services/classifier/Dockerfile
tests/services/__init__.py
tests/services/classifier/__init__.py
tests/services/classifier/conftest.py
tests/services/classifier/test_routing.py
tests/services/classifier/test_contract.py
tests/services/classifier/test_auth.py
tests/services/classifier/test_reliability.py
tests/services/classifier/test_health.py
```

---

## Verification
```bash
make test-unit
docker compose up classifier
curl -H "Authorization: Bearer dev" \
     -H "Content-Type: application/json" \
     -d '{"question":"why is bookings empty?"}' \
     http://localhost:8001/classify
```

## Done when
- [ ] All 10 TDD cycles pass.
- [ ] OpenAI calls use `response_format={"type":"json_object"}` and `temperature=0`.
- [ ] Service emits OTel spans for the OpenAI call.
- [ ] Bearer token loaded from `CLASSIFIER_API_KEY` env var.
