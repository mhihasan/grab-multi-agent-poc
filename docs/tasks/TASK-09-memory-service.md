# TASK-09 — Memory service

**Status:** pending
**Depends on:** TASK-02, TASK-04, TASK-05
**Parallel-safe with:** TASK-07, TASK-08, TASK-10
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

A FastAPI service wrapping chromadb. Three collections (`schemas`, `runbooks`, `past_runs`). Seeded at startup from JSON files. Exposes typed retrieve/upsert endpoints.

---

## TDD cycles

### Cycle 1
```
tests/services/memory/test_seed.py::test_returns_seeded_schema_when_bookings_collection_is_queried
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_OK = 200

@pytest.mark.asyncio
async def test_returns_seeded_schema_when_bookings_collection_is_queried(memory_app):
    """
    Given the memory service started with seeded schemas
    When POST /retrieve is called with collection="schemas" and query="bookings"
    Then at least one result referencing the bookings table is returned —
    agents need schema docs at query time; they must be present after startup
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "schemas", "query": "bookings", "k": 3},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_OK
    results = response.json()["results"]
    assert len(results) > 0
    assert any("booking" in r["document"].lower() for r in results)
```

---

### Cycle 2
```
tests/services/memory/test_seed.py::test_returns_known_runbook_when_runbooks_collection_is_queried
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"

@pytest.mark.asyncio
async def test_returns_known_runbook_when_runbooks_collection_is_queried(memory_app):
    """
    Given the memory service with seeded runbooks
    When POST /retrieve is called with collection="runbooks" and a matching query
    Then at least one runbook document is returned —
    oncall agents use runbook retrieval to surface existing investigation guides
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "runbooks", "query": "empty table investigation", "k": 3},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    assert len(response.json()["results"]) > 0
```

---

### Cycle 3
```
tests/services/memory/test_seed.py::test_returns_zero_past_runs_when_collection_is_freshly_initialised
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"

@pytest.mark.asyncio
async def test_returns_zero_past_runs_when_collection_is_freshly_initialised(memory_app):
    """
    Given a freshly started memory service
    When POST /retrieve is called for past_runs
    Then the results list is empty — past_runs starts empty; agents must not
    see phantom results from previous test runs due to shared state
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "past_runs", "query": "any query", "k": 5},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    assert response.json()["results"] == []
```

---

### Cycle 4
```
tests/services/memory/test_retrieve.py::test_returns_at_most_k_docs_ordered_by_score_descending
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
K = 2

@pytest.mark.asyncio
async def test_returns_at_most_k_docs_ordered_by_score_descending(memory_app):
    """
    Given a seeded collection with multiple documents
    When POST /retrieve is called with k=2
    Then at most 2 results are returned and sorted by score descending —
    agents take the top-k most relevant documents; order matters for prompt
    construction
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "schemas", "query": "bookings", "k": K},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) <= K
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)
```

---

### Cycle 5
```
tests/services/memory/test_retrieve.py::test_returns_400_when_query_is_empty
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_BAD_REQUEST = 400

@pytest.mark.asyncio
async def test_returns_400_when_query_is_empty(memory_app):
    """
    Given a retrieve request with an empty query string
    When POST /retrieve is called
    Then 400 is returned — empty queries produce meaningless vector search
    results and waste compute
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "schemas", "query": "", "k": 3},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_BAD_REQUEST
```

---

### Cycle 6
```
tests/services/memory/test_retrieve.py::test_returns_404_when_collection_name_is_unknown
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_NOT_FOUND = 404

@pytest.mark.asyncio
async def test_returns_404_when_collection_name_is_unknown(memory_app):
    """
    Given a retrieve request for a collection that does not exist
    When POST /retrieve is called
    Then 404 is returned — agents must receive a clear error rather than
    silently querying a nonexistent collection
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "nonexistent_collection", "query": "x", "k": 3},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_NOT_FOUND
```

---

### Cycle 7
```
tests/services/memory/test_upsert.py::test_returns_upserted_document_when_related_query_is_made
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
DOC_ID = "run-test-001"
DOC_CONTENT = "bookings_fact had zero rows due to ETL failure on 2024-01-15"

@pytest.mark.asyncio
async def test_returns_upserted_document_when_related_query_is_made(memory_app):
    """
    Given a document upserted to past_runs
    When /retrieve is called with a related query
    Then the upserted document appears in the results —
    coordinators store run summaries for future agent context; they must
    be retrievable within the same session
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Upsert
        await client.post(
            "/upsert",
            json={"collection": "past_runs", "documents": [
                {"id": DOC_ID, "document": DOC_CONTENT, "metadata": {}}
            ]},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

        # Act — retrieve
        response = await client.post(
            "/retrieve",
            json={"collection": "past_runs", "query": "ETL failure bookings", "k": 3},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == 200
    result_ids = [r["id"] for r in response.json()["results"]]
    assert DOC_ID in result_ids
```

---

