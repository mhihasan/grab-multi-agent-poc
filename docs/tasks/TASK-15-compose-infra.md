# TASK-15 — docker-compose + Makefile + infra smoke

**Status:** pending
**Depends on:** TASK-13, TASK-08, TASK-09, TASK-10
**Parallel-safe with:** TASK-14
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

Single-command bring-up: `make up` starts orchestrator + classifier + memory + chroma + verifier + redis + postgres + jaeger. Smoke tests confirm each piece is reachable and wired.

---

## TDD cycles

### Cycle 1 — config-only (no compose up)
```
tests/infra/test_compose_config.py::test_exits_zero_when_compose_config_is_validated
```
```python
import subprocess
import pytest

@pytest.mark.infra
def test_exits_zero_when_compose_config_is_validated():
    """
    Given the docker-compose.yml at the repo root
    When docker compose config is run in quiet mode
    Then it exits 0 — YAML syntax errors or missing image references would be
    caught here before any container is started
    """
    # Act
    result = subprocess.run(
        ["docker", "compose", "config", "-q"],
        capture_output=True,
    )

    # Assert
    assert result.returncode == 0, result.stderr.decode()
```

---

### Cycle 2
```
tests/infra/test_compose_config.py::test_lists_all_expected_services_in_compose_config
```
```python
import subprocess
import pytest

EXPECTED_SERVICES = {
    "orchestrator", "classifier", "memory", "chroma",
    "verifier", "redis", "postgres", "jaeger",
}

@pytest.mark.infra
def test_lists_all_expected_services_in_compose_config():
    """
    Given the docker-compose.yml
    When docker compose config --services is run
    Then all eight expected services are present — a missing service would
    cause the stack to silently start without that dependency
    """
    # Act
    result = subprocess.run(
        ["docker", "compose", "config", "--services"],
        capture_output=True, text=True,
    )

    # Assert
    services = set(result.stdout.splitlines())
    assert EXPECTED_SERVICES <= services, (
        f"Missing services: {EXPECTED_SERVICES - services}"
    )
```

---

### Cycle 3
```
tests/infra/test_compose_config.py::test_orchestrator_declares_all_required_dependencies
```
```python
import subprocess
import yaml
import pytest
from pathlib import Path

REQUIRED_DEPS = {"classifier", "memory", "verifier", "redis", "postgres"}

@pytest.mark.infra
def test_orchestrator_declares_all_required_dependencies():
    """
    Given the docker-compose.yml
    When the orchestrator service's depends_on list is parsed
    Then it includes all five required dependencies — missing a depends_on means
    the orchestrator may start before a required service is ready
    """
    # Arrange
    compose = yaml.safe_load(Path("docker-compose.yml").read_text())

    # Act
    depends_on = set(
        compose["services"]["orchestrator"].get("depends_on", {}).keys()
    )

    # Assert
    assert REQUIRED_DEPS <= depends_on, (
        f"Missing depends_on: {REQUIRED_DEPS - depends_on}"
    )
```

---

### Cycle 4
```
tests/infra/test_compose_config.py::test_no_service_uses_host_network_mode
```
```python
import yaml
import pytest
from pathlib import Path

@pytest.mark.infra
def test_no_service_uses_host_network_mode():
    """
    Given the docker-compose.yml
    When every service's network_mode is inspected
    Then none uses "host" — host networking bypasses container isolation and
    is a security baseline violation for this PoC
    """
    # Arrange
    compose = yaml.safe_load(Path("docker-compose.yml").read_text())

    # Act / Assert
    for name, svc in compose["services"].items():
        assert svc.get("network_mode") != "host", (
            f"Service '{name}' uses host network mode"
        )
```

---

### Cycle 5
```
tests/infra/test_compose_config.py::test_no_service_has_inline_openai_key_literal
```
```python
import re
import pytest
from pathlib import Path

OPENAI_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9\-_]{20,}")

@pytest.mark.infra
def test_no_service_has_inline_openai_key_literal():
    """
    Given the docker-compose.yml raw text
    When it is scanned for OpenAI key patterns
    Then no match is found — API keys must come from env vars or .env file,
    never be committed to the compose file
    """
    # Arrange
    raw = Path("docker-compose.yml").read_text()

    # Assert
    match = OPENAI_KEY_PATTERN.search(raw)
    assert match is None, f"Found OpenAI key literal at position {match.start()}"
```

---

### Cycle 6 — smoke (requires compose up, marked infra)
```
tests/infra/test_smoke_up.py::test_returns_ok_when_orchestrator_health_endpoint_is_polled_after_stack_starts
```
```python
import pytest
import httpx
import time

ORCHESTRATOR_HEALTH_URL = "http://localhost:8000/health"
POLL_TIMEOUT_SECONDS = 60
POLL_INTERVAL_SECONDS = 2

@pytest.mark.infra
def test_returns_ok_when_orchestrator_health_endpoint_is_polled_after_stack_starts(compose_up):
    """
    Given the full stack started via compose_up fixture
    When GET /health is polled until it returns ok or timeout
    Then the response is 200 with status="ok" within 60 seconds —
    the orchestrator is the system's front door; if it is not reachable,
    nothing else matters
    """
    # Arrange
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS

    # Act
    while time.monotonic() < deadline:
        try:
            response = httpx.get(ORCHESTRATOR_HEALTH_URL, timeout=3)
            if response.status_code == 200 and response.json().get("status") == "ok":
                return
        except httpx.RequestError:
            pass
        time.sleep(POLL_INTERVAL_SECONDS)

    # Assert — timed out
    pytest.fail(f"Orchestrator health never returned ok within {POLL_TIMEOUT_SECONDS}s")
```

