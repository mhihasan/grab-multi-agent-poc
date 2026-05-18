# TASK-09 — Memory service

**Status:** pending
**Depends on:** TASK-02, TASK-04, TASK-05
**Parallel-safe with:** TASK-07, TASK-08, TASK-10
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
A FastAPI service wrapping chromadb. Three collections (`schemas`, `runbooks`, `past_runs`). Seeded at startup from JSON files. Exposes typed retrieve/upsert endpoints.

## Why this is its own task
Memory is the part the v1 PoC was missing entirely and the part that turns "five stateless LLM calls" into "agents with grounding". Putting it behind HTTP from the start ensures swapping chromadb for a hosted vector DB is a Dockerfile edit, not a refactor.

## Test First
Seeding:
- `tests/services/memory/test_seed.py::test_returns_seeded_schema_when_bookings_collection_is_queried` — `POST /retrieve {collection: "schemas", query: "bookings"}` returns expected fabricated table.
- `tests/services/memory/test_seed.py::test_returns_known_runbook_when_runbooks_collection_is_queried` — known runbook returned.
- `tests/services/memory/test_seed.py::test_returns_zero_past_runs_when_collection_is_freshly_initialised` — `past_runs` collection size 0 on fresh container.

Retrieve:
- `tests/services/memory/test_retrieve.py::test_returns_at_most_k_docs_ordered_by_score_descending` — `k=3` returns at most 3 docs, ordered by score desc.
- `tests/services/memory/test_retrieve.py::test_returns_400_when_query_is_empty` — `query: ""` → 400.
- `tests/services/memory/test_retrieve.py::test_returns_404_when_collection_name_is_unknown` — invalid collection → 404.

Upsert:
- `tests/services/memory/test_upsert.py::test_returns_upserted_document_when_related_query_is_made` — upsert a `past_run` → retrieve with related query → finds it.
- `tests/services/memory/test_upsert.py::test_returns_403_when_upsert_targets_read_only_collection` — `schemas` and `runbooks` are read-only at runtime → 403.

Degradation:
- `tests/services/memory/test_degradation.py::test_reports_degraded_status_when_chroma_is_unreachable` — patch chroma client to raise → `/health` returns `degraded`.

Auth, health, metrics, infra:
- `tests/services/memory/test_auth.py::test_returns_401_when_bearer_token_is_absent` — same shape as classifier.
- `tests/services/memory/test_health.py::test_returns_chroma_status_and_collection_sizes_when_health_is_checked` — `/health` returns chroma status + collection sizes.
- `tests/infra/test_memory_compose.py::test_chroma_sidecar_is_present_in_compose_file` — compose includes a chroma sidecar service.

Integration (real chroma via testcontainer):
- `tests/services/memory/test_chroma_integration.py::test_round_trips_document_through_real_chroma_container` (`@pytest.mark.infra`) — testcontainer chroma, seed, retrieve, upsert.

## Implementation
- `services/memory/app/main.py` — FastAPI app.
  - `POST /retrieve {collection, query, k}` → `{results: [{id, score, document, metadata}]}`.
  - `POST /upsert {collection, documents: [{id, document, metadata}]}`.
  - `GET /health` → chroma reachability + sizes.
  - `GET /metrics`.
- `services/memory/app/seeds/` — `schemas.json`, `runbooks.json` (also includes `past_runs.json` for tests, normally empty).
- `services/memory/app/seeder.py` — on startup, idempotent seed of read-only collections.
- `services/memory/Dockerfile` — uses `ghcr.io/astral-sh/uv:python3.12-bookworm-slim`; copies shared modules; runs `uv sync --no-dev`.
- `services/memory/pyproject.toml` — `chromadb>=0.6`, fastapi>=0.115, uvicorn>=0.34, plus shared deps.

The chroma server runs as its own sidecar container (not embedded inside the memory service) so the memory service can be scaled independently. Embedding model: chromadb default (Sentence-Transformers all-MiniLM-L6-v2). Pre-cached in the chroma container.

## Verification
```bash
make test-unit
make test-infra
docker compose up memory chroma
curl -X POST http://localhost:8002/retrieve \
  -H "Authorization: Bearer dev" \
  -H "Content-Type: application/json" \
  -d '{"collection":"schemas","query":"bookings","k":3}'
```

## Done when
- [ ] All Test First tests pass.
- [ ] Seeds load idempotently (re-running seeder does not duplicate).
- [ ] Read-only collections are enforced at the app layer.
- [ ] Memory service is reachable from the classifier service's compose network (verified in TASK-15).
