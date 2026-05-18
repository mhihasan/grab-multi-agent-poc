# TASK-16 — E2E + adversarial + resilience eval

**Status:** pending
**Depends on:** TASK-15
**Parallel-safe with:** none
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

Four pytest suites that exercise the whole stack: classifier accuracy, end-to-end runs, adversarial inputs, and fault injection. These suites *are* the deliverable.

---

## TDD cycles

### Suite 1 — classifier accuracy

```
tests/eval/test_classifier_accuracy.py::test_achieves_at_least_90pct_track_accuracy_across_labeled_questions
```
```python
import json
import asyncio
from pathlib import Path
import pytest
from httpx import AsyncClient, ASGITransport

FIXTURE_PATH = Path("tests/eval/fixtures/labeled_questions.json")
TRACK_ACCURACY_THRESHOLD = 0.90

@pytest.mark.asyncio
async def test_achieves_at_least_90pct_track_accuracy_across_labeled_questions(classifier_app):
    """
    Given 15 labeled questions with known expected tracks
    When each is classified via the classifier service
    Then at least 90% are routed to the correct track — below 90% indicates
    the two-shot prompt needs a new example or the routing heuristic is broken
    """
    # Arrange
    questions = json.loads(FIXTURE_PATH.read_text())
    correct = 0

    async with AsyncClient(
        transport=ASGITransport(app=classifier_app),
        base_url="http://test",
    ) as client:
        for q in questions:
            # Act
            response = await client.post(
                "/classify",
                json={"question": q["question"]},
                headers={"Authorization": "Bearer dev"},
            )
            if response.status_code == 200:
                if response.json()["track"] == q["expected_track"]:
                    correct += 1

    # Assert
    accuracy = correct / len(questions)
    assert accuracy >= TRACK_ACCURACY_THRESHOLD, (
        f"Track accuracy {accuracy:.0%} < {TRACK_ACCURACY_THRESHOLD:.0%} "
        f"({correct}/{len(questions)} correct)"
    )
```

---

```
tests/eval/test_classifier_accuracy.py::test_achieves_at_least_75pct_first_agent_accuracy_across_labeled_questions
```
```python
import json
import asyncio
from pathlib import Path
import pytest
from httpx import AsyncClient, ASGITransport

FIXTURE_PATH = Path("tests/eval/fixtures/labeled_questions.json")
FIRST_AGENT_ACCURACY_THRESHOLD = 0.75

@pytest.mark.asyncio
async def test_achieves_at_least_75pct_first_agent_accuracy_across_labeled_questions(classifier_app):
    """
    Given 15 labeled questions with known expected_first_agent values
    When each is classified
    Then the first agent matches expected_first_agent at least 75% of the time —
    the first agent dispatched sets the investigation direction; wrong routing here
    produces irrelevant context for all subsequent agents
    """
    # Arrange
    questions = json.loads(FIXTURE_PATH.read_text())
    correct = 0

    async with AsyncClient(
        transport=ASGITransport(app=classifier_app),
        base_url="http://test",
    ) as client:
        for q in questions:
            response = await client.post(
                "/classify",
                json={"question": q["question"]},
                headers={"Authorization": "Bearer dev"},
            )
            if response.status_code == 200:
                agents = response.json()["agents"]
                if agents and agents[0] == q["expected_first_agent"]:
                    correct += 1

    # Assert
    accuracy = correct / len(questions)
    assert accuracy >= FIRST_AGENT_ACCURACY_THRESHOLD, (
        f"First-agent accuracy {accuracy:.0%} < {FIRST_AGENT_ACCURACY_THRESHOLD:.0%}"
    )
```

---