---

### Cycle 7
```
tests/infra/test_smoke_up.py::test_reports_classifier_as_up_in_orchestrator_health_response
```
```python
import pytest
import httpx

ORCHESTRATOR_HEALTH_URL = "http://localhost:8000/health"

@pytest.mark.infra
def test_reports_classifier_as_up_in_orchestrator_health_response(compose_up):
    """
    Given the full stack running
    When GET /health is called on the orchestrator
    Then the response includes classifier status = "up" — orchestrator health
    is the single pane of glass for downstream availability
    """
    # Act
    response = httpx.get(ORCHESTRATOR_HEALTH_URL)

    # Assert
    body = response.json()
    assert body.get("downstreams", {}).get("classifier") == "up"
```

---

### Cycle 8
```
tests/infra/test_smoke_up.py::test_returns_final_answer_when_stub_llm_chat_round_trip_completes
```
```python
import pytest
import httpx

CHAT_URL = "http://localhost:8000/chat"
BEARER_TOKEN = "dev"
QUESTION = "Why are there no rows in bookings_fact?"

@pytest.mark.infra
def test_returns_final_answer_when_stub_llm_chat_round_trip_completes(compose_up_stub_llm):
    """
    Given the full stack running with LLM_BACKEND=stub
    When POST /chat is called with a question
    Then 200 is returned with a non-empty final_answer — this is the end-to-end
    smoke test that confirms the entire message flow works without real OpenAI
    """
    # Arrange
    headers = {
        "Authorization": f"Bearer {BEARER_TOKEN}",
        "Content-Type": "application/json",
    }

    # Act
    response = httpx.post(CHAT_URL, json={"question": QUESTION}, headers=headers, timeout=30)

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body.get("final_answer")
```

---

### Cycle 9
```
tests/infra/test_make.py::test_exits_zero_when_make_up_is_dry_run
```
```python
import subprocess
import pytest

@pytest.mark.infra
def test_exits_zero_when_make_up_is_dry_run():
    """
    Given the Makefile at the repo root
    When make -n up is run (dry run)
    Then it exits 0 — the target must exist and have no syntax errors;
    dry-run validates the recipe without executing it
    """
    # Act
    result = subprocess.run(["make", "-n", "up"], capture_output=True)

    # Assert
    assert result.returncode == 0, result.stderr.decode()
```

---

### Cycle 10
```
tests/infra/test_make.py::test_exits_zero_when_make_eval_is_dry_run
```
```python
import subprocess
import pytest

@pytest.mark.infra
def test_exits_zero_when_make_eval_is_dry_run():
    """
    Given the Makefile at the repo root
    When make -n eval is run
    Then it exits 0 — the eval target must exist before the eval harness
    task (TASK-16) can assert it runs correctly
    """
    # Act
    result = subprocess.run(["make", "-n", "eval"], capture_output=True)

    # Assert
    assert result.returncode == 0, result.stderr.decode()
```

---

### Cycle 11
```
tests/infra/test_make.py::test_exits_zero_when_make_load_test_is_dry_run
```
```python
import subprocess
import pytest

@pytest.mark.infra
def test_exits_zero_when_make_load_test_is_dry_run():
    """
    Given the Makefile at the repo root
    When make -n load-test is run
    Then it exits 0 — the load-test target must exist for TASK-16 to reference it
    """
    # Act
    result = subprocess.run(["make", "-n", "load-test"], capture_output=True)

    # Assert
    assert result.returncode == 0, result.stderr.decode()
```

---

## conftest.py fixtures

```python
# tests/infra/conftest.py
import pytest
import subprocess

@pytest.fixture(scope="session")
def compose_up():
    subprocess.run(["docker", "compose", "up", "-d", "--wait"], check=True)
    yield
    subprocess.run(["docker", "compose", "down", "-v"])

@pytest.fixture(scope="session")
def compose_up_stub_llm():
    subprocess.run(
        ["docker", "compose", "up", "-d", "--wait"],
        env={**os.environ, "LLM_BACKEND": "stub"},
        check=True,
    )
    yield
    subprocess.run(["docker", "compose", "down", "-v"])
```

---

## Files to create

```
docker-compose.yml
.env.example
scripts/wait_for_health.sh
tests/infra/conftest.py         (update existing)
tests/infra/test_compose_config.py
tests/infra/test_smoke_up.py
tests/infra/test_make.py
```

Makefile additions (extending TASK-01): `up`, `down`, `logs`, `eval`, `load-test`, `smoke`.

---

## Verification
```bash
make up
make smoke     # all infra-marked tests pass
make down
```

## Done when
- [ ] All 11 TDD cycles pass.
- [ ] `make up` completes within 90s on a warm cache.
- [ ] `make smoke` exits 0.
- [ ] `.env.example` is committed; `.env` is gitignored.