### Cycle 8
```
tests/services/memory/test_upsert.py::test_returns_403_when_upsert_targets_read_only_collection
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

BEARER_TOKEN = "dev"
HTTP_FORBIDDEN = 403

@pytest.mark.parametrize("collection", ["schemas", "runbooks"])
@pytest.mark.asyncio
async def test_returns_403_when_upsert_targets_read_only_collection(collection, memory_app):
    """
    Given a upsert request targeting schemas or runbooks
    When POST /upsert is called
    Then 403 is returned — these collections are seeded at startup and must
    not be modified at runtime; runtime writes would corrupt agent grounding data
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/upsert",
            json={"collection": collection, "documents": [
                {"id": "x", "document": "y", "metadata": {}}
            ]},
            headers={"Authorization": f"Bearer {BEARER_TOKEN}"},
        )

    # Assert
    assert response.status_code == HTTP_FORBIDDEN
```

---

### Cycle 9
```
tests/services/memory/test_degradation.py::test_reports_degraded_status_when_chroma_is_unreachable
```
```python
import pytest
from unittest.mock import patch
from httpx import AsyncClient, ASGITransport

HTTP_OK = 200

@pytest.mark.asyncio
async def test_reports_degraded_status_when_chroma_is_unreachable(memory_app):
    """
    Given the chromadb client raises on every call
    When GET /health is called
    Then status="degraded" is returned — the orchestrator uses this to set
    the memory_degraded flag on runs and skip memory retrieval gracefully
    """
    # Arrange
    with patch("services.memory.app.chroma_client.heartbeat", side_effect=RuntimeError("chroma down")):
        async with AsyncClient(
            transport=ASGITransport(app=memory_app),
            base_url="http://test",
        ) as client:
            # Act
            response = await client.get("/health")

    # Assert
    assert response.status_code == HTTP_OK
    assert response.json()["status"] == "degraded"
```

---

### Cycle 10
```
tests/services/memory/test_auth.py::test_returns_401_when_bearer_token_is_absent
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_UNAUTHORIZED = 401

@pytest.mark.asyncio
async def test_returns_401_when_bearer_token_is_absent(memory_app):
    """
    Given a request with no Authorization header
    When POST /retrieve is called
    Then 401 is returned — unauthenticated callers must not access agent
    grounding data
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.post(
            "/retrieve",
            json={"collection": "schemas", "query": "x", "k": 1},
        )

    # Assert
    assert response.status_code == HTTP_UNAUTHORIZED
```

---

### Cycle 11
```
tests/services/memory/test_health.py::test_returns_chroma_status_and_collection_sizes_when_health_is_checked
```
```python
import pytest
from httpx import AsyncClient, ASGITransport

HTTP_OK = 200
EXPECTED_COLLECTIONS = {"schemas", "runbooks", "past_runs"}

@pytest.mark.asyncio
async def test_returns_chroma_status_and_collection_sizes_when_health_is_checked(memory_app):
    """
    Given a running memory service
    When GET /health is called
    Then the response includes chroma status and a size for each collection —
    collection sizes in /health let operators detect accidental empty seeds
    """
    # Arrange
    async with AsyncClient(
        transport=ASGITransport(app=memory_app),
        base_url="http://test",
    ) as client:
        # Act
        response = await client.get("/health")

    # Assert
    assert response.status_code == HTTP_OK
    body = response.json()
    assert "chroma_status" in body
    for collection in EXPECTED_COLLECTIONS:
        assert collection in body.get("collection_sizes", {})
```

---

### Cycle 12
```
tests/infra/test_memory_compose.py::test_chroma_sidecar_is_present_in_compose_file
```
```python
import subprocess
import pytest

EXPECTED_SERVICE = "chroma"

@pytest.mark.infra
def test_chroma_sidecar_is_present_in_compose_file():
    """
    Given the docker-compose.yml at the repo root
    When docker compose config --services is called
    Then "chroma" appears in the service list — the memory service depends on
    this sidecar; its absence would make all memory queries fail silently
    """
    # Act
    result = subprocess.run(
        ["docker", "compose", "config", "--services"],
        capture_output=True,
        text=True,
    )

    # Assert
    services = result.stdout.splitlines()
    assert EXPECTED_SERVICE in services, (
        f"Expected '{EXPECTED_SERVICE}' in compose services, got: {services}"
    )
```

---

## Files to create

```
services/memory/__init__.py
services/memory/app/__init__.py
services/memory/app/main.py
services/memory/app/seeder.py
services/memory/app/seeds/schemas.json
services/memory/app/seeds/runbooks.json
services/memory/pyproject.toml
services/memory/Dockerfile
tests/services/memory/__init__.py
tests/services/memory/conftest.py
tests/services/memory/test_seed.py
tests/services/memory/test_retrieve.py
tests/services/memory/test_upsert.py
tests/services/memory/test_degradation.py
tests/services/memory/test_auth.py
tests/services/memory/test_health.py
tests/infra/test_memory_compose.py
```

New dep: `chromadb>=0.6`.

---

## Verification
```bash
make test-unit
make test-infra
docker compose up memory chroma
curl -X POST http://localhost:8002/retrieve \
  -H "Authorization: Bearer dev" \
  -d '{"collection":"schemas","query":"bookings","k":3}'
```

## Done when
- [ ] All 12 TDD cycles pass.
- [ ] Seeds load idempotently (re-running seeder does not duplicate documents).
- [ ] Read-only collections are enforced at the application layer.