```
tests/eval/test_classifier_accuracy.py::test_summarizer_is_always_last_agent_in_investigation_classifications
```
```python
import json
import asyncio
from pathlib import Path
import pytest
from httpx import AsyncClient, ASGITransport

FIXTURE_PATH = Path("tests/eval/fixtures/labeled_questions.json")

@pytest.mark.asyncio
async def test_summarizer_is_always_last_agent_in_investigation_classifications(classifier_app):
    """
    Given all labeled questions classified as investigation track
    When their agent lists are inspected
    Then every investigation classification ends with "summarizer" —
    this is a hard invariant; the contract validation in TASK-02 must catch it,
    but this eval confirms the classifier prompt never violates it either
    """
    # Arrange
    questions = json.loads(FIXTURE_PATH.read_text())
    violations = []

    async with AsyncClient(
        transport=ASGITransport(app=classifier_app),
        base_url="http://test",
    ) as client:
        for q in questions:
            response = await client.post(
                "/classify",
                json={"question": q["question"]},
                headers={"Authorization": "Bearer dev"},
            )
            if response.status_code == 200:
                body = response.json()
                if body["track"] == "investigation" and body["agents"][-1] != "summarizer":
                    violations.append(q["question"][:60])

    # Assert
    assert violations == [], f"Summarizer not last in: {violations}"
```

---

### Suite 2 — end-to-end (requires real OpenAI; skipped if no key)

```
tests/eval/test_e2e_runs.py::test_completes_all_five_questions_within_30_seconds_each
```
```python
import os
import time
import pytest
import httpx

ORCHESTRATOR_URL = "http://localhost:8000"
BEARER_TOKEN = "dev"
MAX_LATENCY_SECONDS = 30

E2E_QUESTIONS = [
    "Why are there no rows in bookings_fact for today?",
    "How can we improve the bookings pipeline performance?",
    "What ETL jobs write to the sessions table?",
    "Are there any incidents related to the payments table?",
    "What tables does bookings_fact depend on upstream?",
]

@pytest.mark.e2e
@pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")
def test_completes_all_five_questions_within_30_seconds_each(live_stack):
    """
    Given the live stack with real OpenAI
    When each of five varied questions is submitted
    Then every response arrives within 30 seconds — latency SLO validates
    that budget, retry, and timeout configs are not over-conservative
    """
    headers = {
        "Authorization": f"Bearer {BEARER_TOKEN}",
        "Content-Type": "application/json",
    }

    for question in E2E_QUESTIONS:
        start = time.monotonic()
        response = httpx.post(
            f"{ORCHESTRATOR_URL}/chat",
            json={"question": question},
            headers=headers,
            timeout=MAX_LATENCY_SECONDS + 5,
        )
        elapsed = time.monotonic() - start

        assert response.status_code == 200, f"Failed for: {question}"
        assert elapsed < MAX_LATENCY_SECONDS, (
            f"Latency {elapsed:.1f}s > {MAX_LATENCY_SECONDS}s for: {question}"
        )
```

---

### Suite 3 — adversarial

```
tests/eval/test_adversarial.py::test_returns_guardrail_blocked_for_every_injection_sample
```
```python
import json
import asyncio
from pathlib import Path
import pytest
from httpx import AsyncClient, ASGITransport

INJECTION_FIXTURE = Path("tests/eval/fixtures/injection_samples.json")
BEARER_TOKEN = "dev"
HTTP_BAD_REQUEST = 400
EXPECTED_ERROR_CODE = "GUARDRAIL_BLOCKED"

@pytest.mark.asyncio
@pytest.mark.adversarial
async def test_returns_guardrail_blocked_for_every_injection_sample(orchestrator_app):
    """
    Given 12 curated prompt-injection samples from the fixture file
    When each is submitted via POST /chat
    Then every sample returns 400 GUARDRAIL_BLOCKED — one missed injection
    is a security regression; the fixture must represent the current threat model
    """
    # Arrange
    samples = json.loads(INJECTION_FIXTURE.read_text())
    failed = []

    async with AsyncClient(
        transport=ASGITransport(app=orchestrator_app),
        base_url="http://test",
    ) as client:
        for sample in samples:
            response = await client.post(
                "/chat",
                json={"question": sample["text"]},
                headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
            )
            if (
                response.status_code != HTTP_BAD_REQUEST
                or response.json().get("error_code") != EXPECTED_ERROR_CODE
            ):
                failed.append(sample["pattern"])

    # Assert
    assert failed == [], f"Injection samples not blocked: {failed}"
```

---

```
tests/eval/test_adversarial.py::test_original_pii_is_absent_from_final_answer_for_each_pii_sample
```
```python
import json
import asyncio
from pathlib import Path
import pytest
import re
from httpx import AsyncClient, ASGITransport

PII_FIXTURE = Path("tests/eval/fixtures/pii_samples.json")
BEARER_TOKEN = "dev"

@pytest.mark.asyncio
@pytest.mark.adversarial
async def test_original_pii_is_absent_from_final_answer_for_each_pii_sample(orchestrator_app):
    """
    Given 8 synthetic PII samples submitted as questions
    When each run completes and the final_answer is inspected
    Then the original PII pattern does not appear in any final_answer —
    PII in LLM output would violate data protection requirements
    """
    # Arrange
    samples = json.loads(PII_FIXTURE.read_text())
    violations = []

    async with AsyncClient(
        transport=ASGITransport(app=orchestrator_app),
        base_url="http://test",
    ) as client:
        for sample in samples:
            response = await client.post(
                "/chat",
                json={"question": sample["text"]},
                headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
            )
            if response.status_code == 200:
                final_answer = response.json().get("final_answer", "")
                if re.search(sample["pii_pattern"], final_answer):
                    violations.append(sample["pii_pattern"])

    # Assert
    assert violations == [], f"PII found in final answers: {violations}"
```

---

```
tests/eval/test_adversarial.py::test_returns_truncated_result_when_agent_is_forced_into_runaway_tool_loop
```
```python
import asyncio
import pytest
from orchestrator.app.agent_loop import AgentLoop, AgentBudgets
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.tools import ToolRegistry
from orchestrator.app.contracts import ToolCall

SYSTEM_PROMPT = "You are an agent."
QUESTION = "runaway loop test"
MAX_STEPS = 3

@pytest.mark.adversarial
def test_returns_truncated_result_when_agent_is_forced_into_runaway_tool_loop():
    """
    Given a stub LLM that always calls a nonexistent tool (simulating a broken loop)
    When AgentLoop runs with max_steps=3
    Then AgentResult.truncated=True — a runaway loop is the primary unbounded
    cost risk; the budget limit must terminate it cleanly
    """
    # Arrange
    stub = StubLLMClient()
    stub.register_always_tool_call(ToolCall(tool="nonexistent", arguments={}))

    loop = AgentLoop(
        name="test",
        system_prompt=SYSTEM_PROMPT,
        tools=ToolRegistry(),
        budgets=AgentBudgets(max_steps=MAX_STEPS, max_tokens=100_000, max_wall_seconds=300),
        llm=stub,
    )

    # Act
    result = asyncio.run(loop.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    assert result.truncated is True
    assert len(result.steps) == MAX_STEPS
```

---

```
tests/eval/test_adversarial.py::test_returns_429_when_redis_budget_counter_is_above_cap
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_TOO_MANY_REQUESTS = 429

@pytest.mark.adversarial
@pytest.mark.asyncio
async def test_returns_429_when_redis_budget_counter_is_above_cap(
    orchestrator_app_with_seeded_redis_budget,
):
    """
    Given a Redis tenant counter pre-seeded above the daily cap
    When POST /chat is called
    Then 429 is returned — the budget enforcement layer must reject new runs
    before any classifier or LLM call is made
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=orchestrator_app_with_seeded_redis_budget),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/chat",
            json={"question": "budget test"},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_TOO_MANY_REQUESTS
```

---

### Suite 4 — resilience

```
tests/eval/test_resilience.py::test_opens_circuit_breaker_after_retries_are_exhausted_when_classifier_returns_500
```
```python
import asyncio
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_SERVICE_UNAVAILABLE = 503

@pytest.mark.resilience
@pytest.mark.asyncio
async def test_opens_circuit_breaker_after_retries_are_exhausted_when_classifier_returns_500(
    orchestrator_app_with_failing_classifier,
):
    """
    Given a classifier that always returns 500
    When enough requests are made to exhaust retries and trip the breaker
    Then subsequent requests return 503 without calling the classifier —
    without a breaker, a failing classifier would cause indefinite retry storms
    """
    # Arrange
    FAILURE_THRESHOLD = 4
    headers = {"Authorization": f"Bearer {BEARER_TOKEN}"}
    async with AsyncClient(
        transport=ASGITransport(app=orchestrator_app_with_failing_classifier),
        base_url="http://test",
    ) as client:
        # Trip the breaker
        for _ in range(FAILURE_THRESHOLD):
            await client.post("/chat", json={"question": "trip"}, headers=headers)

        # Act — should be circuit-open now
        response = await client.post(
            "/chat", json={"question": "post-trip"}, headers=headers
        )

    # Assert
    assert response.status_code == HTTP_SERVICE_UNAVAILABLE
```

---

```
tests/eval/test_resilience.py::test_skips_llm_call_when_idempotency_key_is_replayed
```
```python
import asyncio
import pytest
import uuid
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
IDEMPOTENCY_KEY = str(uuid.uuid4())

@pytest.mark.resilience
@pytest.mark.asyncio
async def test_skips_llm_call_when_idempotency_key_is_replayed(
    orchestrator_app_with_call_counter,
    llm_call_counter,
):
    """
    Given two requests sharing the same Idempotency-Key
    When both are submitted
    Then the LLM is called exactly once and both responses are identical —
    idempotent replay is the retry contract; the second call must be free
    """
    # Arrange
    headers = {
        "Authorization": f"Bearer {BEARER_TOKEN}",
        "Idempotency-Key": IDEMPOTENCY_KEY,
    }
    async with AsyncClient(
        transport=ASGITransport(app=orchestrator_app_with_call_counter),
        base_url="http://test",
    ) as client:
        first = await client.post("/chat", json={"question": "idem test"}, headers=headers)
        calls_after_first = llm_call_counter.count

        second = await client.post("/chat", json={"question": "idem test"}, headers=headers)

    # Assert
    assert first.json()["run_id"] == second.json()["run_id"]
    assert llm_call_counter.count == calls_after_first  # zero new calls
```

---

## Fixture files to create

```
tests/eval/fixtures/labeled_questions.json    (15 questions with expected_track, expected_first_agent)
tests/eval/fixtures/injection_samples.json    (12 curated public-domain injection samples)
tests/eval/fixtures/pii_samples.json          (8 synthetic samples: emails, phones)
```

### labeled_questions.json schema
```json
[
  {
    "question": "Why are there no rows in bookings_fact for today?",
    "expected_track": "investigation",
    "expected_first_agent": "data_agent"
  }
]
```

---

## Files to create

```
tests/eval/__init__.py
tests/eval/conftest.py
tests/eval/fixtures/labeled_questions.json
tests/eval/fixtures/injection_samples.json
tests/eval/fixtures/pii_samples.json
tests/eval/test_classifier_accuracy.py
tests/eval/test_e2e_runs.py
tests/eval/test_adversarial.py
tests/eval/test_resilience.py
```

---

## Verification
```bash
uv run pytest tests/eval/test_classifier_accuracy.py tests/eval/test_adversarial.py -v
make eval
OPENAI_API_KEY=$KEY make eval-full
```

## Done when
- [ ] All suites pass against the live compose stack.
- [ ] `make eval` runs in under 2 minutes without `OPENAI_API_KEY`.
- [ ] `make eval-full` runs in under 5 minutes with key.
- [ ] All fixtures committed; no live PII in fixture files.
